import type { SpidyClient } from "./client";
import { Briefing, Overview, parseTime, PendingAction, TraceStep } from "./types";
import { useCallback, useEffect, useRef, useState } from "react";

import { useI18n } from "../i18n";

const key = (s: TraceStep) => `${s.run_id}:${s.seq}`;

function merge(into: TraceStep[], more: TraceStep[]): TraceStep[] {
  const seen = new Set(into.map(key));
  const out = into.slice();
  for (const s of more) if (!seen.has(key(s))) { seen.add(key(s)); out.push(s); }
  return out;
}

export type RunState = "idle" | "running" | "waiting" | "done" | "failed" | "declined" | "retake";

/** All the live state of a SPIDY desk (Business or Personal): the current run's trace, the
 * approval queue, results, team overview and the audit feed. */
export function useDesk(client: SpidyClient) {
  const { t: tr } = useI18n();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [briefing, setBriefing] = useState<Briefing | null>(null);
  const [actions, setActions] = useState<PendingAction[]>([]);
  const [audit, setAudit] = useState<TraceStep[]>([]);
  const [steps, setSteps] = useState<TraceStep[]>([]);
  const [runState, setRunState] = useState<RunState>("idle");
  const [reply, setReply] = useState<string>("");
  const [meta, setMeta] = useState<string>("");
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const runStart = useRef<Date | null>(null);
  const running = useRef(false);

  const loadOverview = useCallback(async () => setOverview(await client.overview()), [client]);
  const loadBriefing = useCallback(async () => setBriefing(await client.briefing()), [client]);
  const loadActions = useCallback(async () => setActions(await client.actions()), [client]);
  const loadAudit = useCallback(async () => setAudit(await client.activity(200)), [client]);
  const refreshAll = useCallback(
    () => Promise.allSettled([loadOverview(), loadActions(), loadAudit()]),
    [loadOverview, loadActions, loadAudit],
  );

  useEffect(() => {
    refreshAll();
    loadBriefing().catch(() => {});
    const timer = setInterval(() => {
      if (!running.current) Promise.allSettled([loadActions(), loadAudit()]);
    }, 5000);
    return () => clearInterval(timer);
  }, [refreshAll, loadBriefing, loadActions, loadAudit]);

  const startRun = () => {
    running.current = true;
    runStart.current = new Date(Date.now() - 1500);
    setSteps([]);
    setReply("");
    setMeta("");
    setRunState("running");
  };

  const pollLive = useCallback(async () => {
    try {
      const events = await client.activity(30);
      const since = runStart.current;
      setSteps((cur) => merge(cur, events.filter((e) => e.created_at && since && parseTime(e.created_at) >= since)));
    } catch {
      /* the final response still renders every step */
    }
  }, [client]);

  const run = useCallback(async (text: string) => {
    if (running.current) return;
    startRun();
    const t0 = Date.now();
    const poll = setInterval(pollLive, 700);
    try {
      const res = await client.ask(text);
      clearInterval(poll);
      setSteps((cur) => merge(cur, res.trace));
      setReply(res.reply);
      setRunState(res.pending_action ? "waiting" : "done");
      setMeta(`${Date.now() - t0} ms end to end · run ${String(res.run_id).slice(0, 8)}`);
    } catch (e: any) {
      clearInterval(poll);
      setReply(e?.message ?? tr("ask.failed"));
      setRunState("failed");
    } finally {
      running.current = false;
      refreshAll();
    }
  }, [client, pollLive, refreshAll, tr]);

  const decide = useCallback(async (action: PendingAction, approve: boolean) => {
    setBusyAction(action.id);
    try {
      if (approve) {
        const res = await client.approve(action.id, action.payload_hash);
        setSteps((cur) => merge(cur, res.trace ?? []));
        setReply(res.result_spoken_hint ?? tr("ask.done"));
        setRunState("done");
      } else {
        await client.decline(action.id);
        setReply(tr("ask.declined"));
        setRunState("declined");
      }
    } catch (e: any) {
      setReply(e?.message ?? tr("ask.approvalFailed"));
      setRunState("failed");
    } finally {
      setBusyAction(null);
      refreshAll();
    }
  }, [client, refreshAll, tr]);

  const seed = useCallback(async () => {
    await client.seedDemo();
    await refreshAll();
    loadBriefing().catch(() => {});
  }, [client, refreshAll, loadBriefing]);

  /** Trace of a document read (the Reader runs outside the agent loop). */
  const showRun = useCallback(async (runId: string) => {
    setSteps(await client.activity(60, runId));
  }, [client]);

  const now = new Date();
  const pending = actions.filter((a) => a.status === "pending" && parseTime(a.expires_at) > now);
  const done = actions.filter((a) => a.status === "executed" && a.result).slice(0, 5);

  const runs = new Set(audit.filter((e) => e.agent === "listener").map((e) => e.run_id)).size;
  const totals = audit.filter((e) => e.kind === "replied" && (e.detail as any)?.total_ms != null).map((e) => (e.detail as any).total_ms as number);
  const metrics = {
    runs,
    toolCalls: audit.filter((e) => e.kind === "tool_result").length,
    approvals: audit.filter((e) => e.kind === "approved").length,
    refusals: audit.filter((e) => e.kind === "refused").length,
    avgSeconds: totals.length ? (totals.reduce((a, b) => a + b, 0) / totals.length / 1000).toFixed(1) : null,
  };

  return {
    overview, briefing, pending, done, audit, steps, runState, setRunState, reply, meta, busyAction, metrics,
    run, decide, seed, refreshAll, showRun, setReply,
  };
}
