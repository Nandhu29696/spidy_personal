// P5 Personal finance: where the family's money went this month, budgets and
// subscriptions. SPIDY records and sums; it never pays or moves money (N1),
// and it never stores card numbers.
import React, { useState } from "react";
import { Pressable, View } from "react-native";

import { useI18n } from "../i18n";
import type { Expense, FinanceSummary, SpidyClient } from "../lib";
import { Button, Card, Chip, hoverTitle, Icon, IconName, Metric, Skeleton, Status, statusBlock, styles, T, tap, useTheme } from "../ui";
import { Empty, ErrorLine, Field, money, Popup, Row, Screen, thisMonth, todayIso, useLoad, useUndo, useWide } from "./kit";
import { Approvals, Desk } from "./Shell";

const CATEGORIES = ["groceries", "dining", "transport", "fuel", "utilities", "rent", "school", "health", "shopping", "subscriptions", "travel", "household", "other"];

function shiftMonth(period: string, by: number): string {
  const [y, m] = period.split("-").map(Number);
  const d = new Date(y, m - 1 + by, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function Bar({ value, max, color }: { value: number; max: number; color: string }) {
  const t = useTheme();
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  return (
    <View style={{ height: 8, backgroundColor: t.panel2 }}>
      <View style={{ width: `${pct}%`, height: 8, backgroundColor: color }} />
    </View>
  );
}

/** The month before or after, in its own box. */
function Arrow({ icon, label, onPress }: { icon: IconName; label: string; onPress: () => void }) {
  const t = useTheme();
  return (
    <Pressable ref={hoverTitle(label)} onPress={onPress} accessibilityRole="button" accessibilityLabel={label} style={tap(38)}>
      <View style={{ width: 38, height: 38, borderRadius: t.radiusControl, borderWidth: 1, borderColor: t.line, alignItems: "center", justifyContent: "center" }}>
        <Icon name={icon} size={20} color={t.text} />
      </View>
    </Pressable>
  );
}

export function MoneyScreen({ client, desk, deviceNote }: { client: SpidyClient; desk: Desk; deviceNote?: string }) {
  const t = useTheme();
  const { t: tr, date, rtl } = useI18n();
  const { wide } = useWide();
  const hid = desk.overview?.household?.id;
  const [period, setPeriod] = useState(thisMonth());
  const summary = useLoad(async () => (hid ? client.get<FinanceSummary>(`/households/${hid}/finance/summary?month=${period}`) : null),
    [client, hid, period, desk.changes]);
  const expenses = useLoad(async () => (hid ? client.get<Expense[]>(`/households/${hid}/expenses?month=${period}`) : []),
    [client, hid, period, desk.changes]);
  const reload = () => { summary.reload(); expenses.reload(); };
  const undo = useUndo(client, hid, reload);
  const [amount, setAmount] = useState("");
  const [category, setCategory] = useState("groceries");
  const [merchant, setMerchant] = useState("");
  const [day, setDay] = useState(todayIso());
  const [limit, setLimit] = useState("");
  const [open, setOpen] = useState<"spend" | "budget" | null>(null);
  const [allSpending, setAllSpending] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const s = summary.data;
  const max = Math.max(1, ...(s?.by_category ?? []).map((c) => Math.max(c.total, c.previous)));

  const addExpense = async () => {
    setBusy(true);
    setError(null);
    try {
      const made = await client.send<Expense>("POST", `/households/${hid}/expenses`, {
        amount: Number(amount), category, merchant: merchant.trim() || null, spent_on: day,
      });
      setAmount("");
      setMerchant("");
      setOpen(null);
      reload();
      undo(tr("money.added", { amount: money(made.amount), category: tr(`cat.${made.category}`) }), { collection: "expenses", id: made.id, action: "created" });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };
  const setBudget = async () => {
    setBusy(true);
    setError(null);
    try {
      await client.send("PUT", `/households/${hid}/budgets`, { period, category, limit_amount: Number(limit) });
      setLimit("");
      setOpen(null);
      reload();
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (e: Expense) => {
    await client.send("DELETE", `/households/${hid}/expenses/${e.id}`);
    reload();
    undo(tr("money.removed"), { collection: "expenses", id: e.id, action: "deleted" });
  };

  const change = s?.change_pct;
  const overview = (
    <Card title={tr("money.month")} right={
      <View style={styles.row}>
        <Arrow icon={rtl ? "chevron-right" : "chevron-left"} label={tr("money.prev")} onPress={() => setPeriod(shiftMonth(period, -1))} />
        <T w={600} size={15} style={{ minWidth: 70, textAlign: "center" }}>{date(`${period}-01`).split(" ").slice(-1)[0]} {period.slice(0, 4)}</T>
        <Arrow icon={rtl ? "chevron-left" : "chevron-right"} label={tr("money.next")} onPress={() => setPeriod(shiftMonth(period, 1))} />
      </View>}>
      <ErrorLine text={summary.error} />
      {s ? (
        <>
          <View style={[styles.wrap, { gap: 10, marginTop: 4 }]}>
            <Metric wide={1.2} value={money(s.total)} label={tr("money.spent")} />
            <Metric value={change == null ? "—" : `${change > 0 ? "+" : ""}${change}%`} label={tr("money.vsLast", { amount: money(s.previous_total) })} />
            <Metric value={money(s.subscriptions.monthly_total)} label={tr("money.subs", { n: s.subscriptions.count })} />
          </View>
          <T w={600} size={14} muted style={{ marginTop: 4 }}>{tr("money.byCategory")}</T>
          {!s.by_category.length ? <Empty icon="savings" text={tr("money.noSpend")} /> : null}
          <View style={{ marginTop: -10 }}>
          {s.by_category.map((c) => (
            <View key={c.category} style={{ gap: 8, paddingVertical: 11 }}>
              <View style={styles.row}>
                <T w={600} size={15} style={{ flex: 1 }}>{tr(`cat.${c.category}`)}</T>
                <T w={600} size={15}>{money(c.total)}</T>
                {c.change_pct != null ? (
                  <T w={500} size={13} muted style={{ minWidth: 66, textAlign: rtl ? "left" : "right" }}>{`${c.change_pct > 0 ? "▲" : "▼"} ${Math.abs(c.change_pct)}%`}</T>
                ) : <View style={{ minWidth: 66 }} />}
              </View>
              <Bar value={c.total} max={max} color={t.muted} />
            </View>
          ))}
          </View>
        </>
      ) : null}
    </Card>
  );

  const budgets = (
    <View testID="budgets">
    <Card title={tr("money.budgets")}
      right={<Button compact kind="ghost" label={tr("money.setBudget")} onPress={() => setOpen("budget")} />}>
      {s && !s.budgets.length ? <Empty icon="savings" text={tr("money.noBudgets")} /> : null}
      {(s?.budgets ?? []).map((b) => {
        const status = b.status === "over" ? "expired" : b.status === "near" ? "due" : "ok";
        return (
          <View key={b.id} style={{ gap: 6, paddingBottom: 12 }}>
            <View style={styles.row}>
              <T w={600} size={15} style={{ flex: 1 }}>{tr(`cat.${b.category}`)}</T>
              <Status status={status} label={tr(`money.budget.${b.status}`)} />
            </View>
            <Bar value={b.spent} max={b.limit} color={statusBlock(t, status)} />
            <T size={13} muted>{`${money(b.spent)} / ${money(b.limit)}`}</T>
          </View>
        );
      })}
    </Card>
    </View>
  );

  const categories = (
    <View style={styles.wrap}>
      {CATEGORIES.map((c) => <Chip key={c} label={tr(`cat.${c}`)} selected={category === c} onPress={() => setCategory(c)} />)}
    </View>
  );
  const close = () => { setOpen(null); setError(null); };
  const budgetForm = (
    <Popup title={tr("money.setBudget")} icon="tune" onClose={close}>
      {categories}
      <Field label={tr("money.limitFor", { category: tr(`cat.${category}`) })} value={limit} onChange={setLimit} ltr keyboard="decimal-pad" placeholder="0" />
      <Button icon="tune" label={tr("money.setBudget")} disabled={!(Number(limit) > 0)} busy={busy} onPress={setBudget} />
      <ErrorLine text={error} />
    </Popup>
  );

  const spendForm = (
    <Popup title={tr("money.add")} icon="add-card" onClose={close}>
      <View style={styles.wrap}>
        <Field label={tr("plan.amount")} value={amount} onChange={setAmount} ltr keyboard="decimal-pad" placeholder="0.00" />
        <Field label={tr("money.where")} value={merchant} onChange={setMerchant} placeholder={tr("money.whereHint")} />
        <Field label={tr("money.when")} value={day} onChange={setDay} ltr placeholder="YYYY-MM-DD" />
      </View>
      {categories}
      <Button icon="add" label={tr("money.record")} disabled={!(Number(amount) > 0)} busy={busy} onPress={addExpense} />
      <View style={[styles.row, { alignItems: "flex-start" }]}>
        <Icon name="credit-card-off" size={16} />
        <T size={12} muted style={{ flex: 1 }}>{tr("money.noCards")}</T>
      </View>
      <ErrorLine text={error} />
    </Popup>
  );

  const spending = expenses.data ?? [];
  const list = (
    <Card title={tr("money.expenses")}
      right={<Button small icon="add" label={tr("money.add")} onPress={() => setOpen("spend")} />}>
      <ErrorLine text={expenses.error} />
      {expenses.loading && !expenses.data ? <Skeleton shape="rows" count={4} /> : null}
      {!expenses.loading && !expenses.error && !(expenses.data ?? []).length ? <Empty icon="receipt-long" text={tr("money.noSpend")} /> : null}
      <View>
        {(allSpending ? spending : spending.slice(0, 4)).map((e) => (
          <Row key={e.id} title={e.merchant ?? tr(`cat.${e.category}`)}
            sub={`${tr(`cat.${e.category}`)} · ${date(e.spent_on)}${e.source === "synthetic" ? ` · ${tr("money.synthetic")}` : ""}`}
            trail={
              <View style={[styles.row, { gap: 14 }]}>
                <T w={600} size={15}>{money(e.amount)}</T>
                <Pressable ref={hoverTitle(tr("money.remove"))} onPress={() => remove(e)} accessibilityRole="button" accessibilityLabel={tr("money.remove")} hitSlop={6} style={tap(19)}>
                  <Icon name="close" size={19} color={t.muted} />
                </Pressable>
              </View>
            } />
        ))}
      </View>
      {spending.length > 4 ? (
        <View style={{ borderTopWidth: 1, borderTopColor: t.line, paddingTop: 14, marginTop: -12 }}>
          <Button compact kind="ghost" label={tr(allSpending ? "more.showLess" : "more.showAll")} onPress={() => setAllSpending(!allSpending)} />
        </View>
      ) : null}
    </Card>
  );

  return (
    <Screen title={tr("money.title")} subtitle={tr("money.subtitle")}>
      <Approvals desk={desk} deviceNote={deviceNote} />
      {!hid ? <Empty icon="family-restroom" text={tr("family.empty")} /> : wide ? (
        <View style={{ flexDirection: "row", gap: 16, alignItems: "flex-start" }}>
          <View style={{ flex: 1.2, gap: 16 }}>{overview}</View>
          <View style={{ flex: 1, gap: 16 }}>{budgets}{list}</View>
        </View>
      ) : (
        <>
          {overview}
          {budgets}
          {list}
        </>
      )}
      {open === "spend" ? spendForm : open === "budget" ? budgetForm : null}
    </Screen>
  );
}
