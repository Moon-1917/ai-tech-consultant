import { useState } from "react";
import { Mail, Plus, RotateCcw, ShieldCheck, Trash2, UserRoundCheck } from "lucide-react";
import {
  api,
  Badge,
  Fields,
  Fold,
  label,
  Loading,
  Meter,
  Problem,
  Refresh,
  Sources,
  Source,
  useAction,
  useLoad,
  when,
} from "./common";
type Email = {
  draftingMode?: "deterministic" | "external";
  issues?: { question: string; topic: string; status: string; answer: string; sources: Source[]; escalationId?: number }[];
  id: string;
  subject: string;
  body: string;
  status: string;
  category: string | null;
  risk: string | null;
  summary: string;
  draft: string | null;
  finalReply: string | null;
  sources: Source[];
  reason: string;
  followUp: string;
  classification: { urgency: string; intent: string; requiredAction: string; ambiguous: boolean } | null;
  autonomous: boolean;
  createdAt: string;
  updatedAt: string;
  deletedAt?: string;
  evidence: { answer: string; status: string; sources: Source[]; escalation_id?: number } | null;
  promptVersion: number;
  model: string;
  history: { action: string; detail: string; at: string }[];
};
type Freedom = { category: string; streak: number; eligible: boolean };
type InboxHealth = { offlineDrafting: boolean; credentialsConfigured: boolean };
async function checkOffline() {
  const health = await api<InboxHealth>("inbox/health");
  if (!health.offlineDrafting)
    throw new Error("Restart the updated Inbox service to enable offline drafting.");
}
type Regression = {
  candidatePassed: number;
  evaluated: number;
  comparedDrafts: number;
  preferenceWins: number;
  preferenceLosses: number;
  regressions: string[];
  failed: string[];
};
type Version = {
  id: number;
  parent: number | null;
  tips: string[];
  regression: Regression | null;
};
type FeedbackState = {
  active: number;
  versions: Version[];
  history: unknown[];
};
const actionNames: Record<string, string> = {
  approve: "Approve original",
  edit: "Send edited reply",
  replace: "Send replacement",
  reject: "Reject",
  escalate: "Escalate",
};

