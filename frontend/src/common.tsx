import React, { useEffect, useState, useId, useRef, useContext, createContext } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ExternalLink,
  RefreshCw,
  X,
  LoaderCircle,
  FileText,
} from "lucide-react";

export type Source = {
  url: string;
  title: string;
  images?: string[];
  evidence_type?: "expert" | "image" | "text";
  model?: string;
};
export type Settings = {
  configured: boolean;
  provider: string;
  model: string;
  vision: boolean;
  public_demo?: boolean;
};
export type Sync = {
  running: boolean;
  articles: number;
  chunks: number;
  images: number;
  pending_images: number;
  image_counts?: Record<string, number>;
  recent_images?: {
    article: string;
    title: string;
    url: string;
    checked: string;
    model: string;
    description: string;
    state: string;
    error?: string;
    elapsed_ms: number;
  }[];
  failed: number;
  failures?: { url: string; error: string }[];
  recent_runs: {
    id: number;
    started: string;
    finished?: string;
    state: string;
    total: number;
    processed: number;
    failed: number;
    removed: number;
    error?: string;
  }[];
};
export const label = (s: string) => s.replaceAll("_", " ").replace(/^[a-z]/, (c) => c.toUpperCase());
export const when = (s: string) =>
  new Date(s).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
export async function api<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(
    "/api/" + path,
    body === undefined
      ? { signal }
      : {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(body),
          signal,
        },
  );
  const data = await response.json().catch(() => {
    throw new Error("Unexpected service response (HTTP " + response.status + ").");
  });
  if (!response.ok) {
    const message = data.detail || data.error || data.reason || data.message || response.statusText;
    if (Array.isArray(message))
      throw new Error(
        message
          .map((field) => [field.loc?.slice(1).join(" › "), field.msg].filter(Boolean).join(" — "))
          .join(". "),
      );
    throw new Error(
      typeof message === "string" ? message : "Request failed (HTTP " + response.status + ").",
    );
  }
  return data as T;
}
export function useLoad<T>(path: string, version = 0) {
  const [state, setState] = useState<{ path: string; value?: T; error?: string }>({ path });
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    api<T>(path, undefined, controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setState({ path, value });
      })
      .catch((e) => {
        if (!controller.signal.aborted) setState({ path, error: e.message });
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [path, version]);
  return {
    loading,
    value: state.path === path ? state.value : undefined,
    error: state.path === path ? state.error : undefined,
  };
}
type Tone = "good" | "warn" | "bad" | "info" | "neutral";
const Notice = createContext<(text: string, tone?: Tone) => void>(() => {});
export function Notices({ children }: { children: React.ReactNode }) {
  const [notice, set] = useState<{ text: string; tone: Tone }>();
  useEffect(() => {
    if (notice) {
      const timer = setTimeout(() => set(undefined), 5100);
      return () => clearTimeout(timer);
    }
  }, [notice]);
  return (
    <Notice.Provider value={(text, tone = "good") => set({ text, tone })}>
      {children}
      <div aria-live="polite" className="toasts">
        {notice && (
          <div className={"toast " + notice.tone}>
            {notice.tone === "good" ? <CheckCircle2 /> : <AlertCircle />}
            {notice.text}
            <button className="icon" onClick={() => set(undefined)} aria-label="Dismiss notification">
              <X />
            </button>
          </div>
        )}
      </div>
    </Notice.Provider>
  );
}
export function useAction() {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const notify = useContext(Notice),
    lock = useRef(false);
  async function perform(fn: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setError(message);
      notify(message, "bad");
    } finally {
      setBusy(false);
      lock.current = false;
    }
  }
  return { busy, error, perform, notify };
}
export function Problem({ text }: { text?: string }) {
  return text ? (
    <p className="problem" role="alert">
      <AlertCircle size={17} />
      {text}
    </p>
  ) : null;
}
export function Loading({ children = "Loading…" }: { children?: React.ReactNode }) {
  return (
    <div className="loading" role="status">
      <LoaderCircle className="spin" size={17} />
      {children}
    </div>
  );
}
export function Sources({ items }: { items: Source[] }) {
  if (!items.length) return null;
  return (
    <ul className="sources">
      {items.map((s, i) => (
        <li key={s.url + (s.evidence_type ?? "")}>
          <FileText size={17} />
          <div>
            {/^https?:\/\//i.test(s.url) ? (
              <a href={s.url} target="_blank" rel="noreferrer">
                {s.title} <ExternalLink size={13} />
              </a>
            ) : (
              s.title
            )}
            {s.evidence_type === "image" && (
              <small>{s.model === "Cloud vision" ? "Cloud screenshot analysis" : "Reviewed screenshot · " + s.model}</small>
            )}
            {s.images
              ?.filter((x) => typeof x === "string" && /^https?:\/\//i.test(x))
              .map((x, j) => (
                <a key={x} href={x} target="_blank" rel="noreferrer">
                  Screenshot {j + 1}
                </a>
              ))}
          </div>
          <small>[{i + 1}]</small>
        </li>
      ))}
    </ul>
  );
}
export function Badge({ children, tone }: { children: React.ReactNode; tone?: Tone }) {
  const text = typeof children === "string" ? children.toLowerCase() : "";
  const color =
    tone ||
    (/blocked|partial|medium|escalat|open|urgent|pending|awaiting/.test(text)
      ? "warn"
      : /high risk|failed|rejected|unavailable/.test(text)
        ? "bad"
        : /approved|answered|sent|eligible|completed|success|online|low risk|finished|ready/.test(text)
          ? "good"
          : /draft|processing|running|review/.test(text)
            ? "info"
            : "neutral");
  return <span className={"badge " + color}>{children}</span>;
}
export function Refresh({ onClick, busy = false }: { onClick: () => void; busy?: boolean }) {
  return (
    <button type="button" disabled={busy} className="quiet" onClick={onClick}>
      <RefreshCw className={busy ? "spin" : ""} size={15} />
      Refresh
    </button>
  );
}
export function Fold({
  title,
  children,
  initial = false,
}: {
  title: React.ReactNode;
  children: React.ReactNode;
  initial?: boolean;
}) {
  const [open, set] = useState(initial),
    id = useId();
  return (
    <div className="fold">
      <button
        type="button"
        className="fold-head"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => set(!open)}
      >
        <span>{title}</span>
        <ChevronDown size={17} />
      </button>
      <div className="fold-body" id={id} inert={!open}>
        <div>
          <div className="fold-content">{children}</div>
        </div>
      </div>
    </div>
  );
}
export function Counter({ value }: { value?: number }) {
  const [current, set] = useState<number>();
  const seen = useRef(false);
  useEffect(() => {
    if (value === undefined) return;
    if (seen.current || value < 2 || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      set(value);
      return;
    }
    const start = performance.now();
    let handle: number;
    function frame(now: number) {
      const t = Math.max(0, Math.min(1, (now - start) / 300));
      set(Math.round(value! * (1 - (1 - t) ** 3)));
      if (t < 1) handle = requestAnimationFrame(frame);
      else seen.current = true;
    }
    handle = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(handle);
  }, [value]);
  return (
    <strong className="kpi">
      <span aria-hidden>{value === undefined ? "—" : (current ?? 0).toLocaleString()}</span>
      <span className="sr">{value?.toLocaleString() ?? "Unavailable"}</span>
    </strong>
  );
}
export function Meter({ value, max = 20, name }: { value: number; max?: number; name: string }) {
  return (
    <div
      className="meter"
      role="progressbar"
      aria-label={name}
      aria-valuemax={max}
      aria-valuenow={Math.min(value, max)}
      aria-valuetext={value + " of " + max}
    >
      <i style={{ width: Math.min(100, (value / max) * 100) + "%" }} />
    </div>
  );
}
export function Fields({ value }: { value: unknown }): React.ReactElement {
  if (value === null || value === undefined || value === "") return <span className="muted">—</span>;
  if (Array.isArray(value))
    return value.length ? (
      <ul className="structured">
        {value.map((v, i) => (
          <li key={i}>
            <Fields value={v} />
          </li>
        ))}
      </ul>
    ) : (
      <span className="muted">None recorded</span>
    );
  if (typeof value === "object")
    return (
      <dl className="structured">
        {Object.entries(value).map(([k, v]) => (
          <React.Fragment key={k}>
            <dt>{label(k)}</dt>
            <dd>
              <Fields value={v} />
            </dd>
          </React.Fragment>
        ))}
      </dl>
    );
  return <span>{String(value)}</span>;
}
export function FieldEditor({
  value,
  change,
  name = "Field",
}: {
  value: unknown;
  change: (v: unknown) => void;
  name?: string;
}): React.ReactElement {
  if (Array.isArray(value))
    return (
      <div>
        {value.map((v, i) => (
          <div key={i} className="edit-item">
            <FieldEditor
              name={name + " " + (i + 1)}
              value={v}
              change={(x) => change(value.map((old, j) => (j === i ? x : old)))}
            />
          </div>
        ))}
      </div>
    );
  if (value && typeof value === "object")
    return (
      <div>
        {Object.entries(value).map(([k, v]) => (
          <div key={k}>
            <strong>{label(k)}</strong>
            <FieldEditor
              name={name + " " + label(k)}
              value={v}
              change={(x) => change({ ...value, [k]: x })}
            />
          </div>
        ))}
      </div>
    );
  if (typeof value === "number")
    return (
      <input
        aria-label={name}
        type="number"
        step="any"
        value={value}
        onChange={(e) => change(Number(e.target.value))}
      />
    );
  if (typeof value === "string")
    return (
      <textarea aria-label={name} rows={2} value={value} onChange={(e) => change(e.target.value)} />
    );
  return <Fields value={value} />;
}
