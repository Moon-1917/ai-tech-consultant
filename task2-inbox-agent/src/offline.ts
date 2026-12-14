/** Local support triage. Only the Brain supplies product facts. */
import type { Category, EmailInput, Evidence, Issue, Label, Lookup } from "./contracts.js";
import { draftIssue } from "./draft-policy.js";

type Request = { topic: string; question: string };
const intents: [string, RegExp, string][] = [
  ["Membership upgrade", /\bupgrad\w*|switch (?:my |the )?(?:membership )?plans?|change my (?:membership )?plan|update (?:my |the )?(?:membership )?plan|select (?:the )?(?:premium|higher|different|new) membership (?:option|plan)/i,
    "How can a member upgrade their membership plan?"],
  ["Payment problem", /(?:pay(?:ment)?|checkout|transaction|billing|charge|card).{0,90}(?:fail|declin|pending|loading|stuck|error|issue|problem|unsuccessful|doesn.t|not (?:working|going|complet))|(?:fail|declin|stuck|error|can.t|unable|trouble).{0,60}(?:pay|checkout|transaction|billing|charg)/i,
    "How should a member troubleshoot a failed payment?"],
  ["Membership activation", /(?:membership|plan|account|payment|subscription).{0,70}(?:activat|approv|automatic|become active)|(?:activat|approv).{0,70}(?:membership|payment|subscription|plan)/i,
    "When is a membership activated after payment?"],
  ["Profile visibility", /(?:profile|listing|business).{0,90}(?:visib|appear|search results|hidden|not (?:show|listed)|missing|show up)|(?:find|see|invisible|missing|hidden|display|search results).{0,60}(?:my |business )?(?:profile|listing|business)/i,
    "Why is a business profile missing from search results?"],
  ["Checking status", /(?:membership|payment|transaction|invoice).{0,35}(?:status|history|receipt)|(?:status|history).{0,35}(?:membership|payment|transaction|invoice)/i,
    "How can a member check membership and payment status?"],
];

// Never send the raw message, contact details or secrets into the expert queue.
function redact(value: string) {
  return value.replace(/https?:\/\/\S+|\S+@\S+|(?:\d[ -]?){6,}|(?:password|token|api[_ -]?key|secret)\s*[:=]\s*\S+/gi, "[private]")
    .replace(/^(?:[-*•]|\d+[.)])\s*/, "").trim().slice(0, 1200);
}

export function requests(input: EmailInput): Request[] {
  const found = new Map<string, Request>();
  const add = (topic: string, question: string) => {
    if (question) found.set(question.toLowerCase(), { topic, question });
  };
  const parts = [input.subject, ...input.body.split(/[\r\n]+|(?<=[?!.;])\s+|\s+and\s+(?=(?:how|where|why|what|when|can|could|will|do|is)\b)/i)];
  for (const [idx, raw] of parts.entries()) {
    const part = redact(raw);
    if (!part || /help (?:me |us )?with the following|could you (?:please )?help me with (?:these issues|this request)\??|^thanks\b|^thank you\b/i.test(part)) continue;
    let matched = false;
    for (const [topic, pattern, question] of intents) {
      if (pattern.test(part)) {
        add(topic, question);
        matched = true;
      }
    }
    if (!matched && (part.includes("?") || (idx && /^(?:please (?!help)|i need|i want|how (?:do|can)|we need|can you|could you|why |where |what )/i.test(part))))
      add("Other request", part);
  }
  if (!found.size) add("Customer request", redact(input.subject + ". " + input.body));
  return [...found.values()];
}

function categoryFor(text: string): Category {
  const rules: [Category, RegExp][] = [
    ["refund", /refund|reimburse|money back|reverse (?:a|the|my) charge/i],
    ["cancellation", /cancel|terminate|unsubscribe|stop (?:my |the )?(?:subscription|renewal|billing)/i],
    ["complaint", /complain|unacceptable|frustrat|angry|upset|disappointed|poor service|terrible|dissatisfied/i],
    ["quote", /\bquote|quotation|how much|cost estimate|estimate (?:the|for)|what (?:would|will) .*cost|pricing proposal/i],
    ["follow_up", /follow[ -]?up|following up|checking (?:back|in)|any update|previous (?:request|ticket|email)|still waiting|status of (?:my |the )?(?:case|ticket|request)/i],
    ["project", /custom (?:build|development|project|integration)|(?:build|develop|implement|integrate|migrat\w*|design) (?:my |our |a |an |the )?|project (?:plan|scope|request)/i],
    ["troubleshooting", /fail|problem|trouble|unable|error|doesn.t|isn.t|can.t|cannot|stuck|broken|missing|keeps loading|not (?:appear|work|visible|show|load|receiv)|declined|timed? out/i],
    ["how_to", /how |where |which |steps|instructions|guide|can i|can we/i],
  ];
  return rules.find(([, pattern]) => pattern.test(text))?.[0] ?? "troubleshooting";
}

