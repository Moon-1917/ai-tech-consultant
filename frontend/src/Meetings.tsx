import {
  Check,
  Clock,
  Download,
  FilePlus2,
  History,
  LoaderCircle,
  TriangleAlert,
  Workflow,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  api,
  Badge,
  Fold,
  Loading,
  when,
  FieldEditor,
  Fields,
  label,
  Problem,
  Refresh,
  Sources,
  useAction,
  useLoad,
} from "./common";
import type { Source } from "./common";
type Requirement = { id: string; description: string; acceptance: string };
type ChangeKind = "new" | "modified" | "removed" | "unchanged";
const modeNames = { offline: "Offline demonstration", live: "Live AI provider" };
type Mode = keyof typeof modeNames;
type Artifact = Record<string, unknown> & {
  scope: { requirements: Requirement[] };
  estimate: {
    tasks: {
      id: string;
      description: string;
      low_hours: number;
      high_hours: number;
      approach: string;
      requirements: string[];
    }[];
  };
  changes: Record<ChangeKind, string[]>;
  capabilities: { requirement_id: string; status: string; answer: string; sources: Source[] }[];
  validation: { quote_extra: string[] };
};
type HistoryItem = { revision: number; action: string; at: string; note: string; mode?: Mode | null };
type Meeting = {
  id: string;
  project: string;
  title: string;
  status: string;
  mode?: Mode | null;
  version: number;
  revision: number;
  updated_at: string;
  stage?: string;
  error?: string;
  transcript?: string;
  history?: HistoryItem[];
  document?: Artifact;
  previous_requirements?: Requirement[];
};
const sectionTitles: Record<string, string> = {
  scope: "Scope of work",
  capabilities: "Product evidence",
  estimate: "Developer estimate",
  changes: "Scope changes",
  validation: "Scope review",
  proposal: "Client proposal",
};

