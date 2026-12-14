import { useEffect, useRef, useState } from "react";
import {
  Activity, ArrowUpRight, BookOpen, Bot, Database, FileText, MessageSquare,
  Plus, RefreshCw, Send, Trash2,
} from "lucide-react";
import {
  api, Badge, label, Loading, Problem, Settings, Source, Sync, useAction, useLoad, when,
} from "./common";
import "./knowledge-chat.css";

type Stats = {
  articles: number;
  chunks: number;
  words: number;
  categories: Record<string, number>;
  last_success: string | null;
};
type Citation = Source & { reference?: string; excerpt?: string };
type Reply = {
  answer: string;
  answer_type: string;
  outcome: "ANSWERED" | "CLARIFICATION_REQUIRED" | "EXPERT_REVIEW";
  conversation_id: string;
  processing_mode: string;
  escalation_id?: number;
  sources: Citation[];
};
type Turn = { question: string; sourcesOnly: boolean; reply: Reply };
const historyKey = "businesslabs.knowledge.chat.v1";
const maxTurns = 8;
const suggestions = [
  "How do I create membership plans?",
  "How do I customize business listings?",
  "How can I manage subscriptions?",
  "How do I configure payments?",
];
const planChoices = [
  "As an administrator, how do I edit a membership plan?",
  "How do I change a member's assigned plan?",
  "As a member, how do I upgrade my membership plan?",
];

function loadTurns(): Turn[] {
  try {
    const data = JSON.parse(sessionStorage.getItem(historyKey) || "[]");
    if (Array.isArray(data) && data.every(t =>
      typeof t?.question === "string" && typeof t.reply?.conversation_id === "string" &&
      typeof t.reply?.answer === "string" && Array.isArray(t.reply.sources)
    )) return data.slice(-maxTurns);
  } catch { /* Session storage is optional on restricted browsers. */ }
  return [];
}

function Library({ settings, showSources }: { settings?: Settings; showSources: () => void }) {
  const [revision, update] = useState(0);
  const refresh = () => update(n => n + 1);
  const stats = useLoad<Stats>("knowledge/stats", revision);
  const sync = useLoad<Sync>("knowledge/ingestion/status", revision);
  const health = useLoad<{ status: string }>("knowledge/health", revision);
  const action = useAction();
  const current = sync.value?.recent_runs[0];
  const running = sync.value?.running;
  useEffect(() => {
    if (!running) return;
    const id = setTimeout(() => update(n => n + 1), 4000);
    return () => clearTimeout(id);
  }, [running, revision]);
  const data = stats.value;
  const categories = Object.entries(data?.categories ?? {}).sort((a, b) => b[1] - a[1]);
  const busy = stats.loading || health.loading || sync.loading;
  const online = health.value?.status === "ok";
  return (
    <section className="panel kb-library" aria-label="Knowledge base statistics">
      <div className="panel-title">
        <h2><Database />Knowledge Base</h2>
        <button className="icon" disabled={busy} aria-label="Refresh statistics" title="Refresh statistics" onClick={refresh}>
          <RefreshCw className={busy ? "spin" : ""} />
        </button>
      </div>
      <Badge tone={online ? "good" : health.loading ? "neutral" : "bad"}>
        <span className="dot" />{online ? "Online" : health.loading ? "Checking service" : "Unavailable"}
      </Badge>
      <Problem text={stats.error || health.error || sync.error || action.error} />
      {!data && stats.loading && <Loading>Loading statistics…</Loading>}
      {data && (
        <>
          <dl className="kb-counts">
            <div><dt>Articles</dt><dd>{data.articles.toLocaleString()}</dd></div>
            <div><dt>Text chunks</dt><dd>{data.chunks.toLocaleString()}</dd></div>
            {typeof data.words === "number" && <div><dt>Indexed words</dt><dd>{data.words.toLocaleString()}</dd></div>}
          </dl>
          {categories.length > 0 && (
            <details className="kb-categories">
              <summary>Content categories ({categories.length})</summary>
              <dl>{categories.map(([name, count]) => (
                <div key={name}><dt>{name}</dt><dd>{count.toLocaleString()}</dd></div>
              ))}</dl>
            </details>
          )}
          <small>Last successful sync</small>
          <b>{data.last_success ? when(data.last_success) : "No completed sync recorded"}</b>
        </>
      )}
      {running && (
        <div role="status" className="kb-progress">
          <Loading>Sync in progress</Loading>
          {!!current?.total && (
            <>
              <progress max={current.total} value={current.processed} aria-label="Articles processed" />
              <small>{current.processed} of {current.total} processed</small>
            </>
          )}
        </div>
      )}
      <div className="kb-controls">
        <button onClick={() => action.perform(async () => {
          const result = await api<{status: string}>("knowledge/health");
          refresh();
          if (result.status !== "ok") throw new Error("The service needs attention.");
          action.notify("Knowledge Brain is online.");
        })} disabled={action.busy}><Activity size={15} />Check health</button>
        <button onClick={showSources}><RefreshCw size={15} />{running ? "View progress" : "Recrawl options"}</button>
      </div>
      {settings?.vision && <small>Cloud vision is enabled. Sync may incur charges.</small>}
    </section>
  );
}

