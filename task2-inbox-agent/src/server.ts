import { mkdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { knowledgeClient } from "./clients.js";
import { configuredModel } from "./gemini.js";
import { Store } from "./store.js";
import { Inbox } from "./service.js";
import { makeApp } from "./api.js";

const directory = resolve(process.env.DATA_DIR || "data");
mkdirSync(directory, { recursive: true });
const db = new Store(join(directory, "inbox.sqlite"));
db.recoverInterrupted();
const app = makeApp(
  new Inbox(
    db,
    configuredModel(),
    knowledgeClient(process.env.KNOWLEDGE_URL || "http://127.0.0.1:8001"),
  ),
);
const port = Number(process.env.PORT || 8002);
const server = app.listen(port, process.env.HOST || "127.0.0.1", () =>
  console.info(
    JSON.stringify({
      service: "inbox",
      event: "listening",
      port,
      delivery: "simulated",
    }),
  ),
);
const stop = () => server.close(() => db.db.close());
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
