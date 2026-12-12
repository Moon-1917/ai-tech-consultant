import { expect, it, vi } from "vitest";
import { Gemini, configuredModel } from "../src/gemini.js";

it("defaults to Gemini without spending or forwarding a Claude credential", async () => {
  const client = configuredModel({ ANTHROPIC_API_KEY: "fixture" });
  expect(client.model).toBe("gemini-2.5-flash");
  await expect(client.classify("s", "b")).rejects.toThrow("GEMINI_API_KEY");
});
it("supports Anthropic selection and rejects an unknown provider", () => {
  expect(
    configuredModel({
      LLM_PROVIDER: "anthropic",
      ANTHROPIC_MODEL: "test-model",
    }).model,
  ).toBe("test-model");
  expect(() => configuredModel({ LLM_PROVIDER: "typo" })).toThrow(
    "LLM_PROVIDER",
  );
});
it("uses the Gemini SDK schema, validates JSON and counts thought tokens", async () => {
  const mock = vi.fn(async (_url: unknown, init?: RequestInit) => {
    const req = JSON.parse(String(init?.body));
    expect(req.generationConfig.responseMimeType).toBe("application/json");
    expect(req.generationConfig.responseJsonSchema.required).toContain("draft");
    return Response.json({
      candidates: [
        {
          finishReason: "STOP",
          content: {
            role: "model",
            parts: [
              {
                text: JSON.stringify({
                  draft: "Use the test settings menu.",
                  needsHuman: false,
                  followUp: "Ask whether this helps.",
                  citations: [1],
                }),
              },
            ],
          },
        },
      ],
      modelVersion: "test-version",
      usageMetadata: {
        promptTokenCount: 11,
        candidatesTokenCount: 7,
        thoughtsTokenCount: 2,
      },
    });
  });
  const c = new Gemini(
    {
      GOOGLE_API_KEY: "fixture",
      GEMINI_MODEL: "test",
      INBOX_INPUT_USD_PER_MTOK: "1",
      INBOX_OUTPUT_USD_PER_MTOK: "2",
    },
    mock,
  );
  const value = await c.draft(
    "s",
    "b",
    {
      category: "how_to",
      risk: "low",
      urgency: "routine",
      intent: "find",
      requiredAction: "reply",
      summary: "question",
      question: "where?",
      ambiguous: false,
    },
    {
      status: "answered",
      answer: "test",
      sources: [{ title: "Test", url: "https://example.test/" }],
    },
    [],
  );
  expect(value.value.citations).toEqual([1]);
  expect(value.usage.outputTokens).toBe(9);
  expect(value.usage.estimatedCostUsd).toBeCloseTo(0.000029, 9);
});
it("rejects malformed Gemini output and treats safety stops as blocked", async () => {
  for (const finishReason of ["STOP", "SAFETY"]) {
    const c = new Gemini({ GEMINI_API_KEY: "fixture" }, async () =>
      Response.json({
        candidates: [{ finishReason, content: { parts: [{ text: "{}" }] } }],
      }),
    );
    await expect(c.classify("s", "b")).rejects.toThrow(/invalid|blocked/);
  }
});
it("retains supplied token counts on invalid structured output", async () => {
  const c = new Gemini({ GEMINI_API_KEY: "fixture" }, async () =>
    Response.json({
      candidates: [
        { finishReason: "STOP", content: { parts: [{ text: "{}" }] } },
      ],
      usageMetadata: { promptTokenCount: 11, candidatesTokenCount: 3 },
    }),
  );
  await expect(c.classify("s", "b")).rejects.toMatchObject({
    status: 502,
    usage: {
      stage: "classify_email",
      inputTokens: 11,
      outputTokens: 3,
      estimatedCostUsd: null,
    },
  });
});