// Only render a small Markdown subset using React text nodes. All links are
// separate, validated citations. Untrusted HTML and inline URLs remain text.
function inline(text: string) {
  return text.split(/(\*\*[^*\n]+\*\*|\x60[^\x60\n]+\x60)/).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong>
      : part.length > 2 && part.startsWith("\x60") && part.endsWith("\x60") ? <code key={i}>{part.slice(1, -1)}</code>
      : part,
  );
}

function Answer({ text }: { text: string }) {
  return text.split(/\r?\n/).map((line, i) => {
    const m = /^\s*(\d+[.)]|[-*])\s+(.+)/.exec(line);
    if (m) return <div className="kb-step" key={i}><b>{m[1] === "*" ? "•" : m[1]}</b><span>{inline(m[2])}</span></div>;
    if (/^#{1,6} /.test(line)) return <strong key={i}>{inline(line.replace(/^#+ /, ""))}</strong>;
    return line.trim() ? <p key={i}>{inline(line)}</p> : null;
  });
}

function safeUrl(url: string) {
  try {
    const link = new URL(url);
    return (link.protocol === "https:" || link.protocol === "http:") && !link.username && !link.password;
  } catch { return false; }
}

function Citations({ sources, excerpts }: { sources: Citation[]; excerpts: boolean }) {
  const usable = sources.filter(s => safeUrl(s.url));
  if (!usable.length) return null;
  return (
    <div className="kb-citations">
      <b>Sources</b>
      {usable.map((s, i) => (
        <div key={i}>
          <a href={s.url} target="_blank" rel="noopener noreferrer"><FileText size={15} />
            <span>{s.title} <ArrowUpRight size={14} /></span>
          </a>
          {s.reference && <small>{s.reference}</small>}
          {excerpts && s.excerpt && <p>{s.excerpt}</p>}
          {s.evidence_type === "image" && <small>Screenshot evidence · {s.model}</small>}
          {s.images?.filter(safeUrl).map((url, j) => (
            <a key={url} href={url} target="_blank" rel="noopener noreferrer">Screenshot {j + 1} <ArrowUpRight size={13} /></a>
          ))}
        </div>
      ))}
    </div>
  );
}

function ResponseBubble({ turn, select, showExperts }: {
  turn: Turn; select: (value: string) => void; showExperts: () => void;
}) {
  const { reply, sourcesOnly } = turn;
  const clarify = reply.outcome === "CLARIFICATION_REQUIRED";
  const review = reply.outcome === "EXPERT_REVIEW";
  const approved = reply.answer_type === "APPROVED_EXPERT_ANSWER";
  return (
    <div className="kb-response">
      <span className="kb-emblem" aria-hidden="true"><Bot size={18} /></span>
      <div className="kb-bubble">
        <div className="tags">
          <Badge tone={review ? "warn" : clarify ? "info" : "good"}>
            {clarify ? "Clarification needed" : review ? "Expert review requested" :
              sourcesOnly ? "Sources only" : approved ? "Approved expert guidance" : "Answered"}
          </Badge>
          <small>{reply.processing_mode === "external_llm" ? "External LLM" : label(reply.processing_mode.toLowerCase())}</small>
        </div>
        {(!sourcesOnly || clarify || !reply.sources.length) && <Answer text={reply.answer} />}
        {clarify && reply.answer.includes("assigning a different plan") && (
          <div className="kb-options">{planChoices.map(choice => (
            <button key={choice} onClick={() => select(choice)}>{choice}</button>
          ))}</div>
        )}
        <Citations sources={reply.sources} excerpts={sourcesOnly} />
        {reply.escalation_id && (
          <button onClick={showExperts}>View expert queue · #{reply.escalation_id}<ArrowUpRight size={15} /></button>
        )}
      </div>
    </div>
  );
}

function Pending({ sourcesOnly }: { sourcesOnly: boolean }) {
  const [preparing, setPreparing] = useState(false);
  useEffect(() => {
    if (sourcesOnly) return;
    const id = setTimeout(() => setPreparing(true), 1200);
    return () => clearTimeout(id);
  }, [sourcesOnly]);
  return <Loading>{preparing ? "Preparing answer…" : "Searching documentation…"}</Loading>;
}