const unknown = "I couldn’t verify this in the documentation. Could you share the page, the action you took and the result you expected?";
const noLookup = "I couldn’t check the documentation for this part. Could you share the page and the exact message you saw, with personal details removed?";
const privateClaim = /\b(?:your|this) (?:account|payment|transaction|subscription|membership|listing|profile|invoice) (?:is|was|has been|will be) (?:now |already )?(?:active|activated|approved|inactive|pending|failed|successful|paid|charged|visible|hidden|suspended|disabled|refunded|cancelled|processed)\b/i;

async function resolve(request: Request, lookup: Lookup): Promise<Issue> {
  const fallback = { ...request, sources: [], answer: unknown, status: "escalated" as const };
  try {
    const e = await lookup(request.question);
    const issue = { ...fallback, ...(e.escalation_id != null ? { escalationId: e.escalation_id } : {}) };
    if (e.answer_type === "CLARIFICATION_REQUIRED")
      return { ...issue, status: "clarify" };
    if (e.status !== "answered" || !e.answer.trim() || !e.sources.length ||
        !["OFFLINE_EXTRACTIVE_ANSWER", "APPROVED_EXPERT_ANSWER"].includes(e.answer_type ?? "") ||
        privateClaim.test(e.answer) || e.answer.length > 2400 ||
        draftIssue({ draft: e.answer, citations: e.sources.map((_, i) => i + 1) }, e))
      return issue;
    return { ...request, answer: e.answer.trim(), sources: e.sources, status: "answered" };
  } catch {
    return { ...fallback, status: "unavailable", answer: noLookup };
  }
}

export async function compose(input: EmailInput, lookup: Lookup) {
  const text = input.subject + "\n" + input.body;
  const requestsFound = requests(input);
  const issues: Issue[] = [];
  // Bound slow requests, but keep every outstanding question in the review record.
  for (let i = 0; i < requestsFound.length; i += 3) {
    const batch = requestsFound.slice(i, i + 3);
    issues.push(...await Promise.all(batch.map((r, j) => i + j < 12
      ? resolve(r, lookup) : { ...r, status: "escalated" as const, answer: unknown, sources: [] })));
  }
  const unresolved = issues.some(i => i.status !== "answered");
  const category = categoryFor(text);
  const personal = /\b(payment|invoice|charged|refund|account status|my (?:membership|profile|account|listing)|activation|personal|password|billing)\b/i.test(text);
  const urgency = /\burgent|immediately|asap|critical|deadline|outage|today\b/i.test(text)
    ? "urgent" : (personal || category === "troubleshooting" ? "soon" : "routine");
  const topics = [...new Set(issues.map(i => i.topic))].join(", ");
  const label: Label = {
    category, urgency, risk: personal ? "high" : "low",
    summary: topics, intent: topics === "Customer request" || topics === "Other request" ? redact(input.subject) : topics,
    requiredAction: unresolved ? "Resolve flagged questions with support. Check any account details before replying."
      : personal ? "Check the customer record separately. Review the documented guidance before replying."
      : "Check the cited guidance and approve or edit the reply.",
    ambiguous: unresolved, question: issues[0]!.question,
  };
  const lines = ["Hello,", "", "Thanks for reaching out. Here’s what I can share about your request.", ""];
  if (personal) lines.push("I can offer general guidance, but I can’t confirm your account or transaction status from this email.", "");
  const sources: Evidence["sources"] = [];
  for (const [n, issue] of issues.entries()) {
    const refs: number[] = [];
    for (const s of issue.sources) {
      let idx = sources.findIndex(t => t.url === s.url);
      if (idx === -1) idx = sources.push(s) - 1;
      refs.push(idx + 1);
    }
    const name = issue.topic === "Other request" ? "Question " + (n + 1) : issue.topic;
    lines.push(name + (refs.length ? " " + [...new Set(refs)].map(i => "[" + i + "]").join(" ") : ""), issue.answer, "");
  }
  if (issues.some(i => i.topic === "Payment problem"))
    lines.push("If checkout is still loading, please share the approximate time and any error message. Please leave out card details, passwords and verification codes.", "");
  if (sources.length) lines.push("Documentation", ...sources.map((s, n) => "[" + (n + 1) + "] " + s.title + " — " + s.url), "");
  lines.push("Best regards,", "Support team");
  let draft = lines.join("\n");
  // An oversized or unsafe assembled message gets a clarification draft, never an unreviewed excerpt.
  const reviewOnly = draft.length > 11500 || (sources.length > 0 &&
    Boolean(draftIssue({ draft, citations: sources.map((_, i) => i + 1) },
      { answer: issues.map(i => i.answer).join("\n"), sources })));
  if (reviewOnly)
    draft = "Hello,\n\nThanks for your message. Your request needs individual review. Could you confirm which page or process you need help with first?\n\nBest regards,\nSupport team";
  const evidence: Evidence = {
    status: unresolved || reviewOnly ? "escalated" : "answered",
    sources: reviewOnly ? [] : sources,
    answer_type: "OFFLINE_DOCUMENTATION",
    answer: reviewOnly ? unknown : issues.map(i => i.answer).join("\n\n"),
  };
  return { issues, label, evidence, draft, needsHuman: unresolved || reviewOnly || personal || issues.length !== 1 };
}
