// Shapes returned by the SPIDY backend (backend/app/schemas, compliance router).

export interface TraceStep {
  seq: number;
  agent: string; // listener | guardian | brain | planner | reader | doer | gate | reply ...
  kind: string;
  title: string;
  detail: Record<string, unknown>;
  duration_ms?: number | null;
  created_at?: string | null;
  run_id?: string | null;
}

export interface PendingAction {
  id: string;
  tool_id: string;
  args: Record<string, any>;
  level: number;
  spoken_summary: string;
  status: string; // pending | executed | cancelled | expired ...
  expires_at: string;
  payload_hash?: string | null;
  result?: Record<string, any> | null;
}

/** An approval a reply asked for, with its state when it was read. */
export type ReplyApproval = Pick<PendingAction, "id" | "tool_id" | "spoken_summary" | "status" | "expires_at">;

export interface AgentReply {
  reply: string;
  /** The reply without its list of waiting approvals: the chat shows each one's live state instead. */
  answer?: string | null;
  /** The web pages the answer came from. */
  sources?: { title: string; url: string }[];
  pending_action_id?: string | null;
  run_id?: string | null;
  trace: TraceStep[];
  pending_action?: PendingAction | null;
  /** Every approval this turn created; pending_action is the first of them. */
  pending_actions?: PendingAction[];
  conversation_id?: string | null;
  /** SPIDY's stored reply, so it can be read aloud in the personal voice (ADR 0051). */
  reply_message_id?: string | null;
  /** Pictures SPIDY drew for this reply; the server keeps no copy (ADR 0070). */
  pictures?: Picture[];
}

export interface Picture { mime_type: string; base64: string }

/** One stored chat thread (ADR 0034). */
export interface ConversationSummary {
  id: string;
  title: string;
  channel: string;
  household_id: string | null;
  created_at: string;
  last_message_at: string;
  messages: number;
  /** A live voice call (channel "voice", ADR 0056): how long it lasted. */
  call_seconds?: number | null;
}

export interface ConversationThread {
  id: string;
  title: string;
  /** `sources`: on SPIDY's reply, the web pages a web_research answer came from. */
  messages: { id: string; role: "you" | "spidy"; text: string; created_at: string;
    sources?: { title: string; url: string }[]; approvals?: ReplyApproval[] }[];
}

export interface ActionResult {
  action: PendingAction;
  result_spoken_hint?: string | null;
  trace: TraceStep[];
}

export interface DocStatus {
  doc_type: string;
  label: string;
  expiry_date: string;
  days_left: number;
  status: string; // ok | due_soon | urgent | expired ...
  [k: string]: unknown;
}

export interface PlanStep {
  order: number;
  doc_type: string;
  action: string;
  start_by: string;
  reason: string;
  blocked_by: string | null; // a doc_type, or "sponsor:<name>" on the Personal edition
  verify_at: string[];
  after?: string[]; // everything the step waits for, in the same form as blocked_by
}

export interface MemberOverview {
  id: string;
  name: string;
  role?: string | null;
  relationship?: string | null; // self | spouse | child | parent | other
  sponsor_id?: string | null;
  severity: string;
  documents: DocStatus[];
  steps?: PlanStep[];
  warnings?: string[];
  [k: string]: unknown;
}

/** GET /households (ADR 0028): one entry per active membership; `primary` is the account's own household.
 * `permissions` are the role's (ADR 0033): the app shows only what they allow. */
export interface HouseholdSummary {
  id: string; name: string; emirate: string; synthetic: boolean;
  role: "owner" | "adult" | "viewer" | "platform_admin"; member_id: string | null; primary: boolean;
  permissions: string[];
}

/** GET /households/{hid}/memberships (ADR 0033): the accounts that can open the household. */
export interface HouseholdAccessRow {
  id: string; role: "owner" | "adult" | "viewer" | "platform_admin"; member_id: string | null; member: string | null;
  you: boolean; joined_at: string | null; changeable: boolean;
}

/** GET /households/{hid}/usage (ADR 0030): this month's AI use against the allowance. */
export interface AiUsage {
  period: { start: string; renews_on: string; time_zone: string };
  ai_actions: number; agent_turns: number; document_reads: number;
  tokens_in: number; tokens_out: number; cost_usd: string;
  limits: { ai_actions: number | null; cost_usd: string | null };
  exhausted: "actions" | "budget" | null;
}

export interface Overview {
  household: { id: string; name: string; emirate?: string; synthetic?: boolean } | null;
  members: MemberOverview[];
  today?: string;
  [k: string]: unknown;
}

export interface BriefingAlert {
  member: string;
  member_id: string;
  document: string;
  doc_type?: string;
  days_left: number;
  status: string;
}

export interface Briefing {
  sentence: string;
  today?: string;
  alerts?: BriefingAlert[];
  [k: string]: unknown;
}

export interface Extraction {
  run_id: string;
  status: "ok" | "retake";
  doc_type: string | null;
  expiry_date: string | null;
  issues: string[];
  [k: string]: unknown;
}

/** Parse a backend timestamp; naive values are UTC. */
export function parseTime(value: string): Date {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : `${value}Z`);
}

