import { BookOpen, FileStack, Inbox, ChartNoAxesCombined } from "lucide-react";
import { Badge, Counter, Loading, Meter, Problem, Settings, useLoad } from "./common";

type Group = {
  model: string;
  reported_models?: string[];
  task: string;
  scored: number;
  pass_fraction: number | null;
  median_latency_s: number | null;
  mean_estimated_usd: number | null;
  counts: Record<string, number>;
};
type Report = {
  id: string;
  provider: string;
  models: string[];
  status: string;
  reason?: string;
  groups?: Group[];
  counts?: Record<string, number>;
};
const tasks: Record<string, { name: string; icon: typeof Inbox }> = {
  task1: { name: "Knowledge Brain", icon: BookOpen },
  task2: { name: "Inbox Agent", icon: Inbox },
  task3: { name: "Meeting-to-Scope", icon: FileStack },
};
export default function Evaluations({ settings }: { settings?: Settings }) {
  const { value, error } = useLoad<{
    datasets: { task: string; count: number }[];
    report: Report | null;
  }>("evaluations");
  if (!value) return error ? <Problem text={error} /> : <Loading>Reading evaluation cases…</Loading>;
  const total = value.datasets.reduce((n, row) => n + row.count, 0);
  const groups = value.report?.groups ?? [],
    scored = groups.reduce((n, row) => n + row.scored, 0);
  return (
    <>
      <div className="section-heading">
        <h2>Case coverage</h2>
        <Badge>{total + " configured cases"}</Badge>
      </div>
      <div className="cards">
        {value.datasets.map((d, i) => {
          const task = tasks[d.task.split("-")[0]],
            Icon = task.icon;
          return (
            <section className={"card coverage tone-" + i} key={d.task}>
              <h2>
                <span className="tile">
                  <Icon />
                </span>
                {task.name}
              </h2>
              <div className="coverage-count">
                <Counter value={d.count} />
                <span>configured cases</span>
              </div>
              <Meter name={task.name + " coverage"} value={d.count} />
              <small>Target of 20 · {d.count >= 20 ? "Met" : 20 - d.count + " remaining"}</small>
            </section>
          );
        })}
      </div>
      <section className="panel">
        <div className="panel-title">
          <h2>
            <ChartNoAxesCombined />
            Live model comparison
          </h2>
          <Badge>{scored ? value.report?.status : "Awaiting run"}</Badge>
        </div>
        {scored > 0 ? (
          <>
            <p>
              Latest scored run · {value.report?.id} · {value.report?.provider}
            </p>
            <p>
              {Object.entries(value.report?.counts ?? {})
                .map(([k, n]) => n + " " + k.toLowerCase())
                .join(" · ")}
            </p>
          </>
        ) : (
          <p>
            Coverage counts test cases on disk. Quality, latency and cost require a live comparison. No
            benchmark runs from this page.
          </p>
        )}
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Model</th>
                <th>Task</th>
                <th>Scored</th>
                <th>Pass rate</th>
                <th>Median time</th>
                <th>Mean cost</th>
              </tr>
            </thead>
            <tbody>
              {scored ? (
                groups.map((g) => (
                  <tr key={g.model + g.task}>
                    <td>
                      {g.model}
                      {!!g.reported_models?.length && (
                        <small>Reported · {g.reported_models.join(", ")}</small>
                      )}
                    </td>
                    <td>{tasks[g.task]?.name || g.task}</td>
                    <td>{g.scored}</td>
                    <td>{g.pass_fraction == null ? "—" : (100 * g.pass_fraction).toFixed(1) + "%"}</td>
                    <td>{g.median_latency_s == null ? "—" : g.median_latency_s + " s"}</td>
                    <td>
                      {g.mean_estimated_usd == null ? "—" : "$" + g.mean_estimated_usd.toPrecision(4)}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={6} className="empty">
                    No scored model results yet
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <p className="muted">
          {scored
            ? "Blocked cases are excluded from pass rates. A dash means the measurement is unavailable or incomplete."
            : "See EVALS.md for offline planning commands and the separate, billable live workflow."}
        </p>
        {value.report?.reason && <p>{value.report.reason}</p>}
        {settings?.provider === "gemini" && (
          <p className="note">
            Gemini is configured for development. The assignment requires Claude and evidence for model
            choices.
          </p>
        )}
      </section>
    </>
  );
}
