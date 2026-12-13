/**
 * The family renewal chain behind "SPIDY caught this": which renewals wait
 * for which, across the whole family. Built only from the planner's steps in
 * GET /overview (`after`, or `blocked_by` from an older server), so the same
 * documents always give the same chain. No model call.
 */
import type { MemberOverview, PlanStep } from "../lib";
import { sortMembers } from "./Family";

export interface ChainNode {
  key: string;
  member: MemberOverview;
  step: PlanStep;
  days_left: number;
  status: string;
  /** Keys of the nodes this one waits for. */
  waits: string[];
  stage: number;
}

export interface Chain {
  nodes: ChainNode[];
  /** stages[0] can start now; stages[n] waits for something in an earlier stage. */
  stages: ChainNode[][];
  people: number;
}

/** A sponsor whose residence visa holds back dependants' visas. */
export interface SponsorFact { sponsor: MemberOverview; dependants: MemberOverview[] }
/** A document of one person that has to come before another of theirs. */
export interface GateFact { member: MemberOverview; gate: string; gated: string; days_left: number; status: string }

export interface FamilyChains {
  main: Chain | null;
  others: Chain[];
  sponsors: SponsorFact[];
  gates: GateFact[];
  otherGates: GateFact[];
  byKey: Record<string, ChainNode>;
}

const keyOf = (memberId: string, docType: string) => `${memberId}:${docType}`;
const SEVERITY: Record<string, number> = { expired: 0, urgent: 1, due: 2, ok: 3 };

function waitsOf(step: PlanStep): string[] {
  if (Array.isArray(step.after)) return step.after;
  return step.blocked_by ? [step.blocked_by] : [];
}

export function familyChains(people: MemberOverview[]): FamilyChains {
  const members = sortMembers(people);
  const rank = Object.fromEntries(members.map((m, i) => [m.id, i]));
  const byKey: Record<string, ChainNode> = {};
  for (const m of members) {
    for (const s of m.steps ?? []) {
      const doc = m.documents.find((d) => d.doc_type === s.doc_type);
      byKey[keyOf(m.id, s.doc_type)] = {
        key: keyOf(m.id, s.doc_type), member: m, step: s,
        days_left: doc?.days_left ?? 0, status: doc?.status ?? "due", waits: [], stage: 0,
      };
    }
  }
  for (const node of Object.values(byKey)) {
    for (const w of waitsOf(node.step)) {
      const target = w.startsWith("sponsor:")
        ? (node.member.sponsor_id ? keyOf(String(node.member.sponsor_id), "residence_visa") : null)
        : keyOf(node.member.id, w);
      if (target && byKey[target] && target !== node.key && !node.waits.includes(target)) node.waits.push(target);
    }
  }

  // Stage = the longest run of waits before a step (a cycle cannot come from the planner; guarded anyway).
  const seen = new Set<string>();
  const stageOf = (key: string): number => {
    const n = byKey[key];
    if (seen.has(key)) return n.stage;
    seen.add(key);
    n.stage = n.waits.length ? 1 + Math.max(...n.waits.map(stageOf)) : 0;
    return n.stage;
  };
  Object.keys(byKey).forEach(stageOf);

  // Connected groups that have at least one wait.
  const parent: Record<string, string> = {};
  const find = (k: string): string => (parent[k] === undefined || parent[k] === k ? k : (parent[k] = find(parent[k])));
  for (const n of Object.values(byKey)) for (const w of n.waits) parent[find(n.key)] = find(w);
  const groups: Record<string, ChainNode[]> = {};
  for (const n of Object.values(byKey)) {
    const linked = n.waits.length || Object.values(byKey).some((o) => o.waits.includes(n.key));
    if (linked) (groups[find(n.key)] ??= []).push(n);
  }
  const order = (a: ChainNode, b: ChainNode) =>
    a.stage - b.stage || rank[a.member.id] - rank[b.member.id] || a.step.order - b.step.order;
  const chains: Chain[] = Object.values(groups).map((nodes) => {
    nodes.sort(order);
    const stages: ChainNode[][] = [];
    for (const n of nodes) (stages[n.stage] ??= []).push(n);
    return { nodes, stages: stages.filter(Boolean), people: new Set(nodes.map((n) => n.member.id)).size };
  });
  const crossFamily = (c: Chain) => c.nodes.some((n) => n.waits.some((w) => byKey[w].member.id !== n.member.id));
  chains.sort((a, b) => Number(crossFamily(b)) - Number(crossFamily(a)) || b.nodes.length - a.nodes.length);
  const main = chains[0] ?? null;

  const sponsors: SponsorFact[] = [];
  const gates: GateFact[] = [];
  const otherGates: GateFact[] = [];
  for (const c of chains) {
    for (const n of c.nodes) {
      for (const w of n.waits) {
        const gate = byKey[w];
        if (gate.member.id !== n.member.id) {
          let fact = sponsors.find((f) => f.sponsor.id === gate.member.id);
          if (!fact) sponsors.push((fact = { sponsor: gate.member, dependants: [] }));
          if (!fact.dependants.some((d) => d.id === n.member.id)) fact.dependants.push(n.member);
        } else if (!(gate.step.doc_type === "residence_visa" && n.step.doc_type === "emirates_id")) {
          // The Emirates ID following the visa is routine; every other gate is worth saying.
          (c === main ? gates : otherGates).push({
            member: n.member, gate: gate.step.doc_type, gated: n.step.doc_type, days_left: gate.days_left, status: gate.status,
          });
        }
      }
    }
  }
  const urgency = (a: GateFact, b: GateFact) => (SEVERITY[a.status] ?? 3) - (SEVERITY[b.status] ?? 3) || a.days_left - b.days_left;
  gates.sort(urgency);
  otherGates.sort(urgency);
  return { main, others: chains.slice(1), sponsors, gates, otherGates, byKey };
}
