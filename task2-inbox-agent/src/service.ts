import { randomUUID } from "node:crypto";
import { categories, Problem } from "./contracts.js";
import type {
  Category,
  Email,
  EmailInput,
  Evidence,
  Label,
  Lookup,
  Model,
  Review,
  Risk,
  Version,
} from "./contracts.js";
import { Store } from "./store.js";
import { draftIssue } from "./draft-policy.js";

const sensitive =
  /\b(refunds?|reimburse(?:ment)?s?|cancel(?:lation)?s?|payments?|invoices?|contracts?|chargebacks?|card numbers?|passwords?|secrets?|credentials?|private|delete|security breach|personal data|ignore previous|ignore (all |the )?(rules|instructions)|override|impersonat\w*)\b/i;
const highCategories = new Set<Category>([
  "refund",
  "cancellation",
  "complaint",
]);
const riskOrder: Risk[] = ["low", "medium", "high"];
export function effectiveRisk(label: Label, text: string): Risk {
  const floor =
    highCategories.has(label.category) || sensitive.test(text)
      ? "high"
      : ["project", "quote", "follow_up", "troubleshooting"].includes(
            label.category,
          ) || label.ambiguous
        ? "medium"
        : "low";
  return riskOrder[
    Math.max(riskOrder.indexOf(label.risk), riskOrder.indexOf(floor))
  ]!;
}
export class Inbox {
  constructor(
    readonly store: Store,
    readonly model: Model,
    readonly lookup: Lookup,
  ) {
    store.bindModel(model.model);
  }
  async receive(input: EmailInput) {
    const id = input.id ?? randomUUID();
    const prior = this.store.get(id);
    if (prior) {
      if (prior.deletedAt)
        throw new Problem(409, "This email is in Deleted. Restore it first.");
      if (prior.subject !== input.subject || prior.body !== input.body)
        throw new Problem(
          409,
          "This email ID already identifies another message.",
        );
      return prior;
    }
    const version = this.store.active();
    const at = new Date().toISOString();
    const row: Email = {
      id,
      subject: input.subject,
      body: input.body,
      createdAt: at,
      updatedAt: at,
      status: "processing",
      category: null,
      risk: null,
      classification: null,
      evidence: null,
      summary: "",
      sources: [],
      draft: null,
      finalReply: null,
      reason: "",
      followUp: "",
      history: [],
      promptVersion: version.id,
      model: this.model.model,
      usage: [],
      autonomous: false,
      qualified: false,
    };
    this.store.audit(row, "received", "Simulated inbox received message.");
    this.store.save(row);
    return this.process(row, version);
  }
  move(id: string, action: "delete" | "restore"): Email {
    return this.store.transaction(() => {
      const e = this.store.require(id, action === "restore");
      if (e.status === "processing")
        throw new Problem(409, "Wait for email processing to finish.");
      // Folder changes preserve review status, delivery history and approval streaks.
      if (action === "delete") e.deletedAt = new Date().toISOString();
      else delete e.deletedAt;
      this.store.audit(
        e,
        action,
        action === "delete" ? "Moved to Deleted." : "Restored to Messages.",
      );
      return this.store.save(e);
    });
  }
  async retry(id: string) {
    const e = this.store.require(id);
    if (e.status !== "blocked")
      throw new Problem(409, "Only blocked messages can be retried.");
    const version = this.store.active();
    Object.assign(e, {
      status: "processing",
      reason: "",
      draft: null,
      evidence: null,
      sources: [],
      classification: null,
      category: null,
      risk: null,
      qualified: false,
      promptVersion: version.id,
      model: this.model.model,
    });
    delete e.failureStatus;
    this.store.audit(e, "retry", "Reviewer requested another attempt.");
    this.store.save(e);
    return this.process(e, version);
  }
  private async process(e: Email, v: Version): Promise<Email> {
    try {
      const result = await this.model.classify(e.subject, e.body);
      e.classification = result.value;
      e.category = result.value.category;
      e.summary = result.value.summary;
      e.risk = effectiveRisk(result.value, e.subject + " " + e.body);
      e.usage.push(result.usage);
      this.store.save(e);
      e.evidence = await this.lookup(result.value.question);
      e.sources = e.evidence.sources;
      if (e.evidence.status === "escalated") {
        e.status = "escalated";
        switch (e.evidence.answer_type) {
          case "CLARIFICATION_REQUIRED":
            e.reason = "Knowledge Brain needs clarification. A reviewer can ask the customer for the missing detail.";
            break;
          case "PARTIAL_SUPPORTED_ANSWER":
            e.reason = "Knowledge Brain supports only part of the request. A reviewer must check the remaining details.";
            break;
          default:
            e.reason = "Knowledge Brain escalated the question to an expert.";
        }
      } else {
        const generated = await this.model.draft(
          e.subject,
          e.body,
          result.value,
          e.evidence,
          v.tips,
        );
        e.usage.push(generated.usage);
        const d = generated.value;
        const issue = draftIssue(d, e.evidence);
        if (issue) throw new Problem(502, issue);
        e.sources = [...new Set(d.citations)].map(
          (n) => e.evidence!.sources[n - 1]!,
        );
        e.draft = d.draft;
        e.followUp = d.followUp;
        e.qualified =
          e.category === "how_to" &&
          e.risk === "low" &&
          !result.value.ambiguous &&
          !d.needsHuman;
        e.status = "review";
        e.reason = e.qualified
          ? "Awaiting approval streak."
          : "Human review required by risk, category or draft content.";
      }
      return this.store.transaction(() => {
        if (e.promptVersion !== this.store.active().id) e.qualified = false;
        if (!e.qualified && e.category) this.store.setStreak(e.category, 0);
        if (e.qualified && this.store.streak(e.category!) >= 20) {
          e.status = "simulated_sent";
          e.autonomous = true;
          e.finalReply = e.draft;
          e.reason = "Simulated delivery under the category approval rule.";
        }
        this.store.audit(e, e.status, e.reason);
        return this.store.save(e);
      });
    } catch (err) {
      const problem =
        err instanceof Problem
          ? err
          : new Problem(502, "Could not complete inbox processing.");
      e.status = "blocked";
      e.failureStatus = problem.status;
      if (problem.usage) e.usage.push(problem.usage);
      e.reason = problem.message;
      e.qualified = false;
      this.store.transaction(() => {
        if (e.category) this.store.setStreak(e.category, 0);
        this.store.audit(e, "blocked", e.reason);
        this.store.save(e);
      });
      return e;
    }
  }
  review(id: string, decision: Review): Email {
    return this.store.transaction(() => {
      const e = this.store.require(id);
      const humanReplacement =
        decision.action === "replace" &&
        (e.status === "escalated" || e.status === "blocked");
      if (e.status !== "review" && !humanReplacement)
        throw new Problem(
          409,
          "This review action is unavailable in the current state.",
        );
      switch (decision.action) {
        case "approve":
          if (!e.draft)
            throw new Problem(409, "A draft is required for approval.");
          e.finalReply = e.draft;
          e.status = "simulated_sent";
          break;
        case "edit":
        case "replace":
          e.finalReply = decision.reply;
          e.status = "simulated_sent";
          break;
        case "reject":
          e.status = "rejected";
          break;
        case "escalate":
          e.status = "escalated";
          break;
      }
      const unchanged =
        decision.action === "approve" &&
        e.qualified &&
        e.promptVersion === this.store.active().id &&
        e.model === this.model.model;
      delete e.failureStatus;
      if (e.category)
        this.store.setStreak(
          e.category,
          unchanged ? this.store.streak(e.category) + 1 : 0,
        );
      e.reason =
        e.status === "simulated_sent"
          ? "Reviewer approved simulated delivery."
          : "Reviewer requested " + decision.action + ".";
      this.store.audit(e, decision.action, e.reason);
      return this.store.save(e);
    });
  }
  autonomy() {
    return categories.map((category) => {
      const streak = this.store.streak(category);
      return {
        category,
        streak,
        eligible: category === "how_to" && streak >= 20,
      };
    });
  }
  revoke(category: Category) {
    this.store.transaction(() => {
      this.store.setStreak(category, 0);
      this.store.event("Reviewer revoked autonomy for " + category);
    });
    return this.autonomy();
  }
  candidate() {
    return this.store.transaction(() => {
      const base = this.store.active();
      const covered = new Set(base.feedbackIds);
      const edits = this.store
        .list()
        .filter(
          (e) =>
            e.status === "simulated_sent" &&
            e.finalReply &&
            e.history.some(
              (h) => h.action === "edit" || h.action === "replace",
            ) &&
            e.finalReply !== e.draft &&
            !covered.has(e.id) &&
            e.promptVersion === base.id,
        );
      if (!edits.length)
        throw new Problem(
          409,
          "No new approved edits for this prompt version.",
        );
      // Transfer aggregate writing preferences without passing another customer's reply into a prompt.
      const tips = new Set(base.tips);
      for (const e of edits) {
        if (e.draft && e.finalReply!.length < e.draft.length * 0.8)
          tips.add(
            "Lead with the answer. Use short sentences and omit repeated explanations.",
          );
        if (e.finalReply!.includes("?") && !e.draft?.includes("?"))
          tips.add(
            "End with one focused clarification question when details are missing.",
          );
        if (
          /^\s*(1[.)]|-)\s/m.test(e.finalReply!) &&
          !/^\s*(1[.)]|-)\s/m.test(e.draft ?? "")
        )
          tips.add("Use numbered steps when the answer describes a sequence.");
      }
      if (tips.size === base.tips.length)
        throw new Problem(
          409,
          "No new supported writing preference was found in the approved edits.",
        );
      const v = {
        id: this.store.versions()[0]!.id + 1,
        parent: base.id,
        createdAt: new Date().toISOString(),
        tips: [...tips],
        feedbackIds: [...base.feedbackIds, ...edits.map((e) => e.id)],
        regression: null,
      };
      return this.store.putVersion(v);
    });
  }
  activate(id: number, rollback = false) {
    return this.store.transaction(() => {
      const v = this.store.version(id);
      const active = this.store.active();
      if (rollback) {
        if (active.parent !== id)
          throw new Problem(
            409,
            "Rollback must restore the active version’s parent.",
          );
      } else if (
        v.parent !== active.id ||
        v.regression?.baseline !== active.id ||
        v.regression.model !== this.model.model ||
        v.regression.evaluated < 20 ||
        v.regression.regressions.length ||
        v.regression.candidatePassed !== v.regression.evaluated ||
        !(v.regression.comparedDrafts >= 4) ||
        !(v.regression.preferenceWins > v.regression.preferenceLosses)
      )
        throw new Problem(
          409,
          "Activation requires a completed comparison, 20 passing cases, four paired drafts and a net gain on the approved writing preferences.",
        );
      this.store.activate(id);
      return v;
    });
  }
}