function Changes({ doc, previous }: { doc: Artifact; previous: Requirement[] }) {
  const ids: ChangeKind[] = ["new", "modified", "removed", "unchanged"];
  return (
    <>
      {ids.map((kind) => (
        <div key={kind}>
          <strong>
            {label(kind)} ({doc.changes[kind].length})
          </strong>
          <ul>
            {doc.changes[kind].map((id) => {
              const before = previous.find((r) => r.id === id),
                after = doc.scope.requirements.find((r) => r.id === id);
              return (
                <li key={id}>
                  <b>{id}</b> · {after?.description || before?.description || id}
                  {kind === "modified" && before && after && (
                    <div>
                      <small>Previously</small>
                      <div>
                        {before.description} · {before.acceptance}
                      </div>
                      <small>Revised acceptance</small>
                      <div>{after.acceptance}</div>
                    </div>
                  )}
                  {doc.validation.quote_extra.includes(id) && <Badge>Requires separate quotation</Badge>}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </>
  );
}

function Snapshot({ base, revision }: { base: string; revision: number }) {
  const { value, error } = useLoad<Artifact>(base + "/history/" + revision);
  return (
    <>
      <Problem text={error} />
      {value ? <Fields value={value} /> : !error && <p>Loading revision…</p>}
    </>
  );
}

const stages = [
  [
    "Reading transcript",
    "Extract stated facts and unanswered questions from the original conversation.",
  ],
  ["Reconciling scope", "Compare requirements and acceptance criteria with earlier versions."],
  [
    "Checking product documentation",
    "Ask Knowledge Brain which requirements existing settings can satisfy.",
  ],
  [
    "Estimating effort",
    "Plan work in dependency order and validate the low and high developer-hour estimates.",
  ],
  ["Validating changes", "Check contradictions, missing information and items to quote separately."],
  ["Drafting proposal", "Prepare a proposal for review. A human must approve it before export."],
];
function Timeline({ status, stage, complete }: { status: string; stage?: string; complete: boolean }) {
  const [focus, set] = useState<number | null>(null);
  const index = stages.findIndex((s) => s[0] === stage);
  const interrupted = ["blocked", "failed"].includes(status);
  const selected = focus ?? (index >= 0 ? index : complete ? 5 : 0);
  return (
    <div className="timeline">
      <h3>
        <Workflow size={17} />
        Processing stages
      </h3>
      <div className="stages">
        {stages.map(([name], i) => {
          const state =
            complete || index > i
              ? "Completed"
              : index === i
                ? label(status)
                : interrupted && index < 0
                  ? "Unknown"
                  : "Pending";
          return (
            <button
              key={name}
              className={"stage " + state}
              aria-pressed={selected === i}
              onClick={() => set(i)}
            >
              <span>
                {state === "Completed" ? (
                  <Check />
                ) : state === "Processing" ? (
                  <LoaderCircle className="spin" />
                ) : ["Failed", "Blocked"].includes(state) ? (
                  <TriangleAlert />
                ) : (
                  i + 1
                )}
              </span>
              <b>{name}</b>
              <small>{state}</small>
            </button>
          );
        })}
      </div>
      <div className="stage-detail">{stages[selected][1]}</div>
      {interrupted && index < 0 && (
        <p className="note">The previous attempt was {status}. Its last stage was not recorded.</p>
      )}
    </div>
  );
}
type Tasks = Artifact["estimate"]["tasks"];

function hourRange(tasks: Tasks) {
  const total = (field: "low_hours" | "high_hours") =>
    tasks.reduce((sum, t) => sum + t[field], 0).toLocaleString(undefined, { maximumFractionDigits: 2 });
  return total("low_hours") + "–" + total("high_hours");
}

function SeparateQuote({ doc, approved }: { doc: Artifact; approved: boolean }) {
  const extra = new Set(doc.validation.quote_extra);
  if (!extra.size) return null;
  const quoted = doc.estimate.tasks.filter((task) => task.requirements.some((id) => extra.has(id)));
  // A task may also cover earlier work. Its hours cannot be assigned entirely to the change.
  const standalone = quoted.filter((task) => task.requirements.every((id) => extra.has(id)));
  return (
    <p className="note">
      <strong>Separate quote · {[...extra].join(", ")}</strong>
      {standalone.length > 0 && (
        <> · {hourRange(standalone)} developer hours for separate tasks, included in the total.</>
      )}
      {standalone.length < quoted.length && " A reviewer must allocate the hours for shared tasks."}
      {!approved && " Human approval is required before proposal export."}
    </p>
  );
}

function EstimateSummary({ doc }: { doc: Artifact }) {
  const tasks = doc.estimate.tasks;
  return (
    <>
      <div className="summary-line">
        <Clock size={16} />
        {hourRange(tasks)} developer hours · {tasks.length} {tasks.length === 1 ? "task" : "tasks"}
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Task</th>
              <th>Approach</th>
              <th>Hours</th>
            </tr>
          </thead>
          <tbody>
            {tasks.map((t) => (
              <tr key={t.id}>
                <td>
                  {t.id} · {t.description}
                  <small>{t.requirements.join(", ")}</small>
                </td>
                <td>{label(t.approach)}</td>
                <td>
                  {t.low_hours}–{t.high_hours}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Fold title="Dependencies, assumptions and task details">
        <Fields value={tasks} />
      </Fold>
    </>
  );
}
export default function Meetings() {
  const [n, update] = useState(0),
    [id, select] = useState(""),
    [project, p] = useState(""),
    [title, t] = useState(""),
    [transcript, write] = useState(""),
    [adding, toggle] = useState(false);
  const list = useLoad<Meeting[]>("meetings/meetings", n),
    a = useAction();
  const refresh = () => update((k) => k + 1);
  const show = adding || list.value?.length === 0;
  const selected = id || list.value?.[0]?.id;
  return (
    <>
      <section className="panel composer">
        <div className="panel-title">
          <h2>
            <FilePlus2 />
            Import a meeting
          </h2>
          {!!list.value?.length && (
            <button className={show ? "" : "primary"} aria-expanded={show} onClick={() => toggle(!show)}>
              {show ? "Close form" : "New meeting"}
            </button>
          )}
        </div>
        {show && (
          <>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                a.perform(async () => {
                  const v = await api<Meeting>("meetings/meetings", { project, title, transcript });
                  refresh();
                  select(v.id);
                  toggle(false);
                  a.notify("Transcript saved.");
                  t("");
                  write("");
                });
              }}
            >
              <fieldset disabled={a.busy}>
                <div className="pair">
                  <label>
                    Project
                    <input
                      required
                      maxLength={100}
                      value={project}
                      onChange={(e) => p(e.target.value)}
                      placeholder="Reuse this name for follow-ups"
                    />
                  </label>
                  <label>
                    Meeting title
                    <input
                      required
                      maxLength={160}
                      value={title}
                      onChange={(e) => t(e.target.value)}
                      placeholder="Discovery meeting"
                    />
                  </label>
                </div>
                <label>
                  Transcript
                  <textarea
                    required
                    maxLength={240000}
                    rows={5}
                    value={transcript}
                    onChange={(e) => write(e.target.value)}
                    placeholder="Paste the conversation or choose a text file"
                  />
                </label>
                <div className="actions">
                  <label className="file">
                    Choose .txt file
                    <input
                      type="file"
                      accept=".txt,text/plain"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f)
                          a.perform(async () => {
                            if (f.size > 960000)
                              throw new Error("Choose a transcript of up to 240,000 characters.");
                            const content = await f.text();
                            if (content.length > 240000)
                              throw new Error("Choose a transcript of up to 240,000 characters.");
                            write(content);
                            if (!title) t(f.name.replace(/\.txt$/i, "").slice(0, 160));
                          });
                      }}
                    />
                  </label>
                  <button
                    className="primary"
                    disabled={a.busy || !project.trim() || !title.trim() || !transcript.trim()}
                  >
                    Save transcript
                  </button>
                </div>
              </fieldset>
            </form>
            <Problem text={a.error} />
          </>
        )}
      </section>
      <section className="panel records">
        <div className="panel-title">
          <h2>
            <History />
            Meeting history
          </h2>
          <Refresh busy={list.loading} onClick={refresh} />
        </div>
        <Problem text={list.error} />
        {list.loading && !list.value && <Loading />}
        {list.value?.length === 0 && <p className="empty">Saved meetings will appear here.</p>}
        <div className="meeting-list">
          {list.value?.map((x) => (
            <button
              className="record"
              aria-pressed={selected === x.id}
              key={x.id}
              onClick={() => select(x.id)}
            >
              <b>{x.title}</b>
              <small>
                {x.project} · v{x.version}
              </small>
              <Badge>{label(x.status)}</Badge>
            </button>
          ))}
        </div>
      </section>
      {selected && <MeetingReview key={selected} id={selected} refresh={refresh} version={n} />}
    </>
  );
}
function MeetingReview({ id, refresh, version }: { id: string; refresh: () => void; version: number }) {
  const base = "meetings/meetings/" + id;
  const item = useLoad<Meeting>(base, version),
    a = useAction();
  const [edit, setEdit] = useState<Record<string, unknown> | null>(null),
    [editRevision, setEditRevision] = useState(0),
    [note, setNote] = useState("");
  const [observed, observe] = useState<Meeting>(),
    [request, starting] = useState(false);
  const [revision, showRevision] = useState<number | null>(null);
  const [mode, setMode] = useState<Mode>("offline");
  const running = item.value?.status === "processing" || request;
  useEffect(() => {
    if (!running) return;
    let active = true,
      timer: number;
    const poll = async () => {
      try {
        const row = await api<Meeting>(base);
        if (!active) return;
        if (row.status === "processing") observe(row);
        else if (!request) {
          refresh();
          return;
        }
      } catch {
        if (active) observe(undefined);
      }
      if (active) timer = window.setTimeout(poll, 2000);
    };
    timer = window.setTimeout(poll, 800);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [running, request, base]);
  const x = item.value;
  if (!x) return item.error ? <Problem text={item.error} /> : <Loading>Opening meeting…</Loading>;
  const doc = x.document;
  const recordedMode = request ? mode : running && observed ? observed.mode : x.mode;
  const stale =
    running && !request && Date.now() - Date.parse(observed?.updated_at ?? x.updated_at) > 1800000;
  const retryable = ["received", "blocked", "failed"].includes(x.status) || stale;
  function processMeeting() {
    if (
      mode === "live" &&
      !confirm(
        "Send the transcript and project context to the configured AI provider? This can incur charges.",
      )
    )
      return;
    a.perform(async () => {
      // A legacy server ignores the request body and always calls the provider.
      const modes = await api<{ processing_modes?: Mode[] }>("meetings/processing-modes").catch(
        () => null,
      );
      if (!Array.isArray(modes?.processing_modes) || !modes.processing_modes.includes(mode))
        throw new Error(
          "Cannot verify this processing mode. Restart the updated meeting service and retry.",
        );
      starting(true);
      observe(undefined);
      try {
        await api(base + "/process", { mode });
        a.notify("Scope and estimate ready for review.");
      } finally {
        starting(false);
        refresh();
        observe(undefined);
      }
    });
  }
  function review(action: string) {
    a.perform(async () => {
      if (action === "approve" && !confirm("Approve this proposal for client export?")) return;
      await api(base + "/review", {
        action,
        note,
        revision: action === "edit" ? editRevision : x!.revision,
        ...(action === "edit" ? { document: edit } : {}),
      });
      refresh();
      setEdit(null);
      setNote("");
      a.notify("Meeting review saved.");
    });
  }
  return (
    <section className="panel review">
      <div className="panel-title">
        <div>
          <small>
            {x.project} · Version {x.version} · Revision {x.revision}
          </small>
          <h2>{x.title}</h2>
        </div>
        <div className="tags">
          {recordedMode && (
            <Badge tone="info">
              {retryable && !request ? "Last attempt · " : ""}
              {modeNames[recordedMode]}
            </Badge>
          )}
          <Badge>{request ? "Processing" : stale ? "Retry available" : label(x.status)}</Badge>
        </div>
      </div>
      <Fold title="Original transcript">
        <blockquote>{x.transcript}</blockquote>
      </Fold>
      <Timeline
        complete={!!doc}
        status={stale ? "blocked" : request ? "processing" : x.status}
        stage={running ? (observed?.stage ?? (request ? undefined : x.stage)) : x.stage}
      />
      {running && !stale && <Loading>{observed?.stage || "Processing meeting…"}</Loading>}
      {stale && <p className="note">No update for 30 minutes. A retry can replace this attempt.</p>}
      {!request && <Problem text={a.error || x.error} />}
      {retryable && !request && (
        <>
          <label>
            <span id="processing-mode-label">Processing mode</span>
            <select
              value={mode}
              disabled={a.busy}
              aria-labelledby="processing-mode-label"
              aria-describedby="processing-mode-help"
              onChange={(e) => setMode(e.target.value as Mode)}
            >
              <option value="offline">{modeNames.offline}</option>
              <option value="live">{modeNames.live}</option>
            </select>
          </label>
          <div className="actions">
            <button className="primary" disabled={a.busy || item.loading} onClick={processMeeting}>
              Generate scope and estimate
            </button>
            <small id="processing-mode-help" aria-live="polite">
              {mode === "offline"
                ? "Uses local rules and indexed documentation. No paid API calls."
                : "Sends meeting content to the configured AI provider. Charges may apply."}
            </small>
          </div>
        </>
      )}
      {doc && (
        <>
          <div className="section-heading">
            <h2>Project documents</h2>
            <div className="tags">
              <Badge>{hourRange(doc.estimate.tasks)} developer hours</Badge>
              {!!doc.validation.quote_extra.length && (
                <Badge tone="warn">{doc.validation.quote_extra.length} to quote separately</Badge>
              )}
            </div>
          </div>
          {x.mode === "offline" && (
            <small>Offline-generated · Estimates use local rules and are subject to human review.</small>
          )}
          <SeparateQuote doc={doc} approved={x.status === "approved"} />
          {Object.entries(edit || doc).map(([k, v]) => (
            <Fold key={k} initial={k === "scope"} title={sectionTitles[k] || label(k)}>
              {k === "capabilities" ? (
                doc.capabilities.map((c) => (
                  <div key={c.requirement_id}>
                    <b>{c.requirement_id}</b> <Badge>{label(c.status)}</Badge>
                    <p>{c.answer}</p>
                    <Sources items={c.sources} />
                  </div>
                ))
              ) : k === "changes" ? (
                <Changes doc={doc} previous={x.previous_requirements || []} />
              ) : edit ? (
                <FieldEditor
                  name={sectionTitles[k]}
                  value={v}
                  change={(w) => setEdit({ ...edit, [k]: w })}
                />
              ) : k === "estimate" ? (
                <EstimateSummary doc={doc} />
              ) : (
                <Fields value={v} />
              )}
            </Fold>
          ))}
          <h3>Human review</h3>
          <label>
            Review note
            <textarea maxLength={3000} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <div className="actions">
            {edit ? (
              <>
                <button className="primary" disabled={a.busy} onClick={() => review("edit")}>
                  Save edits
                </button>
                <button disabled={a.busy} onClick={() => setEdit(null)}>
                  Cancel
                </button>
              </>
            ) : (
              <button
                disabled={a.busy}
                onClick={() => {
                  setEditRevision(x.revision);
                  setEdit(structuredClone(doc));
                }}
              >
                Edit document
              </button>
            )}
            {x.status === "draft" && (
              <button className="primary" disabled={a.busy || !!edit} onClick={() => review("submit")}>
                Send for review
              </button>
            )}
            {x.status === "review" &&
              ["approve", "reject"].map((act) => (
                <button
                  className={act === "approve" ? "primary" : ""}
                  disabled={a.busy || !!edit}
                  key={act}
                  onClick={() => review(act)}
                >
                  {label(act)}
                </button>
              ))}
          </div>
          {!edit && (
            <div className="actions">
              {["scope", "estimate", ...(x.status === "approved" ? ["proposal"] : [])].map((k) => (
                <a
                  className="download"
                  href={"/api/" + base + "/export/" + k}
                  download={k + "-v" + x.version + ".md"}
                  key={k}
                >
                  <Download size={14} />
                  Download {k}
                </a>
              ))}
            </div>
          )}
        </>
      )}
      <Fold title="Version history">
        <ol className="versions">
          {x.history?.map((h) => (
            <li key={h.revision}>
              <strong>
                Revision {h.revision} · {label(h.action)}
              </strong>{" "}
              {h.mode && <Badge tone="info">{modeNames[h.mode]}</Badge>}
              <time dateTime={h.at}>{when(h.at)}</time>
              {h.note && <p>{h.note}</p>}
              {["draft", "submit", "approve", "reject", "edit"].includes(h.action) && (
                <button
                  type="button"
                  onClick={() => showRevision(revision === h.revision ? null : h.revision)}
                >
                  {revision === h.revision ? "Close revision" : "View revision " + h.revision}
                </button>
              )}
              {revision === h.revision && <Snapshot base={base} revision={h.revision} />}
            </li>
          ))}
        </ol>
      </Fold>
    </section>
  );
}