export default function KnowledgeChat({ settings, showSources, showExperts }: {
  settings?: Settings; showSources: () => void; showExperts: () => void;
}) {
  const [turns, setTurns] = useState(loadTurns);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const [sourcesOnly, setSourcesOnly] = useState(false);
  const [model, setModel] = useState(false);
  const [expired, setExpired] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const feed = useRef<HTMLDivElement>(null);
  const active = useRef<AbortController | null>(null);
  const busy = !!pending;
  const live = !!settings?.configured && model && !sourcesOnly;
  useEffect(() => () => active.current?.abort(), []);
  useEffect(() => {
    if (feed.current) feed.current.scrollTop = feed.current.scrollHeight;
  }, [turns, pending, error]);
  function save(next: Turn[]) {
    setTurns(next);
    try {
      if (next.length) sessionStorage.setItem(historyKey, JSON.stringify(next));
      else sessionStorage.removeItem(historyKey);
    } catch { /* Keep the active chat in memory when storage is unavailable. */ }
  }
  function select(question: string) {
    if (active.current) return;
    setInput(question);
    inputRef.current?.focus();
  }
  function reset() {
    save([]);
    setExpired(false);
    select("");
    setError("");
    setModel(false);
    setSourcesOnly(false);
  }
  async function send() {
    const question = input.trim();
    if (!question || active.current) return;
    if (live && !confirm("Send this question to the configured provider? Charges may apply.")) return;
    const controller = new AbortController();
    active.current = controller;
    setPending(question);
    setInput("");
    setError("");
    try {
      const reply = await api<Reply>("knowledge/chat", {
        question, conversation_id: turns.at(-1)?.reply.conversation_id,
        mode: live ? "provider" : "offline", sources_only: sourcesOnly,
      }, controller.signal);
      if (!controller.signal.aborted) {
        const changed = turns.length > 0 && turns.at(-1)?.reply.conversation_id !== reply.conversation_id;
        setExpired(changed);
        save([...(changed ? [] : turns), { question, sourcesOnly, reply }].slice(-maxTurns));
      }
    } catch (err) {
      if (controller.signal.aborted) return;
      setInput(question);
      setError((err instanceof Error ? err.message : "The request failed.") +
        " Retry or start a new chat if the previous context expired.");
    } finally {
      active.current = null;
      if (!controller.signal.aborted) {
        setPending("");
        requestAnimationFrame(() => inputRef.current?.focus({ preventScroll: true }));
      }
    }
  }
  return (
    <div className="kb-layout">
      <Library settings={settings} showSources={showSources} />
      <section className="panel kb-chat" aria-label="Knowledge Brain Assistant">
        <div className="kb-top">
          <div>
            <h2>Knowledge Brain Assistant</h2>
            <small>Ask questions about Brilliant Directories documentation.</small>
          </div>
          <div className="kb-tools">
            <div role="group" aria-label="Result format">
              <button aria-pressed={!sourcesOnly} disabled={busy} onClick={() => setSourcesOnly(false)}>
                <MessageSquare size={15} /> Chat
              </button>
              <button aria-pressed={sourcesOnly} disabled={busy} onClick={() => setSourcesOnly(true)}>
                <FileText size={15} /> Sources Only
              </button>
            </div>
            <button disabled={busy} onClick={reset}><Plus size={16} /> New Chat</button>
            <button className="icon" disabled={busy || !turns.length} aria-label="Clear conversation" title="Clear conversation"
              onClick={() => { if (confirm("Clear this chat from the current tab? Expert records stay available.")) reset(); }}>
              <Trash2 />
            </button>
          </div>
        </div>
        <div ref={feed} className="kb-feed" role="log" aria-label="Conversation" tabIndex={0} aria-live="polite">
          {!turns.length && !busy && (
            <div className="kb-welcome">
              <span className="kb-emblem"><BookOpen size={24} /></span>
              <h3>Ask Knowledge Brain anything about Brilliant Directories.</h3>
              <div className="kb-options">{suggestions.map(q => (
                <button key={q} onClick={() => select(q)}>{q}<ArrowUpRight size={15} /></button>
              ))}</div>
            </div>
          )}
          {expired && <p role="status">The earlier session expired. A new chat has started. Include the topic again if needed.</p>}
          {turns.map((turn, i) => (
            <div key={i} className="kb-turn">
              <div className="kb-question">{turn.question}</div>
              <ResponseBubble turn={turn} select={select} showExperts={showExperts} />
            </div>
          ))}
          {pending && <><div className="kb-question">{pending}</div><Pending sourcesOnly={sourcesOnly} /></>}
          <Problem text={error} />
        </div>
        <form className="kb-composer" onSubmit={e => { e.preventDefault(); void send(); }}>
          <div className="kb-entry">
            <textarea aria-label="Question" ref={inputRef} rows={2} required maxLength={5000}
              value={input} disabled={busy} placeholder={sourcesOnly ? "Search source material…" : "Ask a question or follow up…"}
              onChange={e => setInput(e.target.value)}
              onKeyDown={e => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }} />
            <button className="primary" type="submit" disabled={busy || !input.trim()}><Send size={16} />Send</button>
          </div>
          <div className="kb-footer">
            {settings?.configured && !sourcesOnly ?
              <select aria-label="Answer mode" value={live ? "provider" : "offline"} disabled={busy}
                onChange={e => setModel(e.target.value === "provider")}>
                <option value="offline">Offline · deterministic</option>
                <option value="provider">External model · charges may apply</option>
              </select>
              : <small>{sourcesOnly ? "Offline · source passages" : "Offline · deterministic"}</small>}
            <small>Enter to send · Shift+Enter for a new line</small>
          </div>
        </form>
      </section>
    </div>
  );
}
