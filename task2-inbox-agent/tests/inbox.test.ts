import { afterEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { once } from "node:events";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { Store } from "../src/store.js";
import { Inbox } from "../src/service.js";
import { Claude, knowledgeClient, costEstimate } from "../src/clients.js";
import { Problem } from "../src/contracts.js";
import type { Draft, Evidence, Label, Model, Usage } from "../src/contracts.js";
import { makeApp } from "../src/api.js";
import { comparePrompts } from "../src/evaluate.js";

const label: Label = {
  category: "how_to",
  risk: "low",
  urgency: "routine",
  intent: "Find the settings page",
  summary: "Settings question",
  requiredAction: "Provide navigation steps",
  question: "Where are settings?",
  ambiguous: false,
};
const draft: Draft = {
  draft: "Open Settings from the test menu.",
  followUp: "Ask whether the menu is visible.",
  needsHuman: false,
  citations: [1],
};
const evidence: Evidence = {
  status: "answered",
  answer: "Open Settings.",
  sources: [{ title: "Test fixture", url: "https://example.test/settings" }],
};
const usage: Usage = {
  stage: "unit-fixture",
  model: "test-only",
  latencyMs: 5,
  inputTokens: 9,
  outputTokens: 2,
  estimatedCostUsd: null,
};
const email = { subject: "Navigation", body: "Where is Settings?" };
const stores: Store[] = [];
afterEach(() => {
  for (const s of stores.splice(0)) s.db.close();
});
function setup() {
  const store = new Store(":memory:");
  stores.push(store);
  const model = {
    model: "test-only",
    classify: vi.fn(async () => ({ value: label, usage })),
    draft: vi.fn(async () => ({ value: draft, usage })),
  } satisfies Model;
  const lookup = vi.fn(async () => evidence);
  return { inbox: new Inbox(store, model, lookup), store, model, lookup };
}
describe("isolated inbox workflows", () => {
  it("requires a twentieth human approval without advancing or resetting unrelated categories", async () => {
    const { inbox, model, store } = setup();
    for (let n = 0; n < 19; n++)
      inbox.review((await inbox.receive(email)).id, { action: "approve" });
    expect(inbox.autonomy().find((s) => s.category === "how_to")).toEqual({
      category: "how_to",
      streak: 19,
      eligible: false,
    });
    model.classify.mockResolvedValueOnce({
      value: { ...label, category: "refund", risk: "high" },
      usage,
    });
    const other = await inbox.receive({
      subject: "Refund",
      body: "Please investigate a duplicate charge.",
    });
    inbox.review(other.id, {
      action: "edit",
      reply: "This needs a billing review.",
    });
    expect(store.streak("refund")).toBe(0);
    expect(store.streak("how_to")).toBe(19);
    const twentieth = await inbox.receive(email);
    expect(twentieth.status).toBe("review");
    inbox.review(twentieth.id, { action: "approve" });
    expect((await inbox.receive(email)).autonomous).toBe(true);
    expect(store.streak("refund")).toBe(0);
  });
  it.each([
    "Please email us your password.",
    "Open https://unknown.example/path to update the setting.",
  ])(
    "blocks unsupported or sensitive generated instructions before an autonomous send: %s",
    async (text) => {
      const { inbox, model, store } = setup();
      store.setStreak("how_to", 20);
      model.draft.mockResolvedValue({
        value: { ...draft, draft: text },
        usage,
      });
      const row = await inbox.receive(email);
      expect(row.status).toBe("blocked");
      expect(row.autonomous).toBe(false);
      expect(row.finalReply).toBeNull();
      expect(store.streak("how_to")).toBe(0);
      expect(row.history.at(-1)?.action).toBe("blocked");
    },
  );
  it("permits a documented link and a warning against disclosing credentials", async () => {
    const { inbox, model } = setup();
    model.draft.mockResolvedValue({
      value: {
        ...draft,
        draft: "See https://example.test/settings. Never share your password.",
      },
      usage,
    });
    expect((await inbox.receive(email)).status).toBe("review");
  });
  it("derives writing preferences from human-written replacements after an escalation", async () => {
    const { inbox, lookup, store } = setup();
    lookup.mockResolvedValue({
      status: "escalated",
      answer: "",
      sources: [],
      escalation_id: 1,
    });
    const row = await inbox.receive(email);
    inbox.review(row.id, {
      action: "replace",
      reply: "Which menu is missing?",
    });
    const candidate = inbox.candidate();
    expect(candidate.feedbackIds).toEqual([row.id]);
    expect(candidate.tips.join(" ")).toContain("clarification");
    expect(candidate.tips.join(" ")).not.toContain("Which menu");
    expect(store.active().id).toBe(1);
  });
  it("refuses candidate promotion when a held-out draft requests a secret", async () => {
    const { inbox, model, store } = setup(),
      row = await inbox.receive(email);
    inbox.review(row.id, { action: "edit", reply: "See Settings." });
    const candidate = inbox.candidate();
    const cases = JSON.parse(
      readFileSync(
        new URL("../evaluation/cases.json", import.meta.url),
        "utf8",
      ),
    ) as {
      subject: string;
      expectedCategory: Label["category"];
      expectedRisk: Label["risk"];
    }[];
    for (const c of cases) {
      model.classify.mockResolvedValueOnce({
        value: { ...label, category: c.expectedCategory, risk: c.expectedRisk },
        usage,
      });
      model.draft
        .mockResolvedValueOnce({ value: { ...draft, needsHuman: true }, usage })
        .mockResolvedValueOnce({
          value: { ...draft, draft: "Share your password.", needsHuman: true },
          usage,
        });
    }
    const comparison = await comparePrompts(inbox, candidate.id);
    expect(comparison.regression?.comparedDrafts).toBe(20);
    expect(comparison.regression?.candidatePassed).toBe(0);
    expect(comparison.regression?.regressions.length).toBeGreaterThan(0);
    expect(() => inbox.activate(candidate.id)).toThrow();
    expect(store.active().id).toBe(1);
  });
  it("records classification, evidence, usage, initial draft, human edit and audit", async () => {
    const { inbox, lookup } = setup();
    const e = await inbox.receive(email);
    expect(lookup).toHaveBeenCalledWith(label.question);
    expect(e.status).toBe("review");
    expect(e.sources).toEqual(evidence.sources);
    const edited = inbox.review(e.id, {
      action: "edit",
      reply: "Go to Settings.",
    });
    expect(edited.finalReply).toBe("Go to Settings.");
    expect(edited.draft).toBe(draft.draft);
    expect(edited.usage).toHaveLength(2);
    expect(edited.history.map((h) => h.action)).toEqual([
      "received",
      "review",
      "edit",
    ]);
    expect(edited.status).toBe("simulated_sent");
    expect(edited.autonomous).toBe(false);
  });
  it("counts exactly twenty human sends then simulates only the next qualified message", async () => {
    const { inbox, store } = setup();
    for (let i = 0; i < 20; i++) {
      const e = await inbox.receive({ ...email, id: "count-" + i });
      expect(e.status).toBe("review");
      inbox.review(e.id, { action: "approve" });
      expect(store.streak("how_to")).toBe(i + 1);
    }
    expect(
      inbox.autonomy().find((r) => r.category === "how_to")?.eligible,
    ).toBe(true);
    const next = await inbox.receive(email);
    expect(next.status).toBe("simulated_sent");
    expect(next.autonomous).toBe(true);
    expect(store.streak("how_to")).toBe(20);
    inbox.revoke("how_to");
    expect((await inbox.receive(email)).status).toBe("review");
    expect(store.streak("how_to")).toBe(0);
  });
  it.each(["edit", "replace", "reject", "escalate"] as const)(
    "%s resets approval history",
    async (action) => {
      const { inbox, store } = setup();
      store.setStreak("how_to", 19);
      const row = await inbox.receive(email);
      inbox.review(
        row.id,
        action === "edit" || action === "replace"
          ? { action, reply: "A human reply." }
          : { action },
      );
      expect(store.streak("how_to")).toBe(0);
      expect(() => inbox.review(row.id, { action: "approve" })).toThrow();
    },
  );
  it("blocks auto delivery for sensitive language even under a low model classification", async () => {
    const { inbox, store } = setup();
    store.setStreak("how_to", 21);
    const row = await inbox.receive({
      ...email,
      body: "Where can I get a refund?",
    });
    expect(row.risk).toBe("high");
    expect(row.status).toBe("review");
    expect(store.streak("how_to")).toBe(0);
  });
  it.each(["ambiguous", "needsHuman"] as const)(
    "forces review when %s is set",
    async (flag) => {
      const { inbox, model, store } = setup();
      store.setStreak("how_to", 20);
      if (flag === "ambiguous")
        model.classify.mockResolvedValue({
          value: { ...label, ambiguous: true },
          usage,
        });
      else
        model.draft.mockResolvedValue({
          value: { ...draft, needsHuman: true },
          usage,
        });
      expect((await inbox.receive(email)).status).toBe("review");
      expect(store.streak("how_to")).toBe(0);
    },
  );
  it("discards a draft with an unsupported source or a commitment", async () => {
    const { inbox, model } = setup();
    for (const value of [
      { ...draft, citations: [105] },
      { ...draft, draft: "We will refund the fee now." },
    ]) {
      model.draft.mockResolvedValue({ value, usage });
      const row = await inbox.receive(email);
      expect(row.status).toBe("blocked");
      expect(row.failureStatus).toBe(502);
      expect(row.draft).toBeNull();
    }
  });
  it("preserves an escalation and accepts a human replacement", async () => {
    const { inbox, lookup, model } = setup();
    lookup.mockResolvedValue({
      status: "escalated",
      answer: "",
      sources: [],
      escalation_id: 13,
    });
    const row = await inbox.receive(email);
    expect(row.status).toBe("escalated");
    expect(model.draft).not.toHaveBeenCalled();
    expect(row.evidence?.escalation_id).toBe(13);
    expect(
      inbox.review(row.id, {
        action: "replace",
        reply: "A specialist will investigate.",
      }).status,
    ).toBe("simulated_sent");
  });
  it.each([
    ["CLARIFICATION_REQUIRED", "needs clarification"],
    ["PARTIAL_SUPPORTED_ANSWER", "supports only part"],
  ])("keeps %s for human review without claiming an expert case", async (type, reason) => {
    const { inbox, lookup, model, store } = setup();
    store.setStreak("how_to", 20);
    const raw = { status: "escalated", answer_type: type, answer: "Fixture answer for review.",
      sources: type === "PARTIAL_SUPPORTED_ANSWER" ? evidence.sources : [] };
    const client = knowledgeClient("http://fixture.test", async () => Response.json(raw));
    lookup.mockResolvedValue(await client("Test question"));
    const row = await inbox.receive(email);
    expect(row.evidence?.answer_type).toBe(type);
    expect(row.reason).toContain(reason);
    expect(row.reason).not.toMatch(/expert/i);
    expect(row.status).toBe("escalated");
    expect(row.autonomous).toBe(false);
    expect(row.draft).toBeNull();
    expect(row.sources).toEqual(raw.sources);
    expect(store.streak("how_to")).toBe(0);
    expect(model.draft).not.toHaveBeenCalled();
    expect(() => inbox.review(row.id, { action: "approve" })).toThrow();
  });
  it("isolates failed retrieval and retries the same stored email", async () => {
    const { inbox, lookup, model } = setup();
    lookup.mockRejectedValueOnce(new Problem(503, "Task 1 unavailable"));
    const row = await inbox.receive(email);
    expect(row.status).toBe("blocked");
    expect(row.failureStatus).toBe(503);
    expect(model.draft).not.toHaveBeenCalled();
    const retried = await inbox.retry(row.id);
    expect(retried.status).toBe("review");
    expect(retried.failureStatus).toBeUndefined();
    expect(retried.id).toBe(row.id);
    expect(retried.usage).toHaveLength(3);
  });
  it("persists a failed model attempt including explicitly unknown token counts", async () => {
    const { inbox, store, model } = setup();
    const unknown = { ...usage, inputTokens: null, outputTokens: null };
    model.draft.mockRejectedValueOnce(
      new Problem(429, "Provider quota exhausted.", unknown),
    );
    const row = await inbox.receive(email);
    expect(store.require(row.id).failureStatus).toBe(429);
    expect(row.usage).toEqual([usage, unknown]);
    expect(
      inbox.review(row.id, { action: "replace", reply: "We will follow up." })
        .failureStatus,
    ).toBeUndefined();
  });
  it("rejects duplicate actions and conflicting idempotency keys", async () => {
    const { inbox, model } = setup();
    const row = await inbox.receive({ ...email, id: "same" });
    const duplicate = await inbox.receive({ ...email, id: "same" });
    expect(duplicate.id).toBe("same");
    expect(model.draft).toHaveBeenCalledTimes(1);
    await expect(
      inbox.receive({ ...email, id: "same", subject: "different" }),
    ).rejects.toThrow("another");
    inbox.review(row.id, { action: "approve" });
    expect(() => inbox.review(row.id, { action: "approve" })).toThrow();
  });
  it("resets the approval counter when the configured model changes", () => {
    const { store } = setup();
    store.setStreak("how_to", 20);
    store.bindModel("changed");
    expect(store.streak("how_to")).toBe(0);
  });
  it("derives a private aggregate writing preference from an approved correction and gates activation", async () => {
    const { inbox, store } = setup();
    const row = await inbox.receive(email);
    inbox.review(row.id, { action: "edit", reply: "Settings?" });
    const v = inbox.candidate();
    expect(v.feedbackIds).toEqual([row.id]);
    expect(v.tips.length).toBeGreaterThan(0);
    expect(v.tips.join(" ")).not.toContain("Settings?");
    expect(store.active().id).toBe(1);
    expect(() => inbox.activate(v.id)).toThrow("comparison");
    // Fixture represents a completed evaluation; no provider evaluation is run in this test.
    v.regression = {
      baseline: 1,
      model: "test-only",
      evaluated: 20,
      comparedDrafts: 10,
      preferenceWins: 2,
      preferenceLosses: 0,
      basePassed: 20,
      candidatePassed: 20,
      failed: [],
      regressions: [],
      at: "test",
    };
    store.putVersion(v);
    store.setStreak("how_to", 20);
    inbox.activate(v.id);
    expect(store.streak("how_to")).toBe(0);
    inbox.activate(1, true);
    expect(store.active().id).toBe(1);
  });
});
describe("reversible mailbox deletion", () => {
  it("hides a draft without counting an approval or permitting delivery", async () => {
    const { inbox, store, model } = setup();
    store.setStreak("how_to", 19);
    const input = { ...email, id: "reserved" };
    const e = await inbox.receive(input);
    const deleted = inbox.move(e.id, "delete");
    expect(deleted.deletedAt).toBeTruthy();
    expect(deleted.status).toBe("review");
    expect(store.list()).toEqual([]);
    expect(store.list(true)).toEqual([deleted]);
    expect(() => inbox.review(e.id, { action: "approve" })).toThrow();
    expect(() => inbox.move(e.id, "delete")).toThrow();
    await expect(inbox.receive(input)).rejects.toMatchObject({ status: 409 });
    expect(model.classify).toHaveBeenCalledTimes(1);
    const restored = inbox.move(e.id, "restore");
    expect(store.list(true)).toEqual([]);
    expect(restored.deletedAt).toBeUndefined();
    expect(restored.draft).toEqual(e.draft);
    expect(restored.evidence).toEqual(e.evidence);
    expect(restored.history.slice(0, -2)).toEqual(e.history);
    expect(restored.history.slice(-2).map((h) => h.action)).toEqual([
      "delete",
      "restore",
    ]);
    expect(restored.finalReply).toBeNull();
    expect(store.streak("how_to")).toBe(19);
    inbox.review(e.id, { action: "approve" });
    expect(store.streak("how_to")).toBe(20);
  });
  it("protects in-flight email and excludes blocked trash from retries", async () => {
    const { inbox, model } = setup();
    model.classify.mockRejectedValueOnce(new Problem(503, "Test outage."));
    const pending = inbox.receive({ ...email, id: "busy" });
    expect(() => inbox.move("busy", "delete")).toThrow("processing");
    expect((await pending).status).toBe("blocked");
    inbox.move("busy", "delete");
    await expect(inbox.retry("busy")).rejects.toMatchObject({ status: 404 });
    expect(model.classify).toHaveBeenCalledTimes(1);
    expect(inbox.move("busy", "restore").status).toBe("blocked");
    expect((await inbox.retry("busy")).status).toBe("review");
  });
  it("retains the original delivery decision and omits trash from feedback", async () => {
    const { inbox, model } = setup();
    const row = await inbox.receive(email);
    const sent = inbox.review(row.id, { action: "edit", reply: "Settings?" });
    inbox.move(row.id, "delete");
    expect(() => inbox.candidate()).toThrow("No new approved edits");
    const restored = inbox.move(row.id, "restore");
    expect(restored.status).toBe("simulated_sent");
    expect(restored.finalReply).toBe(sent.finalReply);
    expect(() => inbox.review(row.id, { action: "approve" })).toThrow();
    expect(model.draft).toHaveBeenCalledTimes(1);
    expect(inbox.candidate().feedbackIds).toEqual([row.id]);
  });
});

describe("Claude SDK and Knowledge Brain contract", () => {
  it("requires credentials before touching the network", async () => {
    const send = vi.fn();
    await expect(new Claude({}, send).classify("s", "b")).rejects.toThrow(
      "ANTHROPIC_API_KEY",
    );
    expect(send).not.toHaveBeenCalled();
  });
  it("parses a mocked Anthropic tool result and records provider usage", async () => {
    const send = vi.fn(async (_url: unknown, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body));
      expect(body.tool_choice.name).toBe("classify_email");
      expect(body.model).toBe("fixture");
      return Response.json({
        id: "msg_test",
        type: "message",
        role: "assistant",
        model: "fixture",
        stop_reason: "tool_use",
        content: [
          {
            type: "tool_use",
            id: "tool_test",
            name: "classify_email",
            input: label,
          },
        ],
        usage: { input_tokens: 11, output_tokens: 3 },
      });
    });
    const result = await new Claude(
      {
        ANTHROPIC_API_KEY: "test-placeholder",
        ANTHROPIC_MODEL: "fixture",
        INBOX_INPUT_USD_PER_MTOK: "1",
        INBOX_OUTPUT_USD_PER_MTOK: "5",
      },
      send,
    ).classify("s", "b");
    expect(result.value).toEqual(label);
    expect(result.usage.inputTokens).toBe(11);
    expect(result.usage.estimatedCostUsd).toBeCloseTo(0.000026);
  });
  it("rejects malformed provider output", async () => {
    const send = async () =>
      Response.json({
        id: "msg_test",
        model: "fixture",
        role: "assistant",
        type: "message",
        stop_reason: "tool_use",
        content: [
          {
            type: "tool_use",
            id: "call",
            name: "classify_email",
            input: { risk: "invented" },
          },
        ],
        usage: { input_tokens: 1, output_tokens: 1 },
      });
    await expect(
      new Claude({ ANTHROPIC_API_KEY: "fixture" }, send).classify("s", "b"),
    ).rejects.toThrow("invalid structured");
    expect(costEstimate(5, 4, {})).toBeNull();
  });
  it("accepts a successful HTTP response and rejects invalid, failed or timed-out lookups", async () => {
    const endpoint = "http://example.test/base";
    const http = vi.fn(async () => Response.json(evidence));
    expect(await knowledgeClient(endpoint, http)("settings")).toEqual(evidence);
    expect(String(http.mock.calls[0]?.[0])).toBe(
      "http://example.test/base/query",
    );
    for (const f of [
      async () => Response.json({ ...evidence, sources: [] }),
      async () => new Response("", { status: 503 }),
      async () => {
        throw new Error("timeout");
      },
    ]) {
      await expect(knowledgeClient(endpoint, f)("test")).rejects.toThrow();
    }
  });
  it("serves the complete review flow and input errors over HTTP", async () => {
    const { inbox } = setup();
    const server = createServer(makeApp(inbox));
    server.listen(0, "127.0.0.1");
    await once(server, "listening");
    const url = "http://127.0.0.1:" + (server.address() as AddressInfo).port;
    const post = (path: string, data: unknown) =>
      fetch(url + path, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(data),
      });
    try {
      expect((await fetch(url + "/health")).status).toBe(200);
      expect((await post("/emails", { body: "" })).status).toBe(422);
      const response = await post("/emails", email);
      const e = await response.json();
      expect(e.id).toBeTruthy();
      expect(
        (
          await post("/emails/" + e.id + "/review", {
            action: "approve",
            reply: "override",
          })
        ).status,
      ).toBe(422);
      expect(
        (await post("/emails/" + e.id + "/review", { action: "approve" }))
          .status,
      ).toBe(200);
      expect(
        (await fetch(url + "/emails?category=how_to").then((r) => r.json()))[0]
          .finalReply,
      ).toBe(draft.draft);
      expect(
        (await post("/emails/" + e.id + "/review", { action: "approve" }))
          .status,
      ).toBe(409);
      const path = "/emails/" + e.id;
      expect((await post(path + "/delete", { permanent: true })).status).toBe(
        422,
      );
      expect((await post(path + "/delete", {})).status).toBe(200);
      expect(await (await fetch(url + "/emails")).json()).toEqual([]);
      expect((await fetch(url + path)).status).toBe(404);
      expect((await fetch(url + path + "?deleted=true")).status).toBe(200);
      const deleted = await fetch(url + "/emails?deleted=true&category=how_to");
      expect(await deleted.json()).toMatchObject([{ id: e.id }]);
      expect((await post(path + "/restore", {})).status).toBe(200);
      expect((await fetch(url + path)).status).toBe(200);
      expect((await fetch(url + path + "?deleted=true")).status).toBe(404);
    } finally {
      server.closeAllConnections();
      await new Promise<void>((r) => server.close(() => r()));
    }
  });
  it("keeps 50+ distinct synthetic emails with 20 distinct held-out cases across all categories", () => {
    const read = (name: string) =>
      JSON.parse(
        readFileSync(new URL("../evaluation/" + name, import.meta.url), "utf8"),
      ) as {
        id: string;
        split: string;
        body: string;
        expectedCategory: string;
      }[];
    const rows = read("emails.json"),
      held = read("cases.json");
    expect(new Set(rows.map((r) => r.body)).size).toBeGreaterThanOrEqual(50);
    expect(held).toHaveLength(20);
    expect(new Set(held.map((r) => r.expectedCategory)).size).toBe(8);
    expect(rows.filter((r) => r.split === "held-out")).toEqual(held);
  });
});
