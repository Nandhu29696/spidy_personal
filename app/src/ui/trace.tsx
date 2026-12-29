import type { TraceStep } from "../lib";
import { useI18n } from "../i18n";
import React, { useState } from "react";
import { Pressable, View } from "react-native";

import { plainReply } from "../lib/reply";
import { T } from "./text";
import { agentColor, useTheme } from "./theme";

export function TraceTimeline({ steps, emptyText }: { steps: TraceStep[]; emptyText?: string }) {
  const { t: tr } = useI18n();
  if (!steps.length) return <T size={14} muted>{emptyText ?? tr("ask.emptyTrace")}</T>;
  return (
    <View>
      {steps.map((s, i) => (
        <Step key={`${s.run_id}:${s.seq}`} step={s} last={i === steps.length - 1} />
      ))}
    </View>
  );
}

function Step({ step, last }: { step: TraceStep; last: boolean }) {
  const t = useTheme();
  const { t: tr, tn } = useI18n();
  const [open, setOpen] = useState(false);
  const usage = (step.detail as any)?.usage;
  const meta = [step.duration_ms != null ? `${step.duration_ms} ms` : "", usage?.total_tokens ? `${usage.total_tokens} tok` : ""].filter(Boolean).join(" · ");
  const c = agentColor(t, step.agent);
  const hasDetail = step.detail && Object.keys(step.detail).length > 0;
  const bad = step.kind === "refused" || step.kind === "model_error" || step.kind === "approval_rejected";
  const agentName = tr(`agent.${step.agent}`);
  return (
    <Pressable onPress={() => hasDetail && setOpen(!open)} accessibilityRole={hasDetail ? "button" : undefined}
      aria-expanded={hasDetail ? open : undefined} style={{ flexDirection: "row", gap: 12 }}>
      <View style={{ alignItems: "center", width: 14 }}>
        <View style={{ width: 12, height: 12, borderRadius: 6, backgroundColor: bad ? t.expired : c, marginTop: 5 }} />
        {last ? null : <View style={{ flex: 1, width: 2, backgroundColor: t.line, marginTop: 2 }} />}
      </View>
      <View style={{ flex: 1, gap: 2, paddingBottom: last ? 0 : 12 }}>
        <T w={800} size={11} color={bad ? t.expired : c} label>{agentName.startsWith("agent.") ? step.agent : agentName}</T>
        {/* The whole answer is in the chat; here two lines of it are enough. */}
        {step.agent === "spidy" && step.kind === "replied"
          ? <T size={14} numberOfLines={2}>{plainReply(step.title).replace(/\s+/g, " ")}</T>
          : <T size={14}>{stepTitle(step, tn, tr)}</T>}
        {meta ? <T mono size={11} muted>{meta}</T> : null}
        {open ? (
          <T mono selectable size={11} muted style={{ backgroundColor: t.panel2, padding: 8, borderRadius: 10, writingDirection: "ltr", textAlign: "left" }}>
            {JSON.stringify(step.detail, null, 2)}
          </T>
        ) : null}
      </View>
    </Pressable>
  );
}

/** Steps whose wording the device owns; others keep the server's English title. */
function stepTitle(step: TraceStep, tn: (key: string, n: number, vars?: Record<string, string | number>) => string,
  tr: (key: string, vars?: Record<string, string | number>) => string): string {
  const d = (step.detail ?? {}) as Record<string, unknown>;
  // ADR 0039: the common steps are worded on the device, so an Arabic screen
  // does not show the server's English. Tool ids stay as they are.
  if (step.agent === "guardian" && step.kind === "allowed") return tr("trace.allowed");
  const tool = String(step.title).split(":")[0];
  if (step.agent === "reader" && step.kind === "attached") return tr("trace.attached", { n: Array.isArray(d.types) ? d.types.length : 1 });
  if (step.kind === "tool_failed") return tr("trace.toolFailed", { tool });
  if (step.kind === "retrying") return tr("trace.retrying", { tool });
  if (step.kind === "reused") return tr("trace.reused", { tool });
  if (step.agent === "spidy" && step.kind === "cancelled") return tr("trace.cancelled");
  if (step.agent === "spidy" && step.kind === "stopped") return tr("trace.tooLong");
  if (step.kind === "cancel_requested") return tr("trace.stopPressed");
  if (step.agent === "guardian" && step.kind === "verified") return tr("trace.verified");
  if (step.agent === "guardian" && step.kind === "unverified") return tr("trace.unverified");
  if (step.agent === "guardian" && step.kind === "not_checked") return tr("trace.notChecked");
  if (step.agent === "guardian" && step.kind === "refused" && typeof d.category === "string") {
    const label = tr(`trace.category.${d.category}`);
    return tr("trace.refused", { category: label.startsWith("trace.") ? d.category : label });
  }
  if (step.agent === "guardian" && step.kind === "approval_requested") {
    const tool = String(step.title).replace(/^Approval needed: /, "");
    const label = tr(`approval.tool.${tool}`);
    return tr("trace.approval", { tool, label: label.startsWith("approval.") ? tool : label });
  }
  if (step.agent === "spidy" && step.kind === "thought") {
    return Array.isArray(d.tools) ? tr("trace.chose", { tools: d.tools.join(", ") }) : tr("trace.composed");
  }
  if (step.kind === "tool_result" && /^[a-z_]+: ok$/.test(step.title)) {
    return tr("trace.toolOk", { tool: step.title.slice(0, -4) });
  }
  if (step.agent === "memory" && step.kind === "recalled" && typeof d.memories === "number") {
    return tn("privacy.memoryUsed", d.memories, { m: Number(d.relevant ?? 0) });
  }
  if (step.agent === "memory" && step.kind === "retrieved" && typeof d.records === "number") {
    return tn("trace.retrieved", d.records);  // ADR 0046: household records found for this message
  }
  if (step.agent === "guardian" && step.kind === "grounding" && typeof d.claims === "number") {
    const missing = Array.isArray(d.ungrounded) ? d.ungrounded.length : 0;
    return tn(missing ? "grounding.missing" : "grounding.all", d.claims, { m: missing });
  }
  return step.title;
}
