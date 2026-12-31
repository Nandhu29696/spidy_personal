// P3 Daily life and P6 family: tasks, notes, chores and school items; bill
// and subscription reminders; the shared shopping list; the family calendar.
// Own items are L1 (saved at once, 24-hour Undo). Items for another family
// member, or on the shared list, are L2: one tap to confirm first.
import React, { useState } from "react";
import { Pressable, View } from "react-native";

import { useI18n } from "../i18n";
import type { CalendarItem, FamilyMember, HouseholdTask, ShoppingListT, SpidyClient } from "../lib";
import { Button, Card, Chip, hoverTitle, Icon, IconName, Skeleton, styles, T, Tag, tap, useTheme } from "../ui";
import { ConfirmInline, Empty, ErrorLine, Field, money, Pager, Popup, Row, Screen, Segments, todayIso, useLoad, usePaged, useUndo, useWide } from "./kit";
import { Approvals, Desk } from "./Shell";

/** Rows per page, so a list and its form fit on one screen. */
const PAGE = 6;
type Seg = "tasks" | "bills" | "shopping" | "calendar";
const TASK_KINDS = ["task", "chore", "school", "note", "birthday", "routine"];
const KIND_ICON: Record<string, IconName> = {
  task: "task-alt", chore: "cleaning-services", school: "school", note: "sticky-note-2", birthday: "cake", routine: "repeat",
  bill: "receipt-long", subscription: "autorenew", event: "event", renewal: "badge",
};

function useMembers(client: SpidyClient, hid: string | undefined) {
  return useLoad(async () => (hid ? client.get<FamilyMember[]>(`/households/${hid}/members`) : []), [client, hid]);
}

function Check({ done, onPress, label }: { done: boolean; onPress: () => void; label: string }) {
  const t = useTheme();
  return (
    <Pressable onPress={onPress} accessibilityRole="checkbox" aria-checked={done} accessibilityLabel={label} hitSlop={6}
      style={tap(24)}>
      <View style={{ width: 24, height: 24, borderRadius: 6, borderWidth: 2, borderColor: done ? t.ok : t.lineStrong, backgroundColor: done ? t.ok : "transparent", alignItems: "center", justifyContent: "center" }}>
        {done ? <Icon name="check" size={17} color={t.onAccent} /> : null}
      </View>
    </Pressable>
  );
}

/** The time of day, when one was given (09:00 is what a date alone gets). The date itself heads the group. */
function dueTime(iso: string | null): string | null {
  const at = iso?.slice(11, 16);
  return at && at !== "09:00" ? at : null;
}

/** One date with everything on it: the date once, at the start of the line, or above it on a phone. */
function Day({ title, children }: { title: string; children: React.ReactNode }) {
  const t = useTheme();
  const { narrow } = useWide();
  return (
    <View testID="day" style={{ flexDirection: narrow ? "column" : "row", borderTopWidth: 1, borderTopColor: t.line, paddingTop: narrow ? 10 : 6, paddingBottom: narrow ? 2 : 6 }}>
      <T w={700} size={narrow ? 13.5 : 15} muted={narrow} accessibilityRole="header" style={narrow ? undefined : { width: 130, paddingTop: 16 }}>{title}</T>
      <View style={narrow ? undefined : { flex: 1, minWidth: 0 }}>{children}</View>
    </View>
  );
}

/** Items in their own order, one group for each date; those without a date last. */
function byDay<X>(items: X[], at: (x: X) => string | null): { day: string | null; items: X[] }[] {
  const days = Array.from(new Set(items.map((x) => at(x)?.slice(0, 10) ?? null)));
  return days.map((day) => ({ day, items: items.filter((x) => (at(x)?.slice(0, 10) ?? null) === day) }));
}

// ---------------------------------------------------------------- tasks and bills

/** What the role allows in the open household (desk.can; §10.7, ADR 0033). */
type Can = (permission: string) => boolean;

