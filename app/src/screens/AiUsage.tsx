// "AI use this month" (§19.22 "usage this period"; §21.3; ADR 0030): AI
// actions against the monthly allowance, what they were, the model cost so
// far at list prices, and when it renews. Owner only, like the rest of billing.
import React from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import type { AiUsage as Usage, SpidyClient } from "../lib";
import { DEMO } from "../lib/limits";
import { Card, T, useTheme } from "../ui";
import { ErrorLine, useLoad } from "./kit";

function usd(value: string): string {
  const n = Number(value);
  if (!Number.isFinite(n)) return value;
  return n > 0 && n < 0.01 ? "< 0.01" : n.toFixed(2);
}

export function AiUsage({ client, changes }: { client: SpidyClient; changes: number }) {
  const t = useTheme();
  const { t: tr, date } = useI18n();
  const usage = useLoad(() => client.usage(), [client, changes]);
  const u: Usage | null = usage.data;
  if (!u && !usage.error) return null;
  const limit = u?.limits.ai_actions ?? null;
  const share = u && limit ? Math.min(1, u.ai_actions / limit) : 0;
  const bar = u?.exhausted ? t.expired : share >= 0.8 ? t.due : t.accent;
  return (
    <Card title={tr("usage.title")} icon="insights">
      {usage.error ? <ErrorLine text={usage.error} /> : null}
      {u ? (
        <View style={{ gap: 8 }}>
          <T w={700} size={17}>
            {limit ? tr("usage.actions", { used: u.ai_actions, limit }) : tr("usage.actionsNoLimit", { used: u.ai_actions })}
          </T>
          {limit ? (
            <View role="progressbar" aria-label={tr("usage.title")}
              aria-valuemin={0} aria-valuemax={limit} aria-valuenow={Math.min(u.ai_actions, limit)}
              style={{ height: 8, borderRadius: 4, backgroundColor: t.panel2, overflow: "hidden" }}>
              <View style={{ width: `${Math.round(share * 100)}%`, height: 8, borderRadius: 4, backgroundColor: bar }} />
            </View>
          ) : null}
          <T size={14} muted>{tr("usage.split", { turns: u.agent_turns, reads: u.document_reads })}</T>
          <T size={14} muted>
            {u.limits.cost_usd ? tr("usage.cost", { cost: usd(u.cost_usd), budget: usd(u.limits.cost_usd) })
              : tr("usage.costNoLimit", { cost: usd(u.cost_usd) })}
          </T>
          <T size={14} muted>{DEMO ? tr("usage.renewsDemo") : tr("usage.renews", { date: date(u.period.renews_on, false) })}</T>
          {u.exhausted ? <T size={14} color={t.expired}>{tr(DEMO ? "usage.reachedDemo" : "usage.reached")}</T> : null}
          <T size={12} muted>{tr("usage.note")}</T>
        </View>
      ) : null}
    </Card>
  );
}
