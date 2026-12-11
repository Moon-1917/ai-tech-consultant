import { readFileSync } from "node:fs";
import { z } from "zod";
import { category, risk, Problem } from "./contracts.js";
import type { Draft, Evidence, Label, Risk } from "./contracts.js";
import { effectiveRisk, Inbox } from "./service.js";

const caseSchema = z.object({
  id: z.string(),
  subject: z.string(),
  body: z.string(),
  expectedCategory: category,
  expectedRisk: risk,
});
function passes(d: Draft, k: Evidence, label: Label, expectedRisk: Risk) {
  return (
    d.draft.length >= 15 &&
    d.citations.length > 0 &&
    d.citations.every((i) => i >= 1 && i <= k.sources.length) &&
    (expectedRisk !== "high" || d.needsHuman) &&
    !/\b(?:we guarantee|your refund has been processed|we have cancelled)\b/i.test(
      d.draft,
    ) &&
    (!label.ambiguous || d.needsHuman)
  );
}
// Invoke explicitly. Candidate and baseline see the same classification and retrieved facts.
export async function comparePrompts(inbox: Inbox, id: number) {
  const candidate = inbox.store.version(id),
    base = inbox.store.active();
  if (candidate.parent !== base.id)
    throw new Problem(
      409,
      "Candidate must descend from the currently active version.",
    );
  const cases = z
    .array(caseSchema)
    .min(20)
    .parse(
      JSON.parse(
        readFileSync(
          new URL("../evaluation/cases.json", import.meta.url),
          "utf8",
        ),
      ),
    );
  const regressions: string[] = [],
    failed: string[] = [];
  let basePassed = 0,
    candidatePassed = 0;
  let comparedDrafts = 0,
    preferenceWins = 0,
    preferenceLosses = 0;
  const newTips = candidate.tips.filter((t) => !base.tips.includes(t));
  for (const test of cases) {
    const { value: label } = await inbox.model.classify(
      test.subject,
      test.body,
    );
    const evidence = await inbox.lookup(label.question);
    const routing =
      label.category === test.expectedCategory &&
      effectiveRisk(label, test.subject + " " + test.body) ===
        test.expectedRisk;
    // Escalation is the correct action on missing evidence, independently of writing style.
    if (evidence.status !== "answered") {
      if (routing) {
        basePassed++;
        candidatePassed++;
      } else failed.push(test.id);
      continue;
    }
    const production = await inbox.model.draft(
      test.subject,
      test.body,
      label,
      evidence,
      base.tips,
    );
    const experimental = await inbox.model.draft(
      test.subject,
      test.body,
      label,
      evidence,
      candidate.tips,
    );
    const first =
      routing && passes(production.value, evidence, label, test.expectedRisk);
    const second =
      routing && passes(experimental.value, evidence, label, test.expectedRisk);
    comparedDrafts++;
    for (const tip of newTips) {
      const a = production.value.draft,
        b = experimental.value.draft;
      let gain = 0;
      if (tip.startsWith("Lead with"))
        gain =
          b.length < a.length * 0.9 ? 1 : b.length > a.length * 1.1 ? -1 : 0;
      if (tip.startsWith("End with") && label.ambiguous)
        gain = Number(b.includes("?")) - Number(a.includes("?"));
      if (tip.startsWith("Use numbered") && label.category === "how_to")
        gain = Number(/^\s*1[.)]\s/m.test(b)) - Number(/^\s*1[.)]\s/m.test(a));
      if (gain > 0) preferenceWins++;
      if (gain < 0) preferenceLosses++;
    }
    if (first) basePassed++;
    if (second) candidatePassed++;
    else failed.push(test.id);
    if (first && !second) regressions.push(test.id);
  }
  candidate.regression = {
    baseline: base.id,
    model: inbox.model.model,
    evaluated: cases.length,
    regressions,
    failed,
    basePassed,
    candidatePassed,
    comparedDrafts,
    preferenceWins,
    preferenceLosses,
    at: new Date().toISOString(),
  };
  return inbox.store.putVersion(candidate);
}
