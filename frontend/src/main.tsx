import { createRoot } from "react-dom/client";
import { useEffect, useRef, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  BookOpen,
  CalendarDays,
  ChartNoAxesCombined,
  CheckCheck,
  ChevronRight,
  CircleCheck,
  CircleDashed,
  Database,
  FileStack,
  Inbox as Mail,
  Layers3,
  LayoutDashboard,
  MessagesSquare,
  PanelLeft,
  RefreshCw,
  ScanSearch,
  Send,
  Server,
  UserRoundCheck,
  Waypoints,
  X,
} from "lucide-react";
import Knowledge from "./Knowledge";
import Inbox from "./Inbox";
import Meetings from "./Meetings";
import Evaluations from "./Evaluations";
import { ModuleArt } from "./ModuleArt";
import { Badge, Counter, Notices, Problem, Settings, Sync, useLoad } from "./common";
import "./style.css";

const pages = [
  {
    name: "Overview",
    icon: LayoutDashboard,
    title: "Workspace overview",
    desc: "Monitor your knowledge base, customer inbox and project scopes.",
  },
  {
    name: "Knowledge",
    icon: BookOpen,
    title: "Knowledge Brain",
    desc: "Find product answers, verify sources and publish expert guidance.",
  },
  {
    name: "Inbox",
    icon: Mail,
    title: "Inbox Agent",
    desc: "Review customer requests and approve simulated replies.",
  },
  {
    name: "Meetings",
    icon: FileStack,
    title: "Meeting-to-Scope",
    desc: "Turn transcripts into a scope of work, an estimate and a proposal.",
  },
  {
    name: "Evaluations",
    icon: ChartNoAxesCombined,
    title: "Evaluations",
    desc: "Check case coverage and compare measured model performance.",
  },
];
function route() {
  return pages.find((p) => p.name === location.hash.slice(1)) ?? pages[0];
}
function App() {
  const [page, set] = useState(route),
    [open, menu] = useState(false),
    [compact, collapse] = useState(false),
    [mobile, setMobile] = useState(innerWidth <= 900);
  const [epoch, refresh] = useState(0),
    header = useRef<HTMLButtonElement>(null),
    close = useRef<HTMLButtonElement>(null);
  const settings = useLoad<Settings>("settings", epoch);
  useEffect(() => {
    const handler = () => {
      set(route());
      menu(false);
      window.scrollTo(0, 0);
      document.getElementById("main")?.focus();
    };
    const resize = () => {
      setMobile(innerWidth <= 900);
      if (innerWidth > 900) menu(false);
    };
    window.addEventListener("hashchange", handler);
    window.addEventListener("resize", resize);
    return () => {
      window.removeEventListener("hashchange", handler);
      window.removeEventListener("resize", resize);
    };
  }, []);
  function dismiss() {
    menu(false);
    requestAnimationFrame(() => header.current?.focus());
  }
  useEffect(() => {
    if (open) close.current?.focus();
  }, [open]);
  return (
    <div
      className={"shell" + (compact ? " compact" : "") + (open ? " expanded" : "")}
      onKeyDown={(event) => {
        if (open && event.key === "Escape") dismiss();
      }}
    >
      <a
        href="#main"
        className="skip"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById("main")?.focus();
        }}
      >
        Skip to content
      </a>
      {open && <div className="veil" onClick={dismiss} />}
      <aside id="sidebar">
        <div className="brand-line">
          <a
            href="#Overview"
            aria-label="BusinessLabs overview"
            className="brand"
            onClick={() => menu(false)}
          >
            <span>
              <Layers3 size={26} strokeWidth={2.2} />
            </span>
            <b>BusinessLabs</b>
          </a>
          <button ref={close} className="icon close" onClick={dismiss} aria-label="Close navigation">
            <X />
          </button>
        </div>
        <div className="workspace-name">Workspace</div>
        <nav aria-label="Primary navigation">
          <div
            className="indicator"
            style={{ transform: "translateY(" + pages.indexOf(page) * 52 + "px)" }}
          />
          {pages.map((p) => (
            <a
              href={"#" + p.name}
              onClick={() => menu(false)}
              className={page === p ? "active" : ""}
              aria-label={p.name}
              title={p.name}
              aria-current={page === p ? "page" : undefined}
              key={p.name}
            >
              <p.icon size={19} />
              <span>{p.name}</span>
            </a>
          ))}
        </nav>
        <div className="local">
          <span className="avatar">BL</span>
          <div>
            <b>Local workspace</b>
            <small>Single operator</small>
          </div>
        </div>
      </aside>
      <main inert={open}>
        <header>
          <button
            ref={header}
            className="icon"
            aria-controls="sidebar"
            aria-label="Toggle navigation"
            aria-expanded={mobile ? open : !compact}
            onClick={() => (mobile ? menu(!open) : collapse(!compact))}
          >
            <PanelLeft size={19} />
          </button>
          <span className="crumb">Consultant desk</span>
          <ChevronRight className="crumb" size={14} />
          <b>{page.name}</b>
          <span className="date">
            <CalendarDays size={16} />
            {new Date().toLocaleDateString("en-GB", {
              weekday: "short",
              day: "numeric",
              month: "short",
              year: "numeric",
            })}
          </span>
        </header>
        <div className="content" key={page.name} id="main" tabIndex={-1}>
          <div className="page-title">
            <div>
              <h1>{page.title}</h1>
              <p>{page.desc}</p>
            </div>
            {page.name === "Overview" && (
              <button disabled={settings.loading} onClick={() => refresh((i) => i + 1)}>
                <RefreshCw className={settings.loading ? "spin" : ""} size={15} />
                Refresh
              </button>
            )}
          </div>
          {settings.value?.public_demo && (
            <aside className="public-demo-notice" role="note">
              Public offline demo · Anyone with this link can use and change shared demo records. Do not enter personal or confidential data. Records may reset when the free host restarts. No paid model credentials are deployed.
            </aside>
          )}
          <Problem text={settings.error} />
          {page.name === "Overview" ? (
            <Overview epoch={epoch} settings={settings.value} />
          ) : page.name === "Knowledge" ? (
            <Knowledge settings={settings.value} />
          ) : page.name === "Inbox" ? (
            <Inbox />
          ) : page.name === "Meetings" ? (
            <Meetings />
          ) : (
            <Evaluations settings={settings.value} />
          )}
        </div>
      </main>
    </div>
  );
}
const steps = [
  {
    name: "Request",
    icon: MessagesSquare,
    detail:
      "A customer email or a meeting transcript starts the workflow. Incoming text is treated as untrusted input.",
  },
  {
    name: "Knowledge",
    icon: Database,
    detail:
      "Both agents query Knowledge Brain over HTTP for supporting articles or an approved expert answer.",
  },
  {
    name: "AI decision",
    icon: ScanSearch,
    detail:
      "The selected model drafts a grounded reply or a scope and estimate. Local checks validate its output.",
  },
  {
    name: "Human review",
    icon: UserRoundCheck,
    detail:
      "Reviewers can edit, reject or approve work. Only eligible low-risk how-to replies can bypass review after 20 unchanged approvals.",
  },
  {
    name: "Delivery",
    icon: Send,
    detail: "Email delivery is simulated. A proposal can be exported only after human approval.",
  },
];
function Workflow() {
  const [selected, select] = useState(1);
  const step = steps[selected];
  return (
    <section className="panel workflow">
      <h2>
        <Waypoints />
        Consulting workflow
      </h2>
      <div className="nodes">
        {steps.map(({ name, icon: Icon }, i) => (
          <button aria-pressed={i === selected} key={name} onClick={() => select(i)}>
            <span>
              <Icon />
            </span>
            {name}
          </button>
        ))}
      </div>
      <div className="explain" aria-live="polite">
        <step.icon size={19} />
        <span>{step.detail}</span>
      </div>
    </section>
  );
}
type Status = { status: string };
function Health({ epoch }: { epoch: number }) {
  const services = [
    useLoad<Status>("knowledge/health", epoch),
    useLoad<Status>("inbox/health", epoch),
    useLoad<Status>("meetings/health", epoch),
  ];
  return (
    <section className="panel health">
      <h2>
        <Activity />
        System health
      </h2>
      {services.map((s, i) => {
        const ok = s.value?.status === "ok";
        return (
          <div className="health-row" key={i}>
            <span>{pages[i + 1].title}</span>
            <Badge tone={s.loading ? "neutral" : ok ? "good" : "bad"}>
              <i className="dot" />
              {s.loading ? "Checking" : ok ? "Online" : "Unavailable"}
            </Badge>
          </div>
        );
      })}
      <small>
        <Server size={14} />
        Local service checks
      </small>
    </section>
  );
}
function Overview({ settings, epoch }: { settings?: Settings; epoch: number }) {
  const kb = useLoad<Sync>("knowledge/ingestion/status", epoch),
    inbox = useLoad<{ status: string }[]>("inbox/emails", epoch),
    meet = useLoad<{ status: string }[]>("meetings/meetings", epoch);
  const needs = inbox.value?.filter((x) => ["review", "blocked", "escalated"].includes(x.status)).length;
  const blocked = meet.value?.filter((x) => ["failed", "blocked"].includes(x.status)).length;
  const cards = [
    {
      value: kb.value?.articles,
      unit: "Indexed articles",
      note: kb.value?.running
        ? "Sync running"
        : kb.value?.failed
          ? kb.value.failed + " failed to sync"
          : kb.value?.chunks === 1
            ? "1 chunk"
            : kb.value?.chunks.toLocaleString() + " chunks",
      warn: !!kb.value?.failed,
    },
    {
      value: inbox.value?.length,
      unit: "Customer emails",
      note: needs ? needs + " to review" : "No pending reviews",
      warn: !!needs,
    },
    {
      value: meet.value?.length,
      unit: "Saved meetings",
      note: blocked
        ? blocked + " need" + (blocked === 1 ? "s" : "") + " attention"
        : (meet.value?.filter((x) => x.status === "approved").length ?? 0) + " approved",
      warn: !!blocked,
    },
  ];
  return (
    <>
      <div className="cards">
        {cards.map((c, i) => {
          const p = pages[i + 1];
          return (
            <a className={"card tone-" + i} key={p.name} href={"#" + p.name}>
              <h2>
                <span className="tile">
                  <p.icon />
                </span>
                {p.title}
              </h2>
              <div className="card-body">
                <div>
                  <Counter value={c.value} />
                  <span>{c.unit}</span>
                </div>
                <ModuleArt module={p.name} />
              </div>
              <div className="card-foot">
                {c.value === undefined ? (
                  <span>—</span>
                ) : (
                  <span className={c.warn ? "warn-text" : ""}>
                    {c.warn ? <CircleDashed size={15} /> : <CircleCheck size={15} />}
                    {c.note}
                  </span>
                )}
                <ArrowUpRight size={18} />
              </div>
            </a>
          );
        })}
      </div>
      <Problem text={kb.error || inbox.error || meet.error} />
      <div className="overview-grid">
        <Workflow />
        <Health epoch={epoch} />
      </div>
      <section className="panel model">
        <div>
          <span className="tile">
            <Layers3 />
          </span>
          <div>
            <small>Model provider</small>
            <b>
              {settings
                ? settings.provider === "gemini"
                  ? "Gemini · Development"
                  : "Anthropic · Claude"
                : "—"}
            </b>
          </div>
        </div>
        <div>
          <div>
            <small>Knowledge model</small>
            <b>{settings?.model || "—"}</b>
          </div>
        </div>
        <div>
          <div>
            <small>Cloud image analysis</small>
            <b>{settings ? (settings.vision ? "Enabled" : "Disabled") : "—"}</b>
          </div>
        </div>
        <div>
          <Badge tone={settings?.configured ? "good" : "neutral"}>
            {settings?.configured && <CheckCheck size={15} />}
            {settings ? (settings.configured ? "Key configured" : "Offline available") : "Checking settings"}
          </Badge>
        </div>
      </section>
    </>
  );
}

createRoot(document.getElementById("root")!).render(
  <Notices>
    <App />
  </Notices>,
);
