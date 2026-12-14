import { afterEach, describe, expect, it, vi } from "vitest";
import { Inbox } from "../src/service.js";
import { localKnowledgeClient } from "../src/clients.js";
import type { Evidence, Lookup, Model } from "../src/contracts.js";
import { Store } from "../src/store.js";

const stores: Store[] = [];
afterEach(() => {
  for (const store of stores.splice(0)) store.db.close();
});

const keylessModel: Model = {
  model: "gemini-unconfigured-test-double",
  classify: vi.fn(async () => { throw new Error("external model must not be called"); }),
  draft: vi.fn(async () => { throw new Error("external model must not be called"); }),
};

function answer(question: string): Evidence {
  const slug = question.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return {
    status: "answered",
    answer_type: "OFFLINE_EXTRACTIVE_ANSWER",
    answer: `The published support guide describes steps for: ${question}`,
    sources: [{
      title: `Support guide: ${question}`,
      url: `https://docs.example.test/${slug}`,
      reference: "[1]",
    }],
  };
}

function keylessInbox(lookup: Lookup) {
  const store = new Store(":memory:");
  stores.push(store);
  return new Inbox(store, keylessModel, vi.fn(lookup), { lookup, hasKey: false });
}

const screenshotEmail = {
  id: "keyless-membership-case",
  subject: "Unable to update my membership plan",
  body: "When I select the premium membership option and proceed to payment, the page keeps loading without completing the transaction. I am unsure whether my membership will be activated automatically after a successful payment or whether an administrator needs to approve it. I also noticed that my business profile is not appearing in the directory search results, even though I completed all the required information. Could you help me with these issues?",
};

describe("zero-cost inbox documentation drafting", () => {
  it("drafts the four screenshot intents without credentials or any model calls", async () => {
    const lookup = vi.fn(async (question: string) => answer(question));
    const inbox = keylessInbox(lookup);

    const row = await inbox.receive(screenshotEmail);

    expect(row.status).toBe("review");
    expect(row.draftingMode).toBe("deterministic");
    expect(row.model).toBe("deterministic-docs-v1");
    expect(row.issues?.map((issue) => issue.topic)).toEqual([
      "Membership upgrade",
      "Payment problem",
      "Membership activation",
      "Profile visibility",
    ]);
    expect(row.issues?.every((issue) => issue.status === "answered")).toBe(true);
    expect(row.sources).toHaveLength(4);
    expect(row.draft).toContain("Documentation");
    expect(row.draft).toContain("[4]");
    expect(row.draft).toContain("can’t confirm your account or transaction status");
    expect(row.draft).not.toMatch(/your membership (?:is|has been) activated/i);
    expect(row.risk).toBe("high");
    expect(row.qualified).toBe(false);
    expect(keylessModel.classify).not.toHaveBeenCalled();
    expect(keylessModel.draft).not.toHaveBeenCalled();
    expect(lookup).toHaveBeenCalledTimes(4);
  });

  it("retains a reviewable draft when retrieval fails and never invents status", async () => {
    const lookup = vi.fn(async (): Promise<Evidence> => { throw new Error("local index offline"); });
    const inbox = keylessInbox(lookup);
    const row = await inbox.receive({
      id: "retrieval-failure",
      subject: "Payment and account question",
      body: "Has my payment been received and is my account active?",
    });

    expect(row.status).toBe("review");
    expect(row.evidence?.status).toBe("escalated");
    expect(row.issues?.every((issue) => issue.status === "unavailable")).toBe(true);
    expect(row.sources).toEqual([]);
    expect(row.draft).toMatch(/couldn.t check the documentation/i);
    expect(row.draft).not.toMatch(/your account (?:is|was|has been) active/i);
    expect(row.qualified).toBe(false);
    expect(inbox.review(row.id, { action: "replace", reply: "A support specialist will verify this." }).status)
      .toBe("simulated_sent");
  });

  it("does not claim a customer-specific payment or activation state from a general question", async () => {
    const lookup = vi.fn(async (): Promise<Evidence> => ({
      status: "escalated",
      answer_type: "EXPERT_REVIEW_REQUIRED",
      answer: "",
      sources: [],
      escalation_id: 17,
    }));
    const row = await keylessInbox(lookup).receive({
      id: "unsupported-status",
      subject: "My membership",
      body: "Has my payment gone through and is my membership active?",
    });

    expect(row.status).toBe("review");
    expect(row.issues?.every((issue) => issue.status === "escalated")).toBe(true);
    expect(row.sources).toEqual([]);
    expect(row.draft).toContain("I can offer general guidance");
    expect(row.draft).not.toMatch(/your (?:payment|membership) (?:is|was|has been) (?:paid|active|activated)/i);
    expect(row.qualified).toBe(false);
  });

  it("requires twenty unchanged human approvals in the deterministic lane", async () => {
    const lookup = vi.fn(async (question: string) => answer(question));
    const inbox = keylessInbox(lookup);
    const message = { subject: "Help centre", body: "How can I find the help centre?" };

    for (let n = 0; n < 20; n++) {
      const row = await inbox.receive({ ...message, id: `offline-approval-${n}` });
      expect(row.status).toBe("review");
      expect(row.qualified).toBe(true);
      inbox.review(row.id, { action: "approve" });
      expect(inbox.store.streak("how_to")).toBe(n + 1);
    }
    const twentyFirst = await inbox.receive({ ...message, id: "offline-approval-20" });
    expect(twentyFirst.status).toBe("simulated_sent");
    expect(twentyFirst.autonomous).toBe(true);
    expect(keylessModel.classify).not.toHaveBeenCalled();
    expect(keylessModel.draft).not.toHaveBeenCalled();
  });

  it("sends only a sanitized, curated prompt to the loopback Knowledge Brain", async () => {
    let sent = "";
    const fetcher = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      sent = String(init?.body ?? "");
      return Response.json(answer("How can a member upgrade their membership plan?"));
    });
    const local = localKnowledgeClient("http://127.0.0.1:8001", fetcher);

    await local("How can a member upgrade their membership plan?");

    expect(String(fetcher.mock.calls[0]?.[0])).toBe("http://127.0.0.1:8001/chat");
    expect(JSON.parse(sent)).toMatchObject({ mode: "offline", sources_only: false });
    expect(sent).not.toMatch(/@|password|api_key/i);
    await expect(localKnowledgeClient("https://example.test", fetcher)("test"))
      .rejects.toThrow("local Knowledge Brain");
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});
