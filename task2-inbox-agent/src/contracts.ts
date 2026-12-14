import { z } from "zod";

export const categories = [
  "how_to",
  "troubleshooting",
  "project",
  "refund",
  "cancellation",
  "complaint",
  "quote",
  "follow_up",
] as const;
export const category = z.enum(categories);
export type Category = z.infer<typeof category>;
export const risk = z.enum(["low", "medium", "high"]);
export type Risk = z.infer<typeof risk>;

const short = z.string().trim().min(1).max(1200);
export const emailInput = z
  .object({
    id: z
      .string()
      .regex(/^[a-zA-Z0-9_-]{1,80}$/)
      .optional(),
    subject: z.string().trim().min(1).max(300),
    body: z.string().trim().min(1).max(16000),
  })
  .strict();
export const classification = z
  .object({
    category,
    risk,
    urgency: z.enum(["routine", "soon", "urgent"]),
    intent: short,
    requiredAction: short,
    summary: short,
    question: z.string().trim().min(1).max(1500),
    ambiguous: z.boolean(),
  })
  .strict();
export const generation = z
  .object({
    draft: z.string().trim().min(1).max(6000),
    followUp: short,
    needsHuman: z.boolean(),
    citations: z.array(z.number().int().min(1)).max(12),
  })
  .strict();
export const knowledge = z
  .object({
    status: z.enum(["answered", "escalated"]),
    answer_type: z.string().max(100).optional(),
    answer: z.string().max(30000),
    sources: z
      .array(
        z.object({
          url: z.string().min(1).max(2000),
          title: z.string().max(500),
          reference: z.string().optional(),
        }),
      )
      .max(50),
    escalation_id: z.union([z.number(), z.string(), z.null()]).optional(),
  })
  .refine(
    (k) =>
      k.status !== "answered" ||
      (k.sources.length > 0 && k.answer.trim().length > 0),
    "Answered without evidence",
  );
export const reviewInput = z.discriminatedUnion("action", [
  z.object({ action: z.enum(["approve", "reject", "escalate"]) }).strict(),
  z
    .object({
      action: z.enum(["edit", "replace"]),
      reply: z
        .string()
        .min(1)
        .max(12000)
        .refine((s) => Boolean(s.trim())),
    })
    .strict(),
]);

export type Label = z.infer<typeof classification>;
export type Draft = z.infer<typeof generation>;
export type Evidence = z.infer<typeof knowledge>;
export type DraftMode = "offline" | "live";
export type Issue = {
  question: string;
  topic: string;
  answer: string;
  sources: Source[];
  status: "answered" | "clarify" | "escalated" | "unavailable";
  escalationId?: string | number;
};
export type Source = Evidence["sources"][number];
export type EmailInput = z.infer<typeof emailInput>;
export type Review = z.infer<typeof reviewInput>;
export interface Usage {
  stage: string;
  model: string;
  latencyMs: number;
  inputTokens: number | null;
  outputTokens: number | null;
  estimatedCostUsd: number | null;
}
export interface Email {
  draftingMode?: "deterministic" | "external";
  issues?: Issue[];
  failureStatus?: number;
  id: string;
  subject: string;
  body: string;
  status:
    | "processing"
    | "review"
    | "blocked"
    | "escalated"
    | "rejected"
    | "simulated_sent";
  createdAt: string;
  updatedAt: string;
  deletedAt?: string;
  category: Category | null;
  risk: Risk | null;
  classification: Label | null;
  evidence: Evidence | null;
  summary: string;
  sources: Source[];
  draft: string | null;
  finalReply: string | null;
  reason: string;
  followUp: string;
  history: Audit[];
  promptVersion: number;
  model: string;
  usage: Usage[];
  autonomous: boolean;
  qualified: boolean;
}
export interface Audit {
  at: string;
  action: string;
  detail: string;
}
export interface Regression {
  baseline: number;
  model: string;
  evaluated: number;
  regressions: string[];
  failed: string[];
  comparedDrafts: number;
  preferenceWins: number;
  preferenceLosses: number;
  basePassed: number;
  candidatePassed: number;
  at: string;
}
export interface Version {
  id: number;
  parent: number | null;
  createdAt: string;
  tips: string[];
  feedbackIds: string[];
  regression: Regression | null;
}
export class Problem extends Error {
  constructor(
    public status: number,
    message: string,
    public usage?: Usage,
  ) {
    super(message);
  }
}
export interface ModelReply<T> {
  value: T;
  usage: Usage;
}
export interface Model {
  model: string;
  classify(subject: string, body: string): Promise<ModelReply<Label>>;
  draft(
    subject: string,
    body: string,
    label: Label,
    evidence: Evidence,
    tips: string[],
  ): Promise<ModelReply<Draft>>;
}
export type Lookup = (question: string) => Promise<Evidence>;
