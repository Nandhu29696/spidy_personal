import type { TraceStep } from "../lib";
import React from "react";
import { ScrollView, useWindowDimensions, View } from "react-native";
import Svg, { G, Path, Rect, Text as SvgText } from "react-native-svg";

import { useTheme } from "./theme";

export type NodeKey = "listener" | "guardian" | "brain" | "planner" | "reader" | "doer" | "gate" | "reply";
export type NodeState = "idle" | "active" | "done" | "blocked" | "waiting";

const NODES: Record<NodeKey, { x: number; y: number; label: string; sub: string }> = {
  listener: { x: 70, y: 125, label: "Listener", sub: "intent in" },
  guardian: { x: 210, y: 125, label: "Guardian", sub: "policy check" },
  brain: { x: 360, y: 125, label: "SPIDY brain", sub: "Gemini plan" },
  planner: { x: 520, y: 45, label: "Planner", sub: "rules + dates" },
  reader: { x: 520, y: 125, label: "Reader", sub: "vision" },
  doer: { x: 520, y: 205, label: "Doer", sub: "tools" },
  gate: { x: 680, y: 125, label: "Approval gate", sub: "signed device" },
  reply: { x: 830, y: 125, label: "Outcome", sub: "reply + results" },
};
const FONT = "PlusJakartaSans_700Bold, Plus Jakarta Sans, system-ui, sans-serif";
const EDGES: [NodeKey, NodeKey][] = [
  ["listener", "guardian"], ["guardian", "brain"], ["brain", "planner"], ["brain", "reader"], ["brain", "doer"],
  ["planner", "brain"], ["doer", "gate"], ["planner", "gate"], ["gate", "doer"], ["brain", "reply"], ["gate", "reply"], ["guardian", "reply"],
];

/** Which graph node a trace step belongs to (same mapping as the web console). */
export function nodeFor(step: TraceStep): [NodeKey | null, NodeState] {
  const { agent, kind } = step;
  if (agent === "listener") return ["listener", "active"];
  if (agent === "guardian") {
    if (kind === "refused" || kind === "rejected" || kind === "approval_rejected") return ["guardian", "blocked"];
    if (kind === "unverified") return ["guardian", "waiting"];
    if (kind === "approval_requested") return ["gate", "waiting"];
    if (kind === "approved" || kind === "declined") return ["gate", "active"];
    return ["guardian", "active"];
  }
  if (agent === "spidy") return kind === "replied" ? ["reply", "active"]
    : ["brain", kind === "model_error" || kind === "cancelled" || kind === "stopped" ? "blocked" : "active"];
  if (kind === "tool_failed" && (agent === "planner" || agent === "reader" || agent === "doer")) return [agent, "blocked"];
  if (agent === "planner" || agent === "reader" || agent === "doer") return [agent, "active"];
  return [null, "idle"];
}

export function graphState(steps: TraceStep[], finished: boolean) {
  const nodes: Partial<Record<NodeKey, NodeState>> = {};
  const lit = new Set<string>();
  let last: NodeKey | null = null;
  for (const s of steps) {
    const [key, state] = nodeFor(s);
    if (!key) continue;
    for (const k of Object.keys(nodes) as NodeKey[]) if (nodes[k] === "active") nodes[k] = "done";
    nodes[key] = state;
    if (last && last !== key) lit.add(`${last}-${key}`);
    last = key;
  }
  if (finished) for (const k of Object.keys(nodes) as NodeKey[]) if (nodes[k] === "active") nodes[k] = "done";
  return { nodes, lit };
}

export function WorkflowGraph({ steps, finished }: { steps: TraceStep[]; finished: boolean }) {
  const t = useTheme();
  const { nodes, lit } = graphState(steps, finished);
  const fill = (s: NodeState | undefined) =>
    s === "active" ? t.accent : s === "done" ? t.panel2 : s === "blocked" ? t.expired : s === "waiting" ? t.urgent : t.panel;
  const stroke = (s: NodeState | undefined) => (s && s !== "idle" ? (s === "done" ? t.ok : fill(s)) : t.line);
  const { width } = useWindowDimensions();
  const narrow = width < 760;
  const graph = (
    <View style={{ width: narrow ? 720 : "100%", aspectRatio: 900 / 250, direction: "ltr" }} accessibilityLabel="Agent workflow graph">
      <Svg width="100%" height="100%" viewBox="0 0 900 250">
        {EDGES.map(([a, b]) => {
          const A = NODES[a], B = NODES[b], mx = (A.x + B.x) / 2;
          const on = lit.has(`${a}-${b}`);
          return <Path key={`${a}-${b}`} d={`M${A.x} ${A.y} C ${mx} ${A.y}, ${mx} ${B.y}, ${B.x} ${B.y}`} stroke={on ? t.accent : t.line} strokeWidth={on ? 3 : 1.5} fill="none" />;
        })}
        {(Object.keys(NODES) as NodeKey[]).map((k) => {
          const n = NODES[k], s = nodes[k];
          const textColor = s === "active" ? t.onAccent : s === "blocked" || s === "waiting" ? t.bg : t.text;
          return (
            <G key={k}>
              <Rect x={n.x - 60} y={n.y - 26} width={120} height={52} rx={12} fill={fill(s)} stroke={stroke(s)} strokeWidth={2} />
              <SvgText x={n.x} y={n.y - 4} fontFamily={FONT} fontSize={14} fontWeight="700" fill={textColor} textAnchor="middle">{n.label}</SvgText>
              <SvgText x={n.x} y={n.y + 14} fontFamily={FONT} fontSize={11} fill={s && s !== "done" && s !== "idle" ? textColor : t.muted} textAnchor="middle">{n.sub}</SvgText>
            </G>
          );
        })}
      </Svg>
    </View>
  );
  // On phones the graph keeps a readable size and scrolls sideways.
  return narrow ? <ScrollView horizontal showsHorizontalScrollIndicator={false}>{graph}</ScrollView> : graph;
}
