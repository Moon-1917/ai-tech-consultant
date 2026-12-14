import { DatabaseSync } from "node:sqlite";
import { categories, Problem } from "./contracts.js";
import type { Email, Category, Version } from "./contracts.js";

export class Store {
  readonly db: DatabaseSync;
  constructor(path: string) {
    this.db = new DatabaseSync(path);
    this.db.exec(`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;
      CREATE TABLE IF NOT EXISTS emails(id TEXT PRIMARY KEY, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS streaks(category TEXT PRIMARY KEY, streak INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS versions(id INTEGER PRIMARY KEY,data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS config(key TEXT PRIMARY KEY,value INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS policy_events(id INTEGER PRIMARY KEY,at TEXT NOT NULL,event TEXT NOT NULL);`);
    this.transaction(() => {
      if (!this.versions().length)
        this.putVersion({
          id: 1,
          parent: null,
          createdAt: new Date().toISOString(),
          tips: [],
          feedbackIds: [],
          regression: null,
        });
      this.db
        .prepare("INSERT OR IGNORE INTO config(key,value) VALUES('active',1)")
        .run();
      for (const c of categories)
        this.db.prepare("INSERT OR IGNORE INTO streaks VALUES(?,0)").run(c);
    });
  }
  recoverInterrupted() {
    this.transaction(() => {
      for (const e of this.list().filter((e) => e.status === "processing")) {
        e.status = "blocked";
        e.failureStatus = 503;
        e.qualified = false;
        e.reason = "Processing was interrupted. Retry the email.";
        this.audit(e, "interrupted", e.reason);
        if (e.category) this.setStreak(e.category, 0);
        this.save(e);
      }
    });
  }
  transaction<T>(fn: () => T): T {
    this.db.exec("BEGIN IMMEDIATE");
    try {
      const result = fn();
      this.db.exec("COMMIT");
      return result;
    } catch (e) {
      this.db.exec("ROLLBACK");
      throw e;
    }
  }
  bindModel(name: string) {
    this.transaction(() => {
      const previous = this.db
        .prepare("SELECT value FROM config WHERE key='model'")
        .get()?.value;
      if (previous !== name) {
        this.db
          .prepare("INSERT OR REPLACE INTO config VALUES('model',?)")
          .run(name);
        this.db.exec("UPDATE streaks SET streak=0");
        this.event("Model configuration changed. All approval streaks reset.");
      }
    });
  }
  get(id: string): Email | undefined {
    const row = this.db.prepare("SELECT data FROM emails WHERE id=?").get(id);
    return row ? (JSON.parse(String(row.data)) as Email) : undefined;
  }
  require(id: string, deleted = false) {
    const e = this.get(id);
    if (!e || Boolean(e.deletedAt) !== deleted)
      throw new Problem(404, "Email not found in this folder.");
    return e;
  }
  save(e: Email) {
    e.updatedAt = new Date().toISOString();
    this.db
      .prepare("INSERT OR REPLACE INTO emails VALUES(?,?)")
      .run(e.id, JSON.stringify(e));
    return e;
  }
  list(deleted = false): Email[] {
    return this.db
      .prepare("SELECT data FROM emails ORDER BY rowid DESC")
      .all()
      .map((r) => JSON.parse(String(r.data)) as Email)
      .filter((e) => Boolean(e.deletedAt) === deleted);
  }
  audit(e: Email, action: string, detail: string) {
    e.history.push({ at: new Date().toISOString(), action, detail });
  }
  event(event: string) {
    this.db
      .prepare("INSERT INTO policy_events(at,event) VALUES(?,?)")
      .run(new Date().toISOString(), event);
  }
  events() {
    return this.db
      .prepare("SELECT at,event FROM policy_events ORDER BY id DESC LIMIT 100")
      .all();
  }
  streak(c: Category) {
    return Number(
      this.db.prepare("SELECT streak FROM streaks WHERE category=?").get(c)
        ?.streak ?? 0,
    );
  }
  setStreak(c: Category, n: number) {
    this.db.prepare("UPDATE streaks SET streak=? WHERE category=?").run(n, c);
  }
  // Credit only consecutive approvals from the same drafting engine.
  // Legacy streaks belong to the previously configured external model.
  selectLane(category: Category, model: string) {
    const key = "lane:" + category;
    const value = (k: string) => this.db.prepare("SELECT value FROM config WHERE key=?").get(k)?.value;
    if ((value(key) ?? value("model")) !== model) {
      this.setStreak(category, 0);
      this.event("Drafting engine changed. Reset approvals for " + category);
    }
    this.db.prepare("INSERT OR REPLACE INTO config VALUES(?,?)").run(key, model);
  }
  versions(): Version[] {
    return this.db
      .prepare("SELECT data FROM versions ORDER BY id DESC")
      .all()
      .map((r) => JSON.parse(String(r.data)) as Version);
  }
  version(id: number) {
    const row = this.db.prepare("SELECT data FROM versions WHERE id=?").get(id);
    if (!row) throw new Problem(404, "Prompt version not found.");
    return JSON.parse(String(row.data)) as Version;
  }
  active() {
    return this.version(
      Number(
        this.db.prepare("SELECT value FROM config WHERE key='active'").get()
          ?.value,
      ),
    );
  }
  putVersion(v: Version) {
    this.db
      .prepare("INSERT OR REPLACE INTO versions VALUES(?,?)")
      .run(v.id, JSON.stringify(v));
    return v;
  }
  activate(id: number) {
    this.db.prepare("UPDATE config SET value=? WHERE key='active'").run(id);
    this.db.exec("UPDATE streaks SET streak=0");
    this.event(`Activated prompt v${id}. All approval streaks reset.`);
  }
}
