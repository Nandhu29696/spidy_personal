import type { TraceStep } from "../lib";
import { useI18n } from "../i18n";
import React, { useState } from "react";
import { Pressable, View } from "react-native";

import { plainReply } from "../lib/reply";
import { T } from "./text";
import { agentColor, useTheme } from "./theme";

/** `inline` puts the agent, what it did and the time on one line, for a wide card. */
export function TraceTimeline({ steps, emptyText, inline }: { steps: TraceStep[]; emptyText?: string; inline?: boolean }) {
  const { t: tr } = useI18n();
  if (!steps.length) return <T size={14} muted>{emptyText ?? tr("ask.emptyTrace")}</T>;
  return (
    <View>
      {steps.map((s, i) => (
        <Step key={`${s.run_id}:${s.seq}`} step={s} inline={inline} last={i === steps.length - 1} />
      ))}
    </View>
  );
}

function Step({ step, last, inline }: { step: TraceStep; last: boolean; inline?: boolean }) {
  const t = useTheme();
  const { t: tr, tn } = useI18n();
  const [open, setOpen] = useState(false);
  const usage = (step.detail as any)?.usage;
  const meta = [step.duration_ms != null ? `${step.duration_ms} ms` : "", usage?.total_tokens ? `${usage.total_tokens} tok` : ""].filter(Boolean).join(" · ");
  const c = agentColor(t, step.agent);
  const hasDetail = step.detail && Object.keys(step.detail).length > 0;
  const bad = step.kind === "refused" || step.kind === "model_error" || step.kind === "approval_rejected"
    || (step.agent === "guardian" && step.kind === "rejected");
  // Not confirmed is a warning, not a block.
  const mark = bad ? t.expired : step.kind === "unverified" ? t.text : c;
  const agentName = tr(`agent.${step.agent}`);
  return (
    <Pressable onPress={() => hasDetail && setOpen(!open)} accessibilityRole={hasDetail ? "button" : undefined}
      aria-expanded={hasDetail ? open : undefined} style={{ flexDirection: "row", gap: 12 }}>
      <View style={{ alignItems: "center", width: 14 }}>
        <View style={{ width: 12, height: 12, borderRadius: 6, backgroundColor: mark, marginTop: 4 }} />
        {last ? null : <View style={{ flex: 1, width: 2, backgroundColor: t.line, marginTop: 2 }} />}
      </View>
      <View style={{ flex: 1, gap: 2, paddingBottom: last ? 0 : inline ? 8 : 12 }}>
        <View style={inline ? { flexDirection: "row", gap: 12, alignItems: "baseline" } : { gap: 2 }}>
        <T w={800} size={11} color={mark} label style={inline ? { width: 76 } : undefined}>{agentName.startsWith("agent.") ? step.agent : agentName}</T>
        {/* The whole answer is in the chat; here two lines of it are enough. */}
        {step.agent === "spidy" && step.kind === "replied"
          ? <T size={14} numberOfLines={inline ? 1 : 2} style={inline ? { flex: 1 } : undefined}>{plainReply(step.title).replace(/\s+/g, " ")}</T>
          : <T size={14} style={inline ? { flex: 1 } : undefined}>{stepTitle(step, tn, tr)}</T>}
        {meta ? <T mono size={11} muted>{meta}</T> : null}
        </View>
        {open ? (
          <T mono selectable size={11} muted style={{ backgroundColor: t.panel2, padding: 8, borderRadius: t.radiusInner, writingDirection: "ltr", textAlign: "left" }}>
            {JSON.stringify(step.detail, null, 2)}
          </T>
        ) : null}
      </View>
    </Pressable>
  );
}

/** A tool in plain words: "Family documents check", never "compliance_overview". */
export function toolName(tool: string, tr: (key: string) => string): string {
  const name = tr(`toolName.${tool}`);
  return name.startsWith("toolName.") ? tool.replace(/_/g, " ") : name;
}

