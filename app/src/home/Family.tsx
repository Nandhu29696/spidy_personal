import type { EmployeeOverview } from "../lib";
import { Body, Button, statusColor, styles, useTheme } from "../ui";
import React from "react";
import { Text, View } from "react-native";

export const DOC_ICON: Record<string, string> = {
  passport: "🛂", residence_visa: "📄", emirates_id: "🆔", health_insurance: "🩺", driving_licence: "🚗",
  vehicle_insurance: "🛡️", vehicle_registration: "🚘", tenancy_contract: "🏠",
};

function when(days: number): string {
  if (days < 0) return `expired ${-days} day${days === -1 ? "" : "s"} ago`;
  if (days === 0) return "expires today";
  if (days < 60) return `expires in ${days} day${days === 1 ? "" : "s"}`;
  if (days < 730) return `expires in ${Math.round(days / 30)} months`;
  return `valid for ${Math.round(days / 365)} years`;
}

/** The family document wallet: each person, who sponsors their visa, every
 * document with a plain-language status, and SPIDY's next step. */
export function FamilyWallet({ people, onPlan, onPrepare }: {
  people: EmployeeOverview[]; onPlan: (name: string) => void; onPrepare: (name: string) => void;
}) {
  const t = useTheme();
  if (!people.length) return <Body muted>No family members yet. Load the demo family to try SPIDY.</Body>;
  const byId = Object.fromEntries(people.map((p) => [p.id, p]));
  const order = ["self", "spouse", "child", "parent", "other"];
  const sorted = people.slice().sort((a, b) => order.indexOf(String(a.relationship ?? "other")) - order.indexOf(String(b.relationship ?? "other")));
  return (
    <View style={{ gap: 12 }}>
      {sorted.map((p) => {
        const sponsor = p.sponsor_id ? byId[String(p.sponsor_id)] : null;
        const steps = p.steps ?? [];
        const next = steps[0];
        const first = p.employee.split(" ")[0];
        return (
          <View key={p.id} style={{ backgroundColor: t.panel, borderRadius: t.radius, borderWidth: 1, borderColor: t.line, padding: 16, gap: 10 }}>
            <View style={styles.row}>
              <View style={{ width: 46, height: 46, borderRadius: 23, backgroundColor: statusColor(t, p.severity), alignItems: "center", justifyContent: "center" }}>
                <Text style={{ color: "#fff", fontSize: 20, fontWeight: "900" }}>{first[0]}</Text>
              </View>
              <View style={{ flex: 1 }}>
                <Text style={{ color: t.text, fontSize: 19, fontWeight: "800" }}>{p.employee}</Text>
                <Text style={{ color: t.muted, fontSize: 14 }}>
                  {p.role ?? ""}{sponsor ? ` · visa sponsored by ${sponsor.employee.split(" ")[0]}` : ""}
                </Text>
              </View>
            </View>
            <View style={{ gap: 6 }}>
              {p.documents.map((d) => (
                <View key={d.doc_type} style={[styles.row, { gap: 10 }]}>
                  <Text style={{ fontSize: 18, width: 26 }}>{DOC_ICON[d.doc_type] ?? "📄"}</Text>
                  <Text style={{ color: t.text, fontSize: 16, flex: 1 }}>{d.label[0].toUpperCase() + d.label.slice(1)}</Text>
                  <View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: statusColor(t, d.status) }} />
                  <Text style={{ color: d.status === "ok" ? t.muted : statusColor(t, d.status), fontSize: 14, fontWeight: d.status === "ok" ? "400" : "700" }}>{when(d.days_left)}</Text>
                </View>
              ))}
            </View>
            {next ? (
              <View style={{ backgroundColor: t.panel2, borderRadius: 12, padding: 12, gap: 4 }}>
                <Text style={{ color: t.text, fontSize: 15, fontWeight: "800" }}>
                  Next: {next.action} · start by {next.start_by}
                </Text>
                <Text style={{ color: t.muted, fontSize: 14 }}>{next.reason}</Text>
                {steps.length > 1 ? <Text style={{ color: t.muted, fontSize: 13 }}>+ {steps.length - 1} more step{steps.length > 2 ? "s" : ""} in order</Text> : null}
              </View>
            ) : (
              <Text style={{ color: t.ok, fontSize: 15, fontWeight: "700" }}>All good. Nothing to renew.</Text>
            )}
            <View style={styles.wrap}>
              <Button small kind="ghost" label="Why this order?" onPress={() => onPlan(p.employee)} />
              {next ? <Button small label={`Prepare ${first}'s renewals`} onPress={() => onPrepare(p.employee)} /> : null}
            </View>
          </View>
        );
      })}
    </View>
  );
}
