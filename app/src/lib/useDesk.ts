import { SpidyError, uuid4, type SpidyClient } from "./client";
import { withFiles, type Attachment } from "./attach";
import { limitMessage } from "./limits";
import { isPasskeyCancel, passkeysAvailable } from "./passkey";
import { Briefing, ConversationSummary, HouseholdSummary, Overview, parseTime, PendingAction, Picture, ReplyApproval, TraceStep } from "./types";
import { useCallback, useEffect, useRef, useState } from "react";

import { useI18n } from "../i18n";

const key = (s: TraceStep) => `${s.run_id}:${s.seq}`;

function merge(into: TraceStep[], more: TraceStep[]): TraceStep[] {
  const seen = new Set(into.map(key));
  const out = into.slice();
  for (const s of more) if (!seen.has(key(s))) { seen.add(key(s)); out.push(s); }
  return out;
}

/** RFC 4122 version 4 id for a run the client starts (so it can stream it). */
export const newRunId = uuid4;

export interface ChatMessage {
  role: "user" | "spidy";
  text: string;
  /** The stored message's id, when the server has one (to read a reply in the personal voice). */
  id?: string | null;
  runId?: string;
  /** Every approval the reply asked for, e.g. one renewal pack per family member. */
  approvals?: ReplyApproval[];
  failed?: boolean;
  /** Web pages a web_research answer came from (from the run's trace, and stored with the reply). */
  sources?: Source[];
  /** Pictures SPIDY drew: shown until the chat is left, never stored (ADR 0070). */
  pictures?: Picture[];
}

export interface Source {
  title: string;
  url: string;
  rules?: boolean; // false: news and other answers that are not about rules
}

