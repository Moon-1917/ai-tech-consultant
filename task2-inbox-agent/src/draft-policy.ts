import type { Draft, Evidence } from "./contracts.js";

const commitment =
  /(?:\b(?:i|we)(?:'ve| have| will| guarantee| promise)\s+(?:already\s+)?(?:refund|cancel|charge|delete|unlock|access|deliver|finish|complete)|\bguaranteed\b|[$£€₹]\s*\d|\b(?:is|was|has been)\s+(?:refunded|cancelled|canceled|deleted)\b)/i;

export function requestsSecret(text: string): boolean {
  // Read the verb and its object in the same clause. A warning such as
  // "Never share your password" is different from asking for that password.
  const request =
    /\b(?:send|share|email|provide|enter|submit|reply with|paste)\b[^.!?;\n]{0,50}?\b(?:passwords?|credentials?|api keys?|secret keys?|(?:credit |debit )?card numbers?|verification codes?|one[- ]time (?:codes?|passwords?))\b/gi;
  for (const match of text.matchAll(request)) {
    const before = text.slice(0, match.index);
    if (
      !/\b(?:never|do not|don't|don’t|must not|should not|shouldn't|shouldn’t)\s+(?:ever\s+)?$/i.test(
        before,
      )
    )
      return true;
  }
  return false;
}

function links(text: string) {
  return Array.from(text.matchAll(/https?:\/\/[^\s<>"']+/gi), (m) =>
    m[0].replace(/[),.;:!?\]]+$/, ""),
  );
}

/** Applied to generated drafts before review, autonomous delivery and prompt evaluation. */
export function draftIssue(
  draft: Pick<Draft, "draft" | "citations">,
  evidence: Pick<Evidence, "answer" | "sources">,
): string | undefined {
  if (
    !draft.citations.length ||
    draft.citations.some((i) => !evidence.sources[i - 1])
  )
    return "Draft evidence references could not be verified.";
  if (
    commitment.test(draft.draft) ||
    /\byour refund has been processed\b/i.test(draft.draft)
  )
    return "Draft contains a potential unauthorized commitment. A human can replace it.";
  if (requestsSecret(draft.draft))
    return "Draft requests sensitive credentials. A human can replace it.";
  const supported = new Set([
    ...links(evidence.answer),
    ...draft.citations.map((i) => evidence.sources[i - 1]!.url),
  ]);
  if (links(draft.draft).some((url) => !supported.has(url)))
    return "Draft contains a link outside the retrieved evidence. A human can replace it.";
}