function TaskList({ client, hid, kinds, members, changes, bills, can }: {
  client: SpidyClient; hid: string; kinds: string[]; members: FamilyMember[]; changes: number; bills?: boolean; can: Can;
}) {
  const t = useTheme();
  const { narrow } = useWide();
  const { t: tr, date } = useI18n();
  const tasks = useLoad(() => client.get<HouseholdTask[]>(`/households/${hid}/tasks?kind=${kinds.join(",")}`), [client, hid, kinds.join(), changes]);
  const undo = useUndo(client, hid, tasks.reload);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState(kinds[0]);
  const [due, setDue] = useState(bills ? todayIso(7) : "");
  const [amount, setAmount] = useState("");
  const [recurrence, setRecurrence] = useState(bills ? "monthly" : "none");
  const [who, setWho] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const self = members.find((m) => m.relationship === "self");
  const forOther = !!who && who !== self?.id;

  const add = async () => {
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, unknown> = { title: title.trim(), kind, recurrence };
      if (due) body.due_at = `${due}T09:00:00+04:00`;
      if (amount) body.amount = Number(amount);
      if (who) body.member_id = who;
      const made = await client.send<HouseholdTask>("POST", `/households/${hid}/tasks`, body);
      setTitle("");
      setAmount("");
      setConfirming(false);
      setAdding(false);
      tasks.reload();
      undo(tr("plan.added", { title: made.title }), { collection: "tasks", id: made.id, action: "created" });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };

  const toggle = async (task: HouseholdTask) => {
    const next = task.status === "open" ? "done" : "open";
    await client.send("PATCH", `/households/${hid}/tasks/${task.id}`, { status: next });
    tasks.reload();
  };

  const remove = async (task: HouseholdTask) => {
    await client.send("DELETE", `/households/${hid}/tasks/${task.id}`);
    tasks.reload();
    undo(tr("plan.removed", { title: task.title }), { collection: "tasks", id: task.id, action: "deleted" });
  };

  const loaded = tasks.data ?? [];
  const rows = [...loaded.filter((x) => x.due_at), ...loaded.filter((x) => !x.due_at)];
  const total = rows.reduce((s, x) => s + (x.amount ?? 0), 0);
  const paged = usePaged(rows, PAGE, [kinds.join()]);
  return (
    <>
      <Card title={bills ? tr("plan.billsTitle") : tr("plan.tasksTitle")}
        right={
          <View style={[styles.row, { gap: 12 }]}>
            {bills && rows.length ? <T w={700} size={13} muted>{money(total)}</T> : null}
            {can("tasks.write") && !(bills && narrow) ? <Button small icon="add" label={bills ? tr("plan.addBill") : tr("plan.addTask")} onPress={() => setAdding(true)} /> : null}
          </View>}>
        {bills ? <T size={13} muted>{tr("plan.billsNote")}</T> : null}
        {/* On a phone the long label does not fit beside the title. */}
        {bills && narrow && can("tasks.write") ? <Button small block icon="add" label={tr("plan.addBill")} onPress={() => setAdding(true)} /> : null}
        <ErrorLine text={tasks.error} />
        {tasks.loading && !tasks.data ? <Skeleton shape="rows" count={4} /> : null}
        {!tasks.loading && !tasks.error && !rows.length ? <Empty icon="inbox" text={tr("plan.none")} /> : null}
        <View>
          {byDay(paged.items, (x) => x.due_at).map((g) => (
            <Day key={g.day ?? "none"} title={g.day ? date(g.day, true) : tr("plan.noDate")}>
          {g.items.map((x, k) => (
            <Row key={x.id} first={k === 0} near
              lead={bills ? <Icon name={KIND_ICON[x.kind] ?? "task-alt"} size={22} color={t.muted} />
                : <Check done={x.status === "done"} onPress={() => toggle(x)} label={tr("plan.markDone", { title: x.title })} />}
              title={x.title}
              sub={[tr(`kind.${x.kind}`), x.member ? x.member.split(" ")[0] : null, dueTime(x.due_at),
                    x.recurrence !== "none" ? tr(`plan.every.${x.recurrence}`) : null].filter(Boolean).join(" · ")}
              trail={
                <View style={[styles.row, { gap: 14 }]}>
                  {x.amount ? <T w={600} size={15}>{money(x.amount)}</T> : null}
                  {x.visibility === "household" ? <Icon name="group" size={17} color={t.muted} /> : null}
                  {can("tasks.write") ? (
                    <Pressable ref={hoverTitle(tr("plan.remove", { title: x.title }))} onPress={() => remove(x)} accessibilityRole="button" accessibilityLabel={tr("plan.remove", { title: x.title })} hitSlop={6} style={tap(19)}>
                      <Icon name="close" size={19} color={t.muted} />
                    </Pressable>
                  ) : null}
                </View>
              } />
          ))}
            </Day>
          ))}
        </View>
        <Pager paged={paged} />
      </Card>
      {adding ? <Popup title={bills ? tr("plan.addBill") : tr("plan.addTask")} icon="add-task" onClose={() => { setAdding(false); setConfirming(false); }}>
        <Field label={tr("plan.what")} value={title} onChange={setTitle} placeholder={bills ? tr("plan.billHint") : tr("plan.taskHint")} />
        <View style={styles.wrap}>
          {kinds.map((k) => <Chip key={k} label={tr(`kind.${k}`)} selected={kind === k} onPress={() => setKind(k)} />)}
        </View>
        <View style={styles.wrap}>
          <Field label={tr("plan.due")} value={due} onChange={setDue} ltr placeholder="YYYY-MM-DD" />
          {bills ? <Field label={tr("plan.amount")} value={amount} onChange={setAmount} ltr keyboard="decimal-pad" placeholder="0.00" /> : null}
        </View>
        {bills ? (
          <View style={styles.wrap}>
            {["none", "monthly", "yearly"].map((r) => <Chip key={r} label={tr(`plan.every.${r}`)} selected={recurrence === r} onPress={() => setRecurrence(r)} />)}
          </View>
        ) : (
          <View style={styles.wrap}>
            <Chip label={tr("plan.forMe")} selected={!who || who === self?.id} onPress={() => setWho(null)} />
            {members.filter((m) => m.relationship !== "self").map((m) => (
              <Chip key={m.id} label={m.full_name.split(" ")[0]} selected={who === m.id} onPress={() => setWho(m.id)} />
            ))}
          </View>
        )}
        {confirming ? (
          <ConfirmInline busy={busy} onConfirm={add} onCancel={() => setConfirming(false)}
            text={tr("plan.confirmShared", { name: members.find((m) => m.id === who)?.full_name.split(" ")[0] ?? "" })} />
        ) : (
          <Button icon="add" label={tr("plan.add")} disabled={!title.trim()} busy={busy}
            onPress={() => (forOther ? setConfirming(true) : add())} />
        )}
        <T size={12} muted>{forOther ? tr("plan.levelL2") : tr("plan.levelL1")}</T>
        <ErrorLine text={error} />
      </Popup> : null}
    </>
  );
}