export default function Inbox() {
  const [version, refresh] = useState(0),
    [id, select] = useState(""),
    [filter, setFilter] = useState("");
  const [subject, setSubject] = useState(""),
    [body, setBody] = useState(""),
    [requestId, newId] = useState(() => crypto.randomUUID());
  const [compose, toggle] = useState(false),
    [mode, setMode] = useState("offline"),
    [tab, view] = useState("Messages");
  const deleted = tab === "Deleted",
    folder = deleted ? "?deleted=true" : "";
  const list = useLoad<Email[]>("inbox/emails" + folder, version),
    health = useLoad<InboxHealth>("inbox/health", version),
    autonomy = useLoad<Freedom[]>("inbox/autonomy", version),
    action = useAction();
  const reload = () => refresh((v) => v + 1);
  async function receive() {
    if (mode === "offline") await checkOffline();
    else if (!confirm("Send this email to the configured external AI provider? This may incur charges.")) return;
    let response: Email;
    try {
      response = await api<Email>("inbox/emails?mode=" + mode, { id: requestId, subject, body });
    } catch (error) {
      try {
        response = await api<Email>("inbox/emails/" + requestId);
      } catch {
        throw error;
      }
    }
    select(response.id);
    setSubject("");
    setBody("");
    setFilter("");
    setMode("offline");
    newId(crypto.randomUUID());
    toggle(false);
    reload();
    if (response.status === "blocked") action.notify("Email saved. Drafting is blocked.", "warn");
    else action.notify(response.draftingMode === "deterministic" ? "Offline draft prepared." : "Email added to the simulated inbox.");
  }
  const visible = list.value?.filter((row) => !filter || row.category === filter);
  const current = visible?.find((row) => row.id === id) ?? visible?.[0];
  return (
    <>
      <div className="tabs" style={{ flexWrap: "wrap" }}>
        {["Messages", "Deleted", "Autonomy", "Feedback"].map((t) => (
          <button
            key={t}
            aria-pressed={t === tab}
            onClick={() => {
              if (t !== tab) setFilter("");
              view(t);
            }}
          >
            {t}
          </button>
        ))}
      </div>
      <Problem text={action.error || list.error || autonomy.error} />
      {(tab === "Messages" || deleted) && (
        <>
          <section className="panel composer">
            <div className="panel-title">
              <h2>
                {deleted ? <Trash2 /> : <Mail />}
                {deleted ? "Deleted emails" : "Simulated inbox"}
              </h2>
              <div className="actions">
                <Refresh onClick={reload} busy={list.loading} />
                {!deleted && (
                  <button
                    className="primary"
                    aria-expanded={compose}
                    disabled={action.busy}
                    onClick={() => toggle(!compose)}
                  >
                    {compose ? (
                      "Close form"
                    ) : (
                      <>
                        <Plus size={16} />
                        Add an email
                      </>
                    )}
                  </button>
                )}
              </div>
            </div>
            {deleted && <p>Restore a message to resume review. Restoring never sends a reply.</p>}
            {!deleted && compose && (
              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  action.perform(receive);
                }}
              >
                <label>
                  Subject
                  <input
                    required
                    disabled={action.busy}
                    maxLength={300}
                    value={subject}
                    onChange={(e) => setSubject(e.target.value)}
                  />
                </label>
                <label>
                  Email body
                  <textarea
                    required
                    rows={5}
                    disabled={action.busy}
                    maxLength={16000}
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                  />
                </label>
                <label>
                  Drafting mode
                  <select value={mode} disabled={action.busy} onChange={(e) => setMode(e.target.value)}>
                    <option value="offline">Offline · Deterministic documentation</option>
                    <option value="live" disabled={!health.value?.credentialsConfigured}>External AI provider</option>
                  </select>
                </label>
                <div className="actions">
                  <button className="primary" disabled={action.busy || !subject.trim() || !body.trim()}>
                    {action.busy ? "Preparing draft…" : "Create draft"}
                  </button>
                  <small>{mode === "offline" ? "Uses local documentation. No model calls." : "External generation may incur charges."} Delivery is simulated.</small>
                </div>
              </form>
            )}
          </section>
          <div className="split">
            <section className="panel records">
              <label>
                Category
                <select value={filter} onChange={(e) => setFilter(e.target.value)}>
                  <option value="">All categories</option>
                  {autonomy.value?.map((c) => (
                    <option key={c.category} value={c.category}>
                      {label(c.category)}
                    </option>
                  ))}
                </select>
              </label>
              {list.loading && !visible && <Loading />}
              {visible?.length === 0 && (
                <p className="empty">
                  {filter
                    ? "No matching emails."
                    : deleted
                      ? "No deleted emails."
                      : "Your inbox is empty."}
                </p>
              )}
              {visible?.map((row) => (
                <button
                  className="record"
                  aria-pressed={current?.id === row.id}
                  key={row.id}
                  onClick={() => select(row.id)}
                >
                  <b>{row.subject}</b>
                  <small>
                    {row.category ? label(row.category) : "Unclassified"} ·{" "}
                    {when(row.deletedAt ?? row.createdAt)}
                  </small>
                  <span className="tags">
                    <Badge>{label(row.status)}</Badge>
                    {row.risk && <Badge>{label(row.risk) + " risk"}</Badge>}
                  </span>
                </button>
              ))}
            </section>
            {current ? (
              <EmailReview
                key={current.id + current.updatedAt}
                id={current.id}
                folder={folder}
                offlineAvailable={health.value?.offlineDrafting === true}
                refresh={reload}
              />
            ) : (
              <section className="panel empty">
                <Mail />
                {deleted
                  ? "Select a deleted email to restore it."
                  : "Select an email to review its draft and evidence."}
              </section>
            )}
          </div>
        </>
      )}
      {tab === "Autonomy" && (
        <section className="panel">
          <h2>
            <ShieldCheck />
            Autonomous sending
          </h2>
          <p>
            Only low-risk how-to replies can qualify after 20 consecutive unchanged human approvals.
            Other categories always require review. All delivery is simulated.
          </p>
          <div className="streaks">
            {autonomy.value?.map((v) => (
              <div key={v.category}>
                <div className="panel-title">
                  <b>{label(v.category)}</b>
                  <Badge>{v.eligible && v.streak >= 20 ? "Eligible" : "Human review"}</Badge>
                </div>
                <Meter value={v.streak} name={label(v.category) + " unchanged approvals"} />
                <div className="panel-title">
                  <small>{v.streak} / 20 approvals</small>
                  {v.streak > 0 && (
                    <button
                      disabled={action.busy}
                      onClick={() => {
                        if (confirm("Reset approvals for " + label(v.category) + "?"))
                          action.perform(async () => {
                            await api("inbox/autonomy/" + v.category + "/revoke", {});
                            action.notify("Approval streak reset.");
                            reload();
                          });
                      }}
                    >
                      Reset streak
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
      {tab === "Feedback" && <Feedback version={version} refresh={reload} />}
    </>
  );
}
function EmailReview({ id, folder, refresh, offlineAvailable }: { id: string; folder: string; refresh: () => void; offlineAvailable: boolean }) {
  const item = useLoad<Email>("inbox/emails/" + id + folder),
    a = useAction(),
    [reply, setReply] = useState<string | null>(null);
  if (!item.value) return item.error ? <Problem text={item.error} /> : <Loading>Opening email…</Loading>;
  const x = item.value,
    text = reply ?? x.draft ?? "",
    c = x.classification;
  const deterministic = x.draftingMode === "deterministic";
  async function move() {
    if (!x.deletedAt) {
      const unsaved = reply !== null && reply !== (x.draft ?? "");
      if (
        !confirm(
          "Move “" +
            x.subject +
            "” to Deleted? You can restore it later." +
            (unsaved ? " Unsaved reply edits will be lost." : ""),
        )
      )
        return;
    }
    await api("inbox/emails/" + id + (x.deletedAt ? "/restore" : "/delete"), {});
    a.notify(x.deletedAt ? "Email restored to Messages." : "Email moved to Deleted.");
    refresh();
  }
  async function review(act: string) {
    if (!confirm(actionNames[act] + " in this simulated inbox?")) return;
    await api("inbox/emails/" + id + "/review", {
      action: act,
      ...(["edit", "replace"].includes(act) ? { reply: text } : {}),
    });
    a.notify(
      ["edit", "replace", "approve"].includes(act)
        ? "Reply approved. Simulated delivery complete."
        : "Review decision recorded.",
    );
    refresh();
  }
  const actions =
    x.status === "review"
      ? ["approve", "edit", "replace", "reject", "escalate"]
      : ["blocked", "escalated"].includes(x.status)
        ? ["replace"]
        : [];
  const decision = x.history
    .slice()
    .reverse()
    .find((h) => ["approve", "edit", "replace"].includes(h.action))?.action;
  return (
    <section className="panel review">
      <div className="panel-title">
        <h2>{x.subject}</h2>
        <div className="actions">
          <Badge>{label(x.status)}</Badge>
          <button disabled={a.busy || x.status === "processing"} onClick={() => a.perform(move)}>
            {x.deletedAt ? <RotateCcw size={16} /> : <Trash2 size={16} />}
            {x.deletedAt ? "Restore" : "Delete"}
          </button>
        </div>
      </div>
      <div className="tags">
        {deterministic && <Badge>Offline · Deterministic</Badge>}
        {x.draftingMode === "external" && <Badge>External AI</Badge>}
        {x.category && <Badge>{label(x.category)}</Badge>}
        {x.risk && <Badge>{label(x.risk) + " risk"}</Badge>}
        {c && <Badge>{label(c.urgency)}</Badge>}
        {c?.ambiguous && <Badge tone="warn">Needs clarification</Badge>}
      </div>
      <blockquote>{x.body}</blockquote>
      {c && (
        <>
          <h3>Customer intent</h3>
          <p>{c.intent}</p>
          <p className="muted">{c.requiredAction}</p>
        </>
      )}
      {deterministic && <p className="note">Draft generated using offline documentation-based mode.</p>}
      {x.reason && <p className="note">{x.status === "blocked" && offlineAvailable
        ? "The previous attempt stopped. Retry with local documentation or write a replacement below."
        : x.reason}</p>}
      {x.issues?.length ? (
        <Fold title={"Questions and evidence (" + x.issues.length + ")"}>
          {x.issues.map((issue, i) => (
            <div key={i}>
              <strong>{issue.topic}</strong> <Badge>{label(issue.status)}</Badge>
              <p>{issue.question}</p>
              <blockquote>{issue.answer}</blockquote>
              {issue.escalationId && <a href="#Knowledge">Expert case #{issue.escalationId}</a>}
              <Sources items={issue.sources} />
            </div>
          ))}
        </Fold>
      ) : x.evidence && (
        <Fold
          title={
            <>
              Knowledge Brain <Badge>{label(x.evidence.status)}</Badge>
            </>
          }
        >
          <p>{x.evidence.answer}</p>
          {x.evidence.escalation_id && <a href="#Knowledge">Expert case #{x.evidence.escalation_id}</a>}
          <Sources items={x.evidence.sources ?? []} />
        </Fold>
      )}
      {!!x.sources?.length && (
        <>
          <h3>Cited sources</h3>
          <Sources items={x.sources} />
        </>
      )}
      {x.followUp && <p>Follow-up · {x.followUp}</p>}
      {!x.deletedAt && x.status === "blocked" && (
        <button
          disabled={a.busy}
          onClick={() =>
            a.perform(async () => {
              try {
                if (text && !confirm("Replace this unsaved reply with an offline draft?")) return;
                await checkOffline();
                await api("inbox/emails/" + id + "/retry?mode=offline", {});
                a.notify("Offline draft ready for review.");
              } finally {
                refresh();
              }
            })
          }
        >
          Retry offline
        </button>
      )}
      {!x.deletedAt && !!actions.length && (
        <>
          <label>
            {x.draft ? (text === x.draft ? (deterministic ? "Offline draft" : "AI draft") : "Human-edited reply") : "Human replacement"}
            <textarea
              disabled={a.busy}
              rows={deterministic ? 14 : 6}
              maxLength={12000}
              value={text}
              onChange={(e) => setReply(e.target.value)}
            />
          </label>
          <div className="actions">
            {actions.map((act) => (
              <button
                key={act}
                className={act === "approve" || (act === "replace" && !x.draft) ? "primary" : ""}
                disabled={
                  a.busy ||
                  (act === "approve" && text !== x.draft) ||
                  (["edit", "replace"].includes(act) && (!text.trim() || text === x.draft))
                }
                onClick={() => a.perform(() => review(act))}
              >
                {actionNames[act]}
              </button>
            ))}
          </div>
        </>
      )}
      {a.busy && <Loading>Updating message…</Loading>}
      <Problem text={a.error} />
      {x.finalReply && (
        <div className="answer">
          <h3>
            <UserRoundCheck size={16} />
            {x.autonomous
              ? "Autonomous reply"
              : decision === "edit"
                ? "Human-edited and approved"
                : decision === "replace"
                  ? "Human-written and approved"
                  : "Human-approved reply"}
          </h3>
          <blockquote>{x.finalReply}</blockquote>
          <Badge>Simulated delivery</Badge>
        </div>
      )}
      {x.draft && (
        <Fold title="Original AI draft">
          <blockquote>{x.draft}</blockquote>
        </Fold>
      )}
      <Fold title="Classification and history">
        <p>{x.summary}</p>
        <Fields value={x.classification} />
        <p>
          Prompt v{x.promptVersion} · {x.model}
        </p>
        <Fields value={x.history} />
      </Fold>
    </section>
  );
}
function Feedback({ version, refresh }: { version: number; refresh: () => void }) {
  const list = useLoad<FeedbackState>("inbox/feedback", version),
    a = useAction(),
    state = list.value;
  async function command(v: Version, act: string) {
    if (
      act === "evaluate" &&
      !confirm(
        "Run 20 live comparisons against the active prompt? This can use up to 60 inbox model calls plus Knowledge Brain calls and may incur charges.",
      )
    )
      return;
    if (
      act !== "evaluate" &&
      !confirm("Switch to prompt v" + v.id + " and reset category approval streaks?")
    )
      return;
    await api("inbox/feedback/" + v.id + "/" + act, act === "evaluate" ? { allowPaidCalls: true } : {});
    a.notify("Feedback policy updated.");
    refresh();
  }
  const parent = state?.versions.find((v) => v.id === state.active)?.parent;
  return (
    <section className="panel">
      <h2>Feedback versions</h2>
      <Problem text={a.error || list.error} />
      {state && (
        <>
          <p>Active prompt v{state.active}</p>
          <button
            disabled={a.busy}
            onClick={() =>
              a.perform(async () => {
                await api("inbox/feedback/candidates", {});
                a.notify("Candidate created for review.");
                refresh();
              })
            }
          >
            Build candidate from approved edits
          </button>
          {state.versions.map((v) => (
            <Fold key={v.id} title={"Version " + v.id + (v.id === state.active ? " · active" : "")}>
              <Fields value={v.tips} />
              {v.regression && <Fields value={v.regression} />}
              <div className="actions">
                {v.parent === state.active && (
                  <>
                    <button disabled={a.busy} onClick={() => a.perform(() => command(v, "evaluate"))}>
                      Run live comparison
                    </button>
                    <button
                      disabled={a.busy || !v.regression || !!v.regression.regressions.length}
                      onClick={() => a.perform(() => command(v, "activate"))}
                    >
                      Activate tested version
                    </button>
                  </>
                )}
                {v.id === parent && (
                  <button disabled={a.busy} onClick={() => a.perform(() => command(v, "rollback"))}>
                    Restore this version
                  </button>
                )}
              </div>
            </Fold>
          ))}
          <Fold title="Policy history">
            <Fields value={state.history} />
          </Fold>
        </>
      )}
      {a.busy && <p role="status">Processing feedback…</p>}
    </section>
  );
}
