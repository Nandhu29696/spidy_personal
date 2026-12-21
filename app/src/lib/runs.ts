// Requests to SPIDY, grouped from the stored activity feed (audit U2).
//
// One request is one agent run: it starts with the listener's "heard" step.
// Approving or declining one of its actions is stored as a separate run
// (ADR 0057), linked back by `detail.action_id`, so its outcome is folded
// into the request here. Other runs (consents, passkeys, email set-up,
// document reads) are not requests and are left out.
import type { TraceStep } from "./types";

export type RunStatus =
  | "running" | "waiting" | "completed" | "verified" | "unverified" | "failed"
  | "declined" | "expired" | "cancelled" | "stopped" | "blocked";

export interface RunSummary {
  runId: string;
  /** What the person asked (the "heard" step). */
  asked: string;
  /** Spoken in a live call. */
  live: boolean;
  startedAt: string | null;
  status: RunStatus;
  /** Approvals this request asked for. */
  approvals: number;
  /** Steps in the request itself and in its approval runs. */
  steps: number;
  /** The approval runs linked to this request, to show their steps with it. */
  linkedRuns: string[];
}

/** An approval's outcome, from the run that approved or declined it. */
type Decision = { runId: string; outcome: "executed" | "failed" | "declined"; check?: "verified" | "unverified" | "not_checked"; steps: number };

const actionId = (s: TraceStep): string | undefined => {
  const id = (s.detail as Record<string, unknown> | undefined)?.action_id;
  return typeof id === "string" ? id : undefined;
};

/**
 * Groups `events` (any order) into requests, newest first.
 * `pendingIds` are approvals still waiting; any other undecided approval has expired.
 * `now` and `staleMs` decide when a request with no ending is "running" and when it was left unfinished.
 */
export function groupRuns(events: TraceStep[], pendingIds: Set<string>, now = Date.now(), staleMs = 5 * 60_000): RunSummary[] {
  const byRun = new Map<string, TraceStep[]>();
  for (const e of events) {
    if (!e.run_id) continue;
    const list = byRun.get(e.run_id);
    if (list) list.push(e); else byRun.set(e.run_id, [e]);
  }

  // Approval runs: who approved or declined which action, and how it ended.
  const decisions = new Map<string, Decision>();
  for (const [runId, list] of byRun) {
    const has = (kind: string) => list.some((s) => s.kind === kind);
    const id = list.map(actionId).find(Boolean);
    if (!id || has("heard") || has("approval_requested")) continue;
    if (has("declined")) {
      decisions.set(id, { runId, outcome: "declined", steps: list.length });
    } else if (has("approved")) {
      // A refused signature (approval_rejected) leaves the action pending, so it is not an outcome.
      const check = (["unverified", "verified", "not_checked"] as const).find((k) => has(k));
      const outcome = has("executed") ? "executed" : "failed";
      decisions.set(id, { runId, outcome, check, steps: list.length });
    }
  }

  const runs: RunSummary[] = [];
  for (const [runId, unsorted] of byRun) {
    const list = [...unsorted].sort((a, b) => a.seq - b.seq);
    const heard = list.find((s) => s.agent === "listener" && s.kind === "heard");
    if (!heard) continue;
    const has = (kind: string, agent?: string) => list.some((s) => s.kind === kind && (!agent || s.agent === agent));
    const asked = list.filter((s) => s.kind === "approval_requested").map(actionId).filter((x): x is string => !!x);
    const linked = asked.map((id) => decisions.get(id)).filter((d): d is Decision => !!d);
    const started = heard.created_at ?? list[0].created_at ?? null;

    let status: RunStatus;
    if (has("cancelled", "spidy")) status = "cancelled";
    else if (has("stopped", "spidy")) status = "stopped";
    else if (has("refused", "guardian")) status = "blocked";
    else if (asked.length) status = approvalStatus(asked, decisions, pendingIds);
    else if (has("replied", "spidy")) status = "completed";
    else if (has("model_error", "spidy")) status = "failed";
    else {
      const last = list[list.length - 1].created_at ?? started;
      status = last && now - Date.parse(last) < staleMs ? "running" : "failed";
    }

    runs.push({
      runId, asked: heard.title, live: (heard.detail as Record<string, unknown> | undefined)?.live === true,
      startedAt: started, status, approvals: asked.length,
      steps: list.length + linked.reduce((n, d) => n + d.steps, 0),
      linkedRuns: linked.map((d) => d.runId),
    });
  }
  return runs.sort((a, b) => Date.parse(b.startedAt ?? "") - Date.parse(a.startedAt ?? ""));
}

/** One status for a request that asked for approvals: anything still open first, then anything that went wrong. */
function approvalStatus(ids: string[], decisions: Map<string, Decision>, pendingIds: Set<string>): RunStatus {
  if (ids.some((id) => pendingIds.has(id) && !decisions.has(id))) return "waiting";
  const ds = ids.map((id) => decisions.get(id));
  if (ds.some((d) => d?.outcome === "failed")) return "failed";
  if (ds.some((d) => d?.check === "unverified")) return "unverified";
  const ran = ds.filter((d) => d?.outcome === "executed");
  if (!ran.length) return ds.every((d) => d?.outcome === "declined") ? "declined" : "expired";
  return ran.every((d) => d?.check === "verified") ? "verified" : "completed";
}
