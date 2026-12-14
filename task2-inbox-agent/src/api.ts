import express from "express";
import { z } from "zod";
import { category, emailInput, reviewInput, Problem } from "./contracts.js";
import { comparePrompts } from "./evaluate.js";
import type { Inbox } from "./service.js";

const deletedFolder = (flag: unknown) =>
  z.enum(["true", "false"]).optional().parse(flag) === "true";
const mode = z.enum(["offline", "live"]).optional();

export function makeApp(inbox: Inbox) {
  const app = express();
  app.disable("x-powered-by");
  app.use(express.json({ limit: "40kb" }));
  app.get("/health", (_req, res) =>
    res.json({
      status: "ok",
      service: "inbox",
      delivery: "simulated",
      offlineDrafting: Boolean(inbox.local),
      model: inbox.model.model,
      provider: process.env.LLM_PROVIDER || "gemini",
      credentialsConfigured:
        process.env.LLM_PROVIDER === "anthropic"
          ? Boolean(process.env.ANTHROPIC_API_KEY?.trim())
          : Boolean(
              process.env.GEMINI_API_KEY?.trim() ||
              process.env.GOOGLE_API_KEY?.trim(),
            ),
    }),
  );
  app.get("/emails", (req, res) => {
    const c =
      req.query.category === undefined
        ? undefined
        : category.parse(req.query.category);
    res.json(
      inbox.store
        .list(deletedFolder(req.query.deleted))
        .filter((e) => !c || e.category === c),
    );
  });
  app.get("/emails/:id", (req, res) =>
    res.json(
      inbox.store.require(req.params.id, deletedFolder(req.query.deleted)),
    ),
  );
  for (const action of ["delete", "restore"] as const) {
    app.post(`/emails/:id/${action}` as const, (req, res) => {
      z.object({}).strict().parse(req.body);
      res.json(inbox.move(req.params.id, action));
    });
  }
  app.post("/emails", async (req, res) => {
    const e = await inbox.receive(emailInput.parse(req.body), mode.parse(req.query.mode));
    res.status(e.status === "blocked" ? 503 : 200).json(e);
  });
  app.post("/emails/:id/retry", async (req, res) => {
    const e = await inbox.retry(req.params.id, mode.parse(req.query.mode));
    res.status(e.status === "blocked" ? 503 : 200).json(e);
  });
  app.post("/emails/:id/review", (req, res) =>
    res.json(inbox.review(req.params.id, reviewInput.parse(req.body))),
  );
  app.get("/autonomy", (_req, res) => res.json(inbox.autonomy()));
  app.post("/autonomy/:category/revoke", (req, res) =>
    res.json(inbox.revoke(category.parse(req.params.category))),
  );
  app.get("/feedback", (_req, res) =>
    res.json({
      active: inbox.store.active().id,
      versions: inbox.store.versions(),
      history: inbox.store.events(),
    }),
  );
  app.post("/feedback/candidates", (_req, res) =>
    res.status(201).json(inbox.candidate()),
  );
  app.post("/feedback/:id/evaluate", async (req, res) => {
    z.object({ allowPaidCalls: z.literal(true) })
      .strict()
      .parse(req.body);
    res.json(await comparePrompts(inbox, Number(req.params.id)));
  });
  for (const action of ["activate", "rollback"]) {
    app.post("/feedback/:id/" + action, (req, res) =>
      res.json(inbox.activate(Number(req.params.id), action === "rollback")),
    );
  }
  app.use((_req, res) =>
    res.status(404).json({ error: "Endpoint not found." }),
  );
  const handleError: express.ErrorRequestHandler = (e, _req, res, _next) => {
    if (e instanceof Problem) {
      res.status(e.status).json({ error: e.message });
      return;
    }
    if (e instanceof z.ZodError) {
      res.status(422).json({
        error: "Input failed validation.",
        fields: e.issues.map((i) => i.path.join(".")),
      });
      return;
    }
    if (e?.type === "entity.parse.failed" || e?.type === "entity.too.large") {
      res
        .status(e.status)
        .json({ error: "Invalid or oversized JSON request." });
      return;
    }
    res.status(500).json({ error: "Inbox operation failed." });
  };
  app.use(handleError);
  return app;
}