/** A moment on the UAE's clock (UTC+4, no daylight saving), wherever this device is: "2027-01-02T17:00".
 *  Every date and time shown comes from here or from the server, which also answers in UAE time. */
export function uaeClock(when: Date = new Date()): string {
  return new Date(when.getTime() + 4 * 3600_000).toISOString().slice(0, 16);
}

// ---------------------------------------------------------------- Phase 2 household records

export interface FamilyMember {
  id: string;
  full_name: string;
  relationship: string | null;
  role?: string | null;
  nationality?: string | null;
  sponsor_id: string | null;
  birth_date: string | null;
  phone: string | null;
  is_emergency_contact: boolean;
}

export interface VaultDocument {
  id: string;
  member_id: string;
  member: string;
  doc_type: string;
  label: string;
  number_last4: string | null;
  number?: string | null;
  issue_date: string | null;
  expiry_date: string;
  days_left: number;
  status: "expired" | "urgent" | "due" | "ok";
  source: string;
}

export interface HouseholdTask {
  id: string;
  kind: string;
  title: string;
  notes: string | null;
  due_at: string | null;
  recurrence: string;
  amount: number | null;
  status: string;
  visibility: "private" | "household";
  member_id: string | null;
  member: string | null;
  source: string;
}

export interface ShoppingItem { id: string; title: string; quantity: string | null; done: boolean }
export interface ShoppingListT { id: string; name: string; visibility: string; items: ShoppingItem[] }

export interface CalendarItem {
  type: string; // event | task | bill | subscription | birthday | school | chore | renewal
  id: string;
  title: string;
  at: string;
  members: string[];
  location?: string | null;
  amount?: number | null;
  visibility?: string;
}

export interface Expense {
  id: string;
  amount: number;
  currency: string;
  category: string;
  merchant: string | null;
  spent_on: string;
  visibility: string;
  source: string;
}

export interface FinanceSummary {
  period: string;
  currency: string;
  total: number;
  previous_total: number;
  change_pct: number | null;
  by_category: { category: string; total: number; previous: number; change_pct: number | null }[];
  largest: { id: string; amount: number; category: string; merchant: string | null; spent_on: string }[];
  budgets: { id: string; category: string; limit: number; spent: number; remaining: number; used_pct: number; status: "ok" | "near" | "over" }[];
  subscriptions: { count: number; monthly_total: number };
}

export interface Memory { id: string; kind: string; content: string; source: string; visibility: string; created_at: string | null; last_used_at?: string | null }
export interface ConsentState { purpose: string; granted: boolean; version: string | null; changed_at: string | null }
/** GET /me/notification-preferences (ADR 0027). Times are 24-hour Asia/Dubai. */
export interface NotificationPreferences {
  timezone: string;
  in_app: { enabled: true; can_turn_off: false };
  push: { enabled: boolean; available: boolean; quiet_hours: { from: string; to: string } | null; quiet_now: boolean; quiet_until: string | null };
  digest: { enabled: boolean; available: boolean };
}
export interface UndoRef { collection: string; id: string; action: "created" | "deleted" }

/** A notification in the in-app feed (Screen 16; ADR 0015). `subject` is set
 * for document reminders so the app can word them in the user's language. */
export interface AppNotification {
  id: string;
  kind: string;
  category: "documents" | "family" | "finance" | "system";
  severity: "info" | "high" | "critical" | string;
  title: string;
  body: string;
  link: string | null;
  subject: DocumentSubject | InvitationSubject | null;
  read: boolean;
  created_at: string | null;
}
/** A document reminder's subject. */
export interface DocumentSubject { member_id: string; doc_type: string; expiry_date: string; status: string }
/** An accepted invitation's subject (W71; ADR 0033). */
export interface InvitationSubject { invitation_id: string; role: string; member_id: string | null }
export interface NotificationPage { items: AppNotification[]; unread: number; next_cursor: string | null }
/** One event of the live feed, GET /notifications/stream (ADR 0018). */
export type NotificationStreamEvent =
  | { type: "unread"; data: { household_id: string; unread: number } }
  | { type: "notification"; data: AppNotification & { household_id: string } }
  | { type: "reset"; data: { household_id: string } };

/** GET /households/{hid}/invitations (ADR 0024). `token` only while open. */
export interface Invitation {
  id: string;
  role: "adult" | "viewer";
  status: "pending" | "accepted" | "revoked" | "expired";
  member_id: string | null;
  member: string | null;
  expires_at: string;
  accepted_at: string | null;
  created_at: string | null;
  token: string | null;
}

/** GET /invitations/{token}: what the invitee is asked to join. */
export interface InvitationPreview {
  household_id: string;
  household: string | null;
  role: "adult" | "viewer";
  member_id: string | null;
  member: string | null;
  expires_at: string;
  synthetic: boolean;
}

/** Live voice (ADR 0056). `reason` says why it cannot start: the server has it off, the AI switch or the
 * person's own voice consent is off, or a call is already open. */
export type LiveStatus = {
  available: boolean;
  reason: "live_voice_off" | "ai_consent_off" | "voice_consent_off" | "busy" | null;
  model: string | null;
  max_seconds: number;
};
export type LiveTicket = { ticket: string; protocol: string; path: string; expires_in: number; max_seconds: number };
