import type { TraceStep } from "../lib";
import React, { useState } from "react";
import { Pressable, Text, View } from "react-native";

import { agentColor, useTheme } from "./theme";

const AGENT_NAMES: Record<string, string> = { spidy: "brain" };

export function TraceTimeline({ steps, emptyText }: { steps: TraceStep[]; emptyText?: string }) {
  const t = useTheme();
  if (!steps.length) return <Text style={{ color: t.muted }}>{emptyText ?? "Each step SPIDY takes appears here, live."}</Text>;
  return (
    <View style={{ gap: 2 }}>
      {steps.map((s) => (
        <Step key={`${s.run_id}:${s.seq}`} step={s} />
      ))}
    </View>
  );
}

function Step({ step }: { step: TraceStep }) {
  const t = useTheme();
  const [open, setOpen] = useState(false);
  const usage = (step.detail as any)?.usage;
  const meta = [step.duration_ms != null ? `${step.duration_ms} ms` : "", usage?.total_tokens ? `${usage.total_tokens} tok` : ""].filter(Boolean).join(" · ");
  const c = agentColor(t, step.agent);
  const hasDetail = step.detail && Object.keys(step.detail).length > 0;
  const bad = step.kind === "refused" || step.kind === "model_error" || step.kind === "approval_rejected";
  return (
    <Pressable onPress={() => hasDetail && setOpen(!open)} style={{ flexDirection: "row", gap: 10, paddingVertical: 6 }}>
      <View style={{ alignItems: "center", width: 14 }}>
        <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: bad ? t.expired : c, marginTop: 4 }} />
        <View style={{ flex: 1, width: 2, backgroundColor: t.line, marginTop: 2 }} />
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={{ color: t.text, fontSize: 14 }}>
          <Text style={{ color: c, fontWeight: "800", textTransform: "uppercase", fontSize: 11, letterSpacing: 1 }}>{AGENT_NAMES[step.agent] ?? step.agent}  </Text>
          {step.title}
        </Text>
        {meta ? <Text style={{ color: t.muted, fontSize: 11 }}>{meta}</Text> : null}
        {open ? (
          <Text selectable style={{ color: t.muted, fontSize: 11, fontFamily: "monospace", backgroundColor: t.panel2, padding: 8, borderRadius: 8 }}>
            {JSON.stringify(step.detail, null, 2)}
          </Text>
        ) : null}
      </View>
    </Pressable>
  );
}