const RESULT_GROUP: Record<string, string> = {
  lookup_unfinished: "unfinished", timeout: "unfinished", document_not_found: "not_found", membership_not_found: "not_found",
  research_unavailable: "unavailable", weather_unavailable: "unavailable", no_household: "unavailable", unknown_tool: "unavailable",
  missing_fields: "needs_more", missing_title: "needs_more", missing_start: "needs_more", missing_dates: "needs_more",
  invalid_date: "needs_more", invalid_due_at: "needs_more", invalid_amount: "needs_more", date_in_past: "needs_more",
  end_before_start: "needs_more", ambiguous_member: "needs_more", empty_question: "needs_more", empty_topic: "needs_more",
  empty_draft: "needs_more", no_items: "needs_more", placeholder_left: "needs_more",
  too_many_approvals: "too_many", too_many_tool_calls: "too_many",
};

/** What a tool reported besides "done", in the screen's language. A code without wording is "not done". */
function toolResult(code: string, tr: (key: string) => string): string {
  const said = tr(`trace.result.${RESULT_GROUP[code] ?? code}`);
  return said.startsWith("trace.") ? tr("trace.result.other") : said;
}

/** Steps whose wording the device owns; others keep the server's English title. */
export function stepTitle(step: TraceStep, tn: (key: string, n: number, vars?: Record<string, string | number>) => string,
  tr: (key: string, vars?: Record<string, string | number>) => string): string {
  const d = (step.detail ?? {}) as Record<string, unknown>;
  // ADR 0039: the common steps are worded on the device, so an Arabic screen
  // does not show the server's English, or the name of a tool.
  if (step.agent === "guardian" && step.kind === "allowed") return tr("trace.allowed");
  const tool = toolName(String(step.title).split(":")[0], tr);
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
  // "Approval needed: x", "Owner approved x on a signed device", "Owner declined x"
  const asked = /^(Approval needed:|Owner approved|Owner declined) ([a-z_]+)/.exec(String(step.title));
  if (step.agent === "guardian" && asked) {
    const tool = asked[2];
    const label = tr(`approval.tool.${tool}`);
    const key = asked[1] === "Owner approved" ? "trace.approved" : asked[1] === "Owner declined" ? "trace.declined" : "trace.approval";
    return tr(key, { label: label.startsWith("approval.") ? toolName(tool, tr) : label });
  }
  if (step.agent === "spidy" && step.kind === "thought") {
    return Array.isArray(d.tools) ? tr("trace.chose", { tools: [...new Set(d.tools.map((x) => toolName(String(x), tr)))].join(", ") }) : tr("trace.composed");
  }
  if (step.kind === "tool_result" && /^[a-z_]+: /.test(step.title)) {
    const found = step.title.slice(step.title.indexOf(": ") + 2);
    return found === "ok" ? tr("trace.toolOk", { tool }) : `${tool}: ${toolResult(found, tr)}`;
  }
  if (step.agent === "memory" && step.kind === "recalled" && typeof d.memories === "number") {
    return tn("privacy.memoryUsed", d.memories, { m: Number(d.relevant ?? 0) });
  }
  if (step.agent === "memory" && step.kind === "retrieved" && typeof d.records === "number") {
    return tn("trace.retrieved", d.records);  // ADR 0046: household records found for this message
  }
  if (step.agent === "guardian" && step.kind === "grounding" && d.pack_claim_removed) return tr("grounding.pack");
  if (step.agent === "guardian" && step.kind === "grounding" && typeof d.claims === "number") {
    const missing = Array.isArray(d.ungrounded) ? d.ungrounded.length : 0;
    if (d.nationality_removed) return tn("grounding.nationality", d.claims);
    if (d.removed) return tn("grounding.removed", d.claims, { m: Array.isArray(d.ungrounded) ? d.ungrounded.length : 1, place: tr("grounding.where.web") });
    if (d.corrected) return tn("grounding.corrected", d.claims);
    const place = tr(`grounding.where.${d.where === "web" || d.where === "both" ? d.where : "records"}`);
    return tn(missing ? "grounding.missing" : "grounding.all", d.claims, { m: missing, place });
  }
  return step.title;
}
