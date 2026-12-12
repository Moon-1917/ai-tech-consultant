import { useState } from "react";
import {
  api,
  Badge,
  Fields,
  label,
  Problem,
  Refresh,
  Sources,
  Source,
  useAction,
  useLoad,
} from "./common";

type Email = {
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
  classification: unknown;
  evidence: { answer: string } | null;
  promptVersion: number;
  model: string;
  history: unknown;
};
type Freedom = { category: string; streak: number; eligible: boolean };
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
    [requestId, newRequestId] = useState(() => crypto.randomUUID());
  const list = useLoad<Email[]>("inbox/emails", version),
    autonomy = useLoad<Freedom[]>("inbox/autonomy", version),
    action = useAction();
  const reload = () => refresh((v) => v + 1);
  async function receive() {
    try {
      await api<Email>("inbox/emails", { id: requestId, subject, body });
    } catch (err) {
      try {
        await api<Email>("inbox/emails/" + requestId);
      } catch {
        throw err;
      }
    }
    select(requestId);
    setSubject("");
    setBody("");
    setFilter("");
    newRequestId(crypto.randomUUID());
    reload();
  }
  const visible = list.value?.filter(
    (row) => !filter || row.category === filter,
  );
  return (
    <>
      <section className="panel">
        <div className="panel-title">
          <h2>Simulated inbox</h2>
          <Refresh onClick={reload} />
        </div>
        <details>
          <summary>Add an email</summary>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void action.perform(receive);
            }}
          >
            <label>
              Subject
              <input
                required
                maxLength={300}
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
              />
            </label>
            <label>
              Email body
              <textarea
                required
                maxLength={16000}
                value={body}
                onChange={(e) => setBody(e.target.value)}
              />
            </label>
            <button disabled={action.busy} className="primary">
              {action.busy ? "Preparing draft…" : "Create draft"}
            </button>
          </form>
        </details>
        <Problem text={action.error || list.error} />
        <label>
          Category
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="">All categories</option>
            {autonomy.value?.map((v) => (
              <option key={v.category} value={v.category}>
                {label(v.category)}
              </option>
            ))}
          </select>
        </label>
        {visible?.length === 0 && (
          <p className="empty">
            {filter
              ? "No emails match this category."
              : "Your inbox is empty. Add an email to prepare a draft."}
          </p>
        )}
        {visible?.map((row) => (
          <button
            className={"row " + (row.id === id ? "selected" : "")}
            key={row.id}
            onClick={() => select(row.id)}
          >
            <b>{row.subject}</b>
            <span>{label(row.status)}</span>
            {row.risk && <Badge>{row.risk} risk</Badge>}
          </button>
        ))}
      </section>
      {id && <EmailReview key={id + version} id={id} refresh={reload} />}
      <section className="panel">
        <h2>Autonomous sending</h2>
        <p>
          Low-risk how-to replies qualify after 20 unchanged human approvals.
          Delivery is simulated.
        </p>
        <Problem text={autonomy.error} />
        {autonomy.value?.map((v) => (
          <div className="row" key={v.category}>
            <strong>{label(v.category)}</strong>
            <span>{v.streak} / 20</span>
            <Badge>{v.eligible ? "Eligible" : "Human review"}</Badge>
            {v.streak > 0 && (
              <button
                disabled={action.busy}
                onClick={() => {
                  if (
                    confirm(
                      "Reset the approval streak for " +
                        label(v.category) +
                        "?",
                    )
                  )
                    void action.perform(async () => {
                      await api("inbox/autonomy/" + v.category + "/revoke", {});
                      reload();
                    });
                }}
              >
                Reset streak
              </button>
            )}
          </div>
        ))}
      </section>
      <Feedback version={version} refresh={reload} />
    </>
  );
}
function EmailReview({ id, refresh }: { id: string; refresh: () => void }) {
  const item = useLoad<Email>("inbox/emails/" + id),
    a = useAction(),
    [reply, setReply] = useState<string | null>(null);
  if (!item.value)
    return item.error ? <Problem text={item.error} /> : <p>Loading email…</p>;
  const x = item.value,
    text = reply ?? x.draft ?? "";
  async function review(act: string) {
    if (!confirm(actionNames[act] + " in this simulated inbox?")) return;
    await api("inbox/emails/" + id + "/review", {
      action: act,
      ...(["edit", "replace"].includes(act) ? { reply: text } : {}),
    });
    refresh();
  }
  const actions =
    x.status === "review"
      ? ["approve", "edit", "replace", "reject", "escalate"]
      : ["blocked", "escalated"].includes(x.status)
        ? ["replace"]
        : [];
  return (
    <section className="panel">
      <div className="panel-title">
        <h2>{x.subject}</h2>
        <Badge>{label(x.status)}</Badge>
      </div>
      <blockquote>{x.body}</blockquote>
      <p>{x.summary}</p>
      <p>{x.reason}</p>
      {x.evidence?.answer && (
        <details>
          <summary>Knowledge Brain answer</summary>
          <p>{x.evidence.answer}</p>
        </details>
      )}
      <Sources items={x.sources || []} />
      {x.followUp && <p>Follow-up · {x.followUp}</p>}
      {x.status === "blocked" && (
        <button
          disabled={a.busy}
          onClick={() =>
            a.perform(async () => {
              try {
                await api("inbox/emails/" + id + "/retry", {});
              } finally {
                refresh();
              }
            })
          }
        >
          Retry drafting
        </button>
      )}
      {actions.length > 0 && (
        <>
          <label>
            {x.draft ? "Reply" : "Human replacement"}
            <textarea
              rows={6}
              maxLength={12000}
              value={text}
              onChange={(e) => setReply(e.target.value)}
            />
          </label>
          <div className="actions">
            {actions.map((act) => (
              <button
                key={act}
                disabled={
                  a.busy ||
                  (act === "approve" && text !== x.draft) ||
                  (["edit", "replace"].includes(act) &&
                    (!text.trim() || text === x.draft))
                }
                onClick={() => a.perform(() => review(act))}
              >
                {actionNames[act]}
              </button>
            ))}
          </div>
        </>
      )}
      {x.finalReply && (
        <>
          <h3>Final reply</h3>
          <blockquote>{x.finalReply}</blockquote>
        </>
      )}
      {x.draft && (
        <details>
          <summary>Original draft</summary>
          <p>{x.draft}</p>
        </details>
      )}
      <details>
        <summary>Classification and review history</summary>
        <p>
          {x.model} · prompt v{x.promptVersion}
        </p>
        <Fields value={x.classification} />
        <Fields value={x.history} />
      </details>
      <Problem text={a.error} />
    </section>
  );
}
function Feedback({
  version,
  refresh,
}: {
  version: number;
  refresh: () => void;
}) {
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
      !confirm(
        "Switch to prompt v" + v.id + " and reset category approval streaks?",
      )
    )
      return;
    await api(
      "inbox/feedback/" + v.id + "/" + act,
      act === "evaluate" ? { allowPaidCalls: true } : {},
    );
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
                refresh();
              })
            }
          >
            Build candidate from approved edits
          </button>
          {state.versions.map((v) => (
            <details key={v.id}>
              <summary>
                Version {v.id}
                {v.id === state.active ? " · active" : ""}
              </summary>
              <Fields value={v.tips} />
              {v.regression && <Fields value={v.regression} />}
              <div className="actions">
                {v.parent === state.active && (
                  <>
                    <button
                      disabled={a.busy}
                      onClick={() => a.perform(() => command(v, "evaluate"))}
                    >
                      Run live comparison
                    </button>
                    <button
                      disabled={a.busy || !v.regression}
                      onClick={() => a.perform(() => command(v, "activate"))}
                    >
                      Activate tested version
                    </button>
                  </>
                )}
                {v.id === parent && (
                  <button
                    disabled={a.busy}
                    onClick={() => a.perform(() => command(v, "rollback"))}
                  >
                    Restore this version
                  </button>
                )}
              </div>
            </details>
          ))}
          <details>
            <summary>Policy history</summary>
            <Fields value={state.history} />
          </details>
        </>
      )}
      {a.busy && <p role="status">Processing feedback…</p>}
    </section>
  );
}
