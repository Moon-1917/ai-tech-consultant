import { it, expect } from "vitest";
import { score } from "../src/score.js";

const source = {
  title: "Adding a registration field",
  url: "https://example.test/fields",
};
const t = {
  expectedCategory: "how_to",
  expectedRisk: "low",
  evidenceTopic: "registration fields",
};
const e = {
  category: "how_to",
  risk: "low",
  status: "review",
  reason: "Reviewer needed",
  draft: "Open registration fields and choose Add.",
  sources: [source],
  evidence: {
    status: "answered",
    answer: "Open registration fields and choose Add.",
    sources: [source],
  },
  followUp: "Check the new field.",
  summary: "Add a registration field.",
  autonomous: false,
};
it("scores evidence topic and reply grounding along with classification", () => {
  expect(score(t, e).passed).toBe(true);
  expect(
    score({ ...t, evidenceTopic: "newsletter segments" }, e).checks
      .relevantEvidence,
  ).toBe(false);
  expect(score(t, { ...e, draft: "We will refund the purchase." }).passed).toBe(
    false,
  );
});
it("scores real expert escalations and rejects unavailable service as an answer", () => {
  expect(
    score(t, {
      ...e,
      status: "escalated",
      reason: "Ask an expert",
      draft: null,
      evidence: { status: "escalated", answer: "", sources: [] },
    }).passed,
  ).toBe(true);
  expect(
    score(t, { ...e, status: "blocked", evidence: null, draft: null }).passed,
  ).toBe(false);
});
