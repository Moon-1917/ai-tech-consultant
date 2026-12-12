import { useEffect, useState } from "react";
import {
  ArrowUpRight,
  BookOpen,
  CheckCircle,
  MessageSquare,
  Search,
  Users,
  History,
} from "lucide-react";
import {
  api,
  Badge,
  Counter,
  Fields,
  Fold,
  label,
  Loading,
  Problem,
  Refresh,
  Sources,
  Source,
  Settings,
  Sync,
  useAction,
  useLoad,
  when,
} from "./common";

type Case = {
  id: number;
  question: string;
  status: string;
  reason: string;
  answer: string | null;
  version: number;
  evidence: unknown[];
};
function Experts({ version }: { version: number }) {
  const [n, update] = useState(0),
    { value, error, loading } = useLoad<Case[]>("knowledge/escalations", n + version);
  return (
    <section className="panel">
      <div className="panel-title">
        <h2>
          <Users />
          Expert questions
        </h2>
        <Refresh busy={loading} onClick={() => update(n + 1)} />
      </div>
      <Problem text={error} />
      {loading && !value && <Loading />}
      {value?.length === 0 && <p className="empty">Questions that need an expert will appear here.</p>}
      {value?.map((c) => (
        <Expert
          key={c.id + "-" + c.version + "-" + c.status}
          item={c}
          refresh={() => update((v) => v + 1)}
        />
      ))}
    </section>
  );
}
function Expert({ item, refresh }: { item: Case; refresh: () => void }) {
  const [answer, setAnswer] = useState(item.answer || ""),
    action = useAction();
  return (
    <Fold
      title={
        <>
          <small>#{item.id}</small>
          {item.question}
          <Badge>{label(item.status)}</Badge>
        </>
      }
    >
      <p>{item.reason}</p>
      <Fold title={"Retrieved evidence (" + item.evidence.length + ")"}>
        <Fields value={item.evidence} />
      </Fold>
      <label>
        Expert answer
        <textarea
          maxLength={16000}
          value={answer}
          disabled={action.busy}
          rows={4}
          onChange={(e) => setAnswer(e.target.value)}
        />
      </label>
      <div className="actions">
        {[false, true].map((approved) => (
          <button
            key={String(approved)}
            className={approved ? "primary" : ""}
            disabled={action.busy || !answer.trim()}
            onClick={() =>
              action.perform(async () => {
                if (approved && !confirm("Publish this answer to the shared knowledge base?")) return;
                await api("knowledge/escalations/" + item.id + "/resolve", { answer, approved });
                refresh();
                action.notify(approved ? "Expert answer published." : "Expert draft saved.");
              })
            }
          >
            {approved ? (
              <>
                <CheckCircle size={16} />
                Approve and publish
              </>
            ) : (
              "Save draft"
            )}
          </button>
        ))}
      </div>
      <Problem text={action.error} />
    </Fold>
  );
}
function Inventory({ settings }: { settings?: Settings }) {
  const [limit, setLimit] = useState("10"),
    [n, update] = useState(0);
  const sync = useLoad<Sync>("knowledge/ingestion/status", n),
    crawl = useAction(),
    data = sync.value;
  useEffect(() => {
    if (!data?.running) return;
    const timer = setTimeout(() => update((k) => k + 1), 4000);
    return () => clearTimeout(timer);
  }, [data]);
  if (!data)
    return sync.error ? <Problem text={sync.error} /> : <Loading>Checking source inventory…</Loading>;
  const last = data.recent_runs[0];
  return (
    <>
      <div className="metrics">
        {(
          [
            ["Indexed articles", data.articles],
            ["Text chunks", data.chunks],
            ["Pending images", data.pending_images],
            ["Failed articles", data.failed],
          ] as const
        ).map(([name, v]) => (
          <div key={name}>
            <small>{name}</small>
            <Counter value={v} />
          </div>
        ))}
      </div>
      <section className="panel">
        <div className="panel-title">
          <h2>
            <BookOpen />
            Help center sync{" "}
            <Badge>{data.running ? "Running" : last ? label(last.state) : "No runs"}</Badge>
          </h2>
          <Refresh busy={sync.loading} onClick={() => update(n + 1)} />
        </div>
        <p>
          {last ? "Last started " + when(last.started) + ". " : ""}A full sitemap sync can take several
          hours.
        </p>
        <div className="actions">
          <label className="inline">
            Batch size
            <select disabled={data.running} value={limit} onChange={(e) => setLimit(e.target.value)}>
              <option value="10">10 articles</option>
              <option value="50">50 articles</option>
              <option value="">Full sitemap</option>
            </select>
          </label>
          <button
            className="primary"
            disabled={crawl.busy || data.running}
            onClick={() =>
              crawl.perform(async () => {
                if (
                  settings?.vision &&
                  !confirm(
                    "Image analysis is enabled. Starting a sync can incur model charges. Continue?",
                  )
                )
                  return;
                await api("knowledge/ingestion/run", { limit: limit ? Number(limit) : null });
                update(n + 1);
                crawl.notify("Help center sync started.");
              })
            }
          >
            {data.running ? "Sync running" : "Start sync"}
          </button>
        </div>
        <p className="note">
          {settings?.vision
            ? "Image analysis is enabled for eligible screenshots. Model charges may apply."
            : settings
              ? "Image analysis is disabled. Pending screenshots have no model descriptions."
              : "Image analysis setting unavailable."}
        </p>
        {data.failures?.map((f) => (
          <div className="problem" key={f.url}>
            <span>
              {f.error} · {f.url}
            </span>
          </div>
        ))}
        <Problem text={crawl.error || sync.error} />
      </section>
      <section className="panel">
        <h2>
          <History />
          Recent sync history
        </h2>
        {!last ? (
          <p className="empty">No sync runs recorded.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  {["Started", "Status", "Total", "Processed", "Removed", "Failed"].map((k) => (
                    <th key={k}>{k}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.recent_runs.map((r) => (
                  <tr key={r.id}>
                    <td>
                      {when(r.started)}
                      <small>{r.finished ? "Finished " + when(r.finished) : ""}</small>
                    </td>
                    <td>
                      <Badge>{label(r.state)}</Badge>
                      {r.error && <small>{r.error}</small>}
                    </td>
                    <td>{r.total}</td>
                    <td>{r.processed}</td>
                    <td>{r.removed}</td>
                    <td>{r.failed}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
export default function Knowledge({ settings }: { settings?: Settings }) {
  const [q, setQ] = useState(""),
    [n, update] = useState(0);
  const [result, setResult] = useState<{
      answer: string;
      status: string;
      sources: Source[];
      escalation_id?: number;
    }>(),
    [tab, setTab] = useState("Ask");
  const action = useAction();
  return (
    <>
      <div className="tabs">
        {["Ask", "Sources", "Expert review"].map((t) => (
          <button aria-pressed={t === tab} onClick={() => setTab(t)} key={t}>
            {t}
          </button>
        ))}
      </div>
      {tab === "Ask" && (
        <section className="panel ask">
          <h2>
            <MessageSquare />
            Ask a product question
          </h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              action.perform(async () => {
                setResult(undefined);
                const response = await api<NonNullable<typeof result>>("knowledge/query", {
                  question: q,
                });
                setResult(response);
                update(n + 1);
                if (response.escalation_id)
                  action.notify("Expert review needed · Case #" + response.escalation_id, "warn");
              });
            }}
          >
            <label>
              Question
              <textarea
                required
                maxLength={5000}
                rows={4}
                disabled={action.busy}
                value={q}
                onChange={(e) => {
                  setQ(e.target.value);
                  setResult(undefined);
                }}
                placeholder="How do I change a membership plan?"
              />
            </label>
            <div className="actions">
              <button className="primary" disabled={action.busy || !q.trim()}>
                <Search size={16} />
                {action.busy ? "Searching…" : "Ask Knowledge Brain"}
              </button>
              <small>AI answers may incur model charges.</small>
            </div>
          </form>
          <Problem text={action.error} />
          {action.busy && <Loading>Checking indexed sources and expert answers…</Loading>}
          {result && (
            <div className="answer" aria-live="polite">
              <Badge>{label(result.status)}</Badge>
              <p>{result.answer}</p>
              {!!result.sources.length && (
                <>
                  <h3>Supporting sources</h3>
                  <Sources items={result.sources} />
                </>
              )}
              {result.escalation_id && (
                <button onClick={() => setTab("Expert review")}>
                  View expert queue · #{result.escalation_id}
                  <ArrowUpRight size={16} />
                </button>
              )}
            </div>
          )}
        </section>
      )}
      {tab === "Sources" && <Inventory settings={settings} />}
      {tab === "Expert review" && <Experts version={n} />}
    </>
  );
}