/** The web sources in a run's trace: http(s) links only, each once. */
export function sourcesOf(trace: TraceStep[]): Source[] {
  const out: Source[] = [];
  for (const s of trace) {
    const list = (s.kind === "tool_result" ? (s.detail as any)?.sources : null) ?? [];
    if (!Array.isArray(list)) continue;
    for (const x of list) {
      const url = typeof x?.url === "string" ? x.url : "";
      if (!/^https?:\/\//i.test(url) || out.some((o) => o.url === url)) continue;
      out.push({ title: typeof x.title === "string" && x.title.trim() ? x.title.trim() : url, url, ...(x.rules === false ? { rules: false } : {}) });
    }
  }
  return out.slice(0, 6);
}

export type ApprovalState = "waiting" | "approved" | "declined" | "expired" | "failed";

/** An approval's state now: from the latest list of approvals, else as it was stored with the chat. */
export function approvalState(asked: ReplyApproval, actions: PendingAction[], now = new Date()): ApprovalState {
  const { status, expires_at } = actions.find((a) => a.id === asked.id) ?? asked;
  if (status === "pending") return parseTime(expires_at) > now ? "waiting" : "expired";
  if (status === "cancelled") return "declined";
  if (status === "expired" || status === "failed") return status;
  return "approved";
}

/** How an approval ended (the ApprovalSheet shows each). */
export type Outcome = "approved" | "declined" | "failed" | "cancelled";

export type RunState = "idle" | "running" | "waiting" | "done" | "failed" | "declined" | "retake";

/** All the live state of a SPIDY desk (Business or Personal): the current run's trace, the
 * approval queue, results, team overview and the audit feed. */
export function useDesk(client: SpidyClient) {
  const { t: tr, date } = useI18n();
  const [overview, setOverview] = useState<Overview | null>(null);
  /** The household open in the app and its role (ADR 0033); null without one. */
  const [household, setHousehold] = useState<HouseholdSummary | null>(null);
  const [households, setHouseholds] = useState<HouseholdSummary[]>([]);
  /** The first household lookup has finished (or failed): screens can choose their layout. */
  const [loaded, setLoaded] = useState(false);
  const [briefing, setBriefing] = useState<Briefing | null>(null);
  const [actions, setActions] = useState<PendingAction[]>([]);
  const [audit, setAudit] = useState<TraceStep[]>([]);
  const [steps, setSteps] = useState<TraceStep[]>([]);
  const [runState, setRunState] = useState<RunState>("idle");
  const [reply, setReply] = useState<string>("");
  const [meta, setMeta] = useState<string>("");
  const [busyAction, setBusyAction] = useState<string | null>(null);
  /** Why the last approval of an action did not go through, shown on its card. */
  const [approvalError, setApprovalError] = useState<{ id: string; text: string } | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  /** "stream" when this run's steps arrived over SSE, "poll" when the fallback was used. */
  const [transport, setTransport] = useState<"stream" | "poll" | null>(null);
  /** Bumped whenever SPIDY or an approval may have changed household records: screens reload on it. */
  const [changes, setChanges] = useState(0);
  const runStart = useRef<Date | null>(null);
  const running = useRef(false);
  const currentRun = useRef<string | null>(null);
  /** Stored chats (ADR 0034) and the one open: an id, "new" for a fresh one, or null (the latest). */
  const [conversations, setConversations] = useState<ConversationSummary[] | null>(null);
  const [thread, setThreadState] = useState<string | null>(null);
  const threadRef = useRef<string | null>(null);
  /** A stored chat is being opened (Chat shows a skeleton of the thread). */
  const [opening, setOpening] = useState(false);
  const [chatsFailed, setChatsFailed] = useState(false);
  const setThread = (id: string | null) => {
    threadRef.current = id;
    setThreadState(id);
  };

  const loadOverview = useCallback(async () => {
    try {
      const next = await client.overview();
      setHousehold(client.household);
      setHouseholds(client.householdList);
      setOverview(next);
    } finally {
      setLoaded(true);
    }
  }, [client]);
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

  const loadConversations = useCallback(async () => {
    try {
      const list = await client.conversations();
      setConversations(list);
      setChatsFailed(false);
      return list;
    } catch (e) {
      setConversations((cur) => cur ?? []);
      setChatsFailed(true);
      throw e;
    }
  }, [client]);

  /** Asks SPIDY. False when no answer came, so the caller can give the files back. */
  const run = useCallback(async (text: string, files: Attachment[] = []): Promise<boolean> => {
    if (running.current) return false;
    startRun();
    const t0 = Date.now();
    const runId = newRunId();
    currentRun.current = runId;
    setMessages((m) => [...m, { role: "user", text: withFiles(text, files), runId }]);
    // Live steps: Server-Sent Events where the platform can read a stream
    // (web), otherwise the activity poll. The final response always carries
    // the whole trace, so either way nothing is lost.
    let poll: ReturnType<typeof setInterval> | null = null;
    const abort = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    const startPoll = () => {
      if (!poll) poll = setInterval(pollLive, 700);
      setTransport("poll");
    };
    if (client.canStream) {
      setTransport("stream");
      client.streamRun(runId, (s) => setSteps((cur) => merge(cur, [s])), abort?.signal).catch(() => {
        if (running.current) startPoll();
      });
    } else {
      startPoll();
    }
    try {
      const res = await client.ask(text, runId, threadRef.current, files);
      if (res.conversation_id) setThread(res.conversation_id);
      setSteps((cur) => merge(cur, res.trace));
      setReply(res.reply);
      const approvals = res.pending_actions?.length ? res.pending_actions : res.pending_action ? [res.pending_action] : [];
      setMessages((m) => [...m, { role: "spidy", text: res.answer ?? res.reply, id: res.reply_message_id ?? null, runId,
        approvals, sources: res.sources ?? sourcesOf(res.trace ?? []), pictures: res.pictures?.length ? res.pictures : undefined }]);
      setRunState(approvals.length ? "waiting" : "done");
      setMeta(`${Date.now() - t0} ms end to end · run ${String(res.run_id).slice(0, 8)}`);
      return true;
    } catch (e: any) {
      const msg = e?.code === "owner_only" ? tr("household.ownerOnly") : limitMessage(e, tr, date) ?? e?.message ?? tr("ask.failed");
      setReply(msg);
      setMessages((m) => [...m, { role: "spidy", text: msg, runId, failed: true }]);
      setRunState("failed");
      return false;
    } finally {
      if (poll) clearInterval(poll);
      setTimeout(() => abort?.abort(), 1500); // let the stream deliver its last step
      running.current = false;
      setChanges((n) => n + 1);
      refreshAll();
      loadConversations().catch(() => {});
    }
  }, [client, pollLive, refreshAll, loadConversations, tr]);

  /** Approves or declines; says how it ended, and (for the ApprovalSheet) when the passkey prompt is up. */
  const decide = useCallback(async (action: PendingAction, approve: boolean,
    onStep?: (step: "stepUp" | "signing") => void): Promise<Outcome> => {
    setBusyAction(action.id);
    setApprovalError(null);
    try {
      if (approve) {
        // L4: a passkey check bound to this action comes first (ADR 0016, 0017).
        const passkeyCheck = async () => {
          if (!passkeysAvailable()) throw new SpidyError(tr("passkey.needBrowser"), 0, "passkey_unavailable");
          onStep?.("stepUp");
          return client.stepUp(action.id);
        };
        const sign = (stepUp?: string) => {
          onStep?.("signing");
          return client.approve(action.id, action.payload_hash, stepUp);
        };
        // A family server also asks for one below L4, from a device it cannot prove (ADR 0053).
        const res = action.level >= 4 ? await sign(await passkeyCheck())
          : await sign().catch(async (e: any) => {
            if (e?.code !== "step_up_required") throw e;
            return sign(await passkeyCheck());
          });
        const erase = action.tool_id === "account_delete" && res.action?.status === "executed" ? res.action.result?.erase_on : null;
        if (erase) {
          // Closed at once on the server (ADR 0032): leave, and say when it is erased.
          await client.signOut(tr("account.closed", { date: `${date(erase, false)} ${String(erase).slice(0, 4)}` }));
          return "approved";
        }
        setSteps((cur) => merge(cur, res.trace ?? []));
        setReply(res.result_spoken_hint ?? tr("ask.done"));
        setMessages((m) => [...m, { role: "spidy", text: res.result_spoken_hint ?? tr("ask.done") }]);
        const ran = !res.action?.status || res.action.status === "executed";
        if (!ran) setApprovalError({ id: action.id, text: res.result_spoken_hint ?? tr("ask.approvalFailed") });
        setRunState(ran ? "done" : "failed");
        return ran ? "approved" : "failed";
      }
      await client.decline(action.id);
      setReply(tr("ask.declined"));
      setRunState("declined");
      return "declined";
    } catch (e: any) {
      const text = isPasskeyCancel(e) ? tr("passkey.cancelled")
        : e?.code === "passkey_required" ? tr("passkey.addFirst")
        : e?.code === "step_up_invalid" ? tr("passkey.stepUpFailed")
        : e?.message ?? tr("ask.approvalFailed");
      setApprovalError({ id: action.id, text });
      if (isPasskeyCancel(e)) return "cancelled";
      setReply(text);
      setRunState("failed");
      return "failed";
    } finally {
      setBusyAction(null);
      setChanges((n) => n + 1);
      refreshAll();
    }
  }, [client, refreshAll, tr]);

  const seed = useCallback(async () => {
    await client.seedDemo();
    await refreshAll();
    loadBriefing().catch(() => {});
  }, [client, refreshAll, loadBriefing]);

  /** Shows a stored chat: its turns replace the screen's messages. */
  const openThread = useCallback(async (id: string) => {
    if (running.current) return;
    setOpening(true);
    let found;
    try {
      found = await client.conversation(id);
    } finally {
      setOpening(false);
    }
    setThread(found.id);
    setMessages(found.messages.map((m) => ({ role: m.role === "you" ? "user" : "spidy", text: m.text, id: m.id,
      sources: m.role === "spidy" && m.sources?.length ? m.sources : undefined, approvals: m.approvals })));
    setSteps([]);
    setReply("");
    setMeta("");
    setRunState("idle");
  }, [client]);

  /** Edit a question already asked: the thread forgets it and everything after
   * it (on the server too, so SPIDY's memory matches), then the new question is asked. */
  /** Stop button: the server ends the turn before its next step; the reply then says it stopped. */
  const stopRun = useCallback(async () => {
    const id = currentRun.current;
    if (!id || !running.current) return;
    try {
      await client.cancelRun(id);
    } catch (e: any) {
      if (e?.status !== 404) throw e;
      await new Promise((r) => setTimeout(r, 600));  // the run had not started on the server yet
      if (running.current) await client.cancelRun(id);
    }
  }, [client]);

  const editAndRun = useCallback(async (index: number, text: string, files: Attachment[] = []) => {
    if (running.current) return;
    const before = messages.slice(0, index);
    // The server keeps only turns that got an answer, so failed ones are not counted.
    const userTurn = before.filter((m, k) => m.role === "user" && !before[k + 1]?.failed).length;
    const id = threadRef.current;
    if (id && id !== "new") await client.rewindConversation(id, userTurn, text);
    setMessages(before);
    return run(text, files);
  }, [client, messages, run]);

  /** A new chat: SPIDY starts it without the earlier turns. */
  const newThread = useCallback(() => {
    if (running.current) return;
    setThread("new");
    setMessages([]);
    setSteps([]);
    setReply("");
    setMeta("");
    setRunState("idle");
  }, []);

  /** Opens the latest chat once, when Chat is first shown. */
  const startChat = useCallback(async () => {
    const list = await loadConversations();
    if (threadRef.current === null && list.length && !running.current) await openThread(list[0].id);
  }, [loadConversations, openThread]);

  const removeThread = useCallback(async (id: string) => {
    await client.deleteConversation(id);
    if (threadRef.current === id) newThread();
    await loadConversations();
  }, [client, loadConversations, newThread]);

  /** Steps of one run: a document read (the Reader runs outside the agent loop), or a past request
   *  with the runs that approved or declined its actions (`linked`; audit U2). */
  const showRun = useCallback(async (runId: string, linked: string[] = []) => {
    const parts = await Promise.all([runId, ...linked].map((id) => client.activity(60, id)));
    setSteps(parts.flat().sort((a, b) => parseTime(a.created_at ?? "").getTime() - parseTime(b.created_at ?? "").getTime()
      || a.seq - b.seq));
  }, [client]);

  const now = new Date();
  const pending = actions.filter((a) => a.status === "pending" && parseTime(a.expires_at) > now);
  /** Approvals that ran out in the last 24 hours, shown greyed on Screen 16 (§19.19). */
  const dayAgo = new Date(now.getTime() - 86400000);
  const expired = actions.filter((a) => (a.status === "pending" || a.status === "expired")
    && parseTime(a.expires_at) <= now && parseTime(a.expires_at) > dayAgo).slice(0, 3);
  const done = actions.filter((a) => a.status === "executed" && a.result
    && (a.tool_id === "prepare_renewal_pack" || a.tool_id === "email_draft")).slice(0, 5);

  const runs = new Set(audit.filter((e) => e.agent === "listener").map((e) => e.run_id)).size;
  const totals = audit.filter((e) => e.kind === "replied" && (e.detail as any)?.total_ms != null).map((e) => (e.detail as any).total_ms as number);
  const metrics = {
    runs,
    toolCalls: audit.filter((e) => e.kind === "tool_result").length,
    approvals: audit.filter((e) => e.kind === "approved").length,
    refusals: audit.filter((e) => e.kind === "refused").length,
    avgSeconds: totals.length ? (totals.reduce((a, b) => a + b, 0) / totals.length / 1000).toFixed(1) : null,
  };

  /** What the role in the open household allows (§10.7). With no household, nothing is held back. */
  const can = useCallback((permission: string) => !household || household.permissions.includes(permission), [household]);

  return {
    overview, briefing, household, households, can, loaded, actions, pending, expired, done, audit, steps, runState, setRunState, reply, meta, busyAction, metrics,
    conversations, thread, chatsFailed, threadLoading: opening || (conversations === null && !chatsFailed && thread === null), startChat, openThread, newThread, removeThread, editAndRun, stopRun, loadConversations,
    run, decide, seed, errorFor: (id: string) => (approvalError?.id === id ? approvalError.text : undefined), refreshAll, showRun, setReply, messages, transport, loadActions, changes, bump: () => setChanges((n) => n + 1),
  };
}