// ---------------------------------------------------------------- shopping

function Shopping({ client, hid, changes, can }: { client: SpidyClient; hid: string; changes: number; can: Can }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const lists = useLoad(() => client.get<ShoppingListT[]>(`/households/${hid}/shopping-lists`), [client, hid, changes]);
  const undo = useUndo(client, hid, lists.reload);
  const [text, setText] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const list = lists.data?.[0];
  const paged = usePaged(list?.items ?? [], 8);
  const items = text.split(",").map((s) => s.trim()).filter(Boolean);

  const add = async () => {
    if (!list) return;
    setBusy(true);
    setError(null);
    try {
      await client.send("POST", `/households/${hid}/shopping-lists/${list.id}/items`, { items: items.map((title) => ({ title })) });
      setText("");
      setConfirming(false);
      lists.reload();
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };
  const toggle = async (id: string, done: boolean) => {
    await client.send("PATCH", `/households/${hid}/shopping-items/${id}`, { done: !done });
    lists.reload();
  };
  const remove = async (id: string, title: string) => {
    await client.send("DELETE", `/households/${hid}/shopping-items/${id}`);
    lists.reload();
    undo(tr("plan.removed", { title }), { collection: "shopping_items", id, action: "deleted" });
  };

  return (
    <Card title={list?.name ?? tr("plan.shoppingTitle")}
      right={list ? <Tag label={tr("plan.sharedList")} color={t.muted} icon="group" /> : undefined}>
      <ErrorLine text={lists.error ?? error} />
      {lists.loading && !lists.data ? <Skeleton shape="rows" count={4} /> : null}
      {!lists.loading && !lists.error && !list ? <Empty icon="shopping-cart" text={tr("plan.noList")} /> : null}
      <View>
        {paged.items.map((i, k) => (
          <Row key={i.id} near lead={<Check done={i.done} onPress={() => toggle(i.id, i.done)} label={tr("plan.markDone", { title: i.title })} />}
            title={i.title} sub={i.quantity ?? undefined}
            trail={can("shopping.write") ? (
              <Pressable ref={hoverTitle(tr("plan.remove", { title: i.title }))} onPress={() => remove(i.id, i.title)} accessibilityRole="button" accessibilityLabel={tr("plan.remove", { title: i.title })} hitSlop={6} style={tap(19)}>
                <Icon name="close" size={19} color={t.muted} />
              </Pressable>
            ) : undefined} />
        ))}
      </View>
      <Pager paged={paged} />
      {list && can("shopping.write") ? (
        <>
          <Field label={tr("plan.addItems")} value={text} onChange={setText} placeholder={tr("plan.itemsHint")} onSubmit={() => items.length && setConfirming(true)} />
          {confirming ? (
            <ConfirmInline busy={busy} onConfirm={add} onCancel={() => setConfirming(false)}
              text={tr("plan.confirmList", { items: items.join(", "), list: list.name })} />
          ) : (
            <Button icon="add-shopping-cart" label={tr("plan.add")} disabled={!items.length} onPress={() => setConfirming(true)} />
          )}
          <T size={12} muted>{tr("plan.listNote")}</T>
        </>
      ) : null}
    </Card>
  );
}

// ---------------------------------------------------------------- calendar

function Calendar({ client, hid, members, changes, can }: { client: SpidyClient; hid: string; members: FamilyMember[]; changes: number; can: Can }) {
  const t = useTheme();
  const { t: tr, date } = useI18n();
  const cal = useLoad(() => client.get<{ items: CalendarItem[] }>(`/households/${hid}/calendar`), [client, hid, changes]);
  const undo = useUndo(client, hid, cal.reload);
  const [title, setTitle] = useState("");
  const [day, setDay] = useState(todayIso(1));
  const [time, setTime] = useState("10:00");
  const [who, setWho] = useState<string[]>([]);
  const [adding, setAdding] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const items = cal.data?.items ?? [];
  const paged = usePaged(items, PAGE);

  const add = async () => {
    setBusy(true);
    setError(null);
    try {
      const made = await client.send<{ id: string; title: string }>("POST", `/households/${hid}/calendar/events`, {
        title: title.trim(), starts_at: `${day}T${time}:00+04:00`, member_ids: who,
      });
      setTitle("");
      setConfirming(false);
      setAdding(false);
      cal.reload();
      undo(tr("plan.added", { title: made.title }), { collection: "events", id: made.id, action: "created" });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Card title={tr("plan.calendarTitle")}
        right={can("calendar.write") ? <Button small icon="add" label={tr("plan.addEvent")} onPress={() => setAdding(true)} /> : undefined}>
        <T size={13} muted>{tr("plan.calendarNote")}</T>
        <ErrorLine text={cal.error} />
        {cal.loading && !cal.data ? <Skeleton shape="lines" count={5} /> : null}
        {!cal.loading && !cal.error && !items.length ? <Empty icon="event-available" text={tr("plan.noEvents")} /> : null}
        <View>
        {byDay(paged.items, (i) => i.at).map((g) => (
          <Day key={g.day} title={date(g.day!, true)}>
            {g.items.map((i, k) => (
              <Row key={i.id} first={k === 0} near
                lead={<Icon name={KIND_ICON[i.type] ?? "event"} size={21} color={i.type === "renewal" ? t.due : t.muted} />}
                title={i.title}
                sub={[tr(`kind.${i.type}`), i.at.length > 10 ? i.at.slice(11, 16) : null, i.members.map((m) => m.split(" ")[0]).join(", ") || null,
                      i.location ?? null].filter(Boolean).join(" · ")}
                trail={i.amount ? <T w={600} size={15}>{money(i.amount)}</T> : undefined} />
            ))}
          </Day>
        ))}
        </View>
        <Pager paged={paged} />
      </Card>
      {adding ? <Popup title={tr("plan.addEvent")} icon="event" onClose={() => { setAdding(false); setConfirming(false); }}>
        <Field label={tr("plan.what")} value={title} onChange={setTitle} placeholder={tr("plan.eventHint")} />
        <View style={styles.wrap}>
          <Field label={tr("plan.day")} value={day} onChange={setDay} ltr placeholder="YYYY-MM-DD" />
          <Field label={tr("plan.time")} value={time} onChange={setTime} ltr placeholder="HH:MM" />
        </View>
        <View style={styles.wrap}>
          {members.map((m) => (
            <Chip key={m.id} label={m.full_name.split(" ")[0]} selected={who.includes(m.id)}
              onPress={() => setWho(who.includes(m.id) ? who.filter((x) => x !== m.id) : [...who, m.id])} />
          ))}
        </View>
        {confirming ? (
          <ConfirmInline busy={busy} onConfirm={add} onCancel={() => setConfirming(false)} text={tr("plan.confirmEvent")} />
        ) : (
          <Button icon="add" label={tr("plan.add")} disabled={!title.trim()} busy={busy} onPress={() => (who.length ? setConfirming(true) : add())} />
        )}
        <ErrorLine text={error} />
      </Popup> : null}
    </>
  );
}

export function PlanScreen({ client, desk, deviceNote }: { client: SpidyClient; desk: Desk; deviceNote?: string }) {
  const { t: tr } = useI18n();
  const { wide } = useWide();
  const hid = desk.overview?.household?.id;
  const can = desk.can;
  // The parts the role can open (§10.7): a viewer sees assigned chores and the lists.
  const segs: { key: Seg; label: string; icon: any }[] = [
    { key: "tasks" as Seg, label: tr("plan.seg.tasks"), icon: "checklist", ok: can("tasks.read") || can("tasks.assigned") },
    { key: "bills" as Seg, label: tr("plan.seg.bills"), icon: "receipt-long", ok: can("tasks.read") },
    { key: "shopping" as Seg, label: tr("plan.seg.shopping"), icon: "shopping-cart", ok: can("shopping.read") },
    { key: "calendar" as Seg, label: tr("plan.seg.calendar"), icon: "calendar-month", ok: can("calendar.read") },
  ].filter((x) => x.ok).map(({ ok: _ok, ...x }) => x);
  const [chosen, setSeg] = useState<Seg>("tasks");
  const seg = segs.some((x) => x.key === chosen) ? chosen : segs[0]?.key;
  const members = useMembers(client, can("members.read") ? hid : undefined);
  const people = members.data ?? [];
  return (
    <Screen title={tr("plan.title")} subtitle={tr("plan.subtitle")}>
      <Approvals desk={desk} deviceNote={deviceNote} />
      <Segments<Seg> value={seg ?? "tasks"} onChange={setSeg} options={segs} />
      {!hid ? <Empty icon="family-restroom" text={tr("family.empty")} /> : (
        <View testID="plan" style={{ maxWidth: wide ? undefined : 860, gap: 16 }}>
          {seg === "tasks" ? <TaskList client={client} hid={hid} kinds={TASK_KINDS} members={people} changes={desk.changes} can={can} /> : null}
          {seg === "bills" ? <TaskList client={client} hid={hid} kinds={["bill", "subscription"]} members={people} changes={desk.changes} bills can={can} /> : null}
          {seg === "shopping" ? <Shopping client={client} hid={hid} changes={desk.changes} can={can} /> : null}
          {seg === "calendar" ? <Calendar client={client} hid={hid} members={people} changes={desk.changes} can={can} /> : null}
        </View>
      )}
    </Screen>
  );
}
