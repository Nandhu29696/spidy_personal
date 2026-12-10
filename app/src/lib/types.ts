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

export interface AgentReply {
  reply: string;
  pending_action_id?: string | null;
  run_id?: string | null;
  trace: TraceStep[];
  pending_action?: PendingAction | null;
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
