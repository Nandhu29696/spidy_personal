// "What SPIDY did" (lib/runs.ts): the activity feed grouped into requests, each
// with one honest status. An approval decided later is its own run, linked back.
import { groupRuns } from "../src/lib/runs";
import type { TraceStep } from "../src/lib";

const NOW = Date.parse("2026-12-22T10:00:00Z");
let seq = 0;
const ev = (run_id: string, agent: string, kind: string, detail: Record<string, unknown> = {}, at = "2026-12-22T09:00:00Z", title = ""): TraceStep =>
  ({ seq: ++seq, run_id, agent, kind, title, detail, created_at: at });
const heard = (run: string, asked: string, at = "2026-12-22T09:00:00Z", live = false) =>
  ev(run, "listener", "heard", live ? { live: true } : {}, at, asked);

const statusOf = (events: TraceStep[], pending: string[] = []) =>
  Object.fromEntries(groupRuns(events, new Set(pending), NOW).map((r) => [r.runId, r.status]));

describe("groupRuns", () => {
  it("marks an answered request completed and a refused one blocked", () => {
    expect(statusOf([
      heard("a", "What's the weather?"), ev("a", "spidy", "replied"),
      heard("b", "Pay the DEWA bill"), ev("b", "guardian", "refused"),
    ])).toEqual({ a: "completed", b: "blocked" });
  });

  it("is waiting while its approval is pending, and verified once approved and read back", () => {
    const asked = [heard("r", "Sort out Omar's renewals"), ev("r", "gate", "approval_requested", { action_id: "act1" })];
    expect(statusOf(asked, ["act1"])).toEqual({ r: "waiting" });

    const decided = [...asked,
      ev("ok", "gate", "approved", { action_id: "act1" }), ev("ok", "doer", "executed", { action_id: "act1" }),
      ev("ok", "doer", "verified", { action_id: "act1" })];
    const [run] = groupRuns(decided, new Set(), NOW);
    expect(run.status).toBe("verified");
    expect(run.linkedRuns).toEqual(["ok"]);
    expect(run.steps).toBe(5);
    expect(run.approvals).toBe(1);
  });

  it("tells declined, expired, failed and unverified approvals apart", () => {
    const req = (run: string, id: string) => [heard(run, run), ev(run, "gate", "approval_requested", { action_id: id })];
    const events = [
      ...req("d", "x1"), ev("d2", "gate", "declined", { action_id: "x1" }),
      ...req("e", "x2"),
      ...req("f", "x3"), ev("f2", "gate", "approved", { action_id: "x3" }),
      ...req("u", "x4"), ev("u2", "gate", "approved", { action_id: "x4" }), ev("u2", "doer", "executed", { action_id: "x4" }),
      ev("u2", "doer", "unverified", { action_id: "x4" }),
      ...req("c", "x5"), ev("c2", "gate", "approved", { action_id: "x5" }), ev("c2", "doer", "executed", { action_id: "x5" }),
    ];
    expect(statusOf(events)).toEqual({ d: "declined", e: "expired", f: "failed", u: "unverified", c: "completed" });
  });

  it("calls a request with no ending running at first, then failed once it goes stale", () => {
    const fresh = [heard("p", "Plan my week", "2026-12-22T09:58:00Z")];
    expect(statusOf(fresh)).toEqual({ p: "running" });
    const stale = [heard("q", "Plan my week", "2026-12-22T09:00:00Z")];
    expect(statusOf(stale)).toEqual({ q: "failed" });
    expect(statusOf([heard("m", "x"), ev("m", "spidy", "model_error")])).toEqual({ m: "failed" });
  });

  it("shows a stop or cancel as such, even after a refusal", () => {
    expect(statusOf([heard("s", "x"), ev("s", "spidy", "stopped")])).toEqual({ s: "stopped" });
    expect(statusOf([heard("c", "x"), ev("c", "guardian", "refused"), ev("c", "spidy", "cancelled")])).toEqual({ c: "cancelled" });
  });

  it("leaves out runs that are not requests, and lists the newest first", () => {
    const runs = groupRuns([
      ev("consent", "spidy", "consent_given"),
      { ...heard("old", "first", "2026-12-21T08:00:00Z") }, ev("old", "spidy", "replied", {}, "2026-12-21T08:00:01Z"),
      heard("new", "second", "2026-12-22T09:30:00Z", true), ev("new", "spidy", "replied"),
      { seq: 999, agent: "spidy", kind: "replied", title: "", detail: {} },
    ], new Set(), NOW);
    expect(runs.map((r) => r.runId)).toEqual(["new", "old"]);
    expect(runs[0].asked).toBe("second");
    expect(runs[0].live).toBe(true);
  });
});
