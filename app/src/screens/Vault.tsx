// P4 Document vault: every family document record, searchable and
// filterable. Numbers are masked in the list. Correcting a record is an L2
// one-tap confirm; deleting one is an L3 approval, from this screen only.
import React, { useState } from "react";
import { Pressable, View, useWindowDimensions } from "react-native";

import { useI18n } from "../i18n";
import { type SpidyClient, type VaultDocument } from "../lib";
import { Avatar, Button, Card, Chip, Icon, ScanPanel, Skeleton, Status, StatusBlocks, StatusCounts, styles, T, Tag, useCardPadding, useTheme } from "../ui";
import { ConfirmInline, Empty, ErrorLine, Field, Pager, Screen, Segments, useLoad, usePaged, useToast, useWide } from "./kit";
import { PersonPopup } from "./Person";
import { Approvals, Desk } from "./Shell";
import { SampleFile } from "./SampleFile";

const DOC_TYPES = [
  "passport", "residence_visa", "emirates_id", "health_insurance", "driving_licence",
  "vehicle_insurance", "vehicle_registration", "tenancy_contract",
];
type Filter = "all" | "expired" | "urgent" | "due" | "ok";

function DocumentDetail({ client, hid, doc, onClose, onChanged, desk }: {
  client: SpidyClient; hid: string; doc: VaultDocument; onClose: () => void; onChanged: () => void; desk: Desk;
}) {
  const t = useTheme();
  const { t: tr, docLabel, date, when } = useI18n();
  const toast = useToast();
  const full = useLoad(() => client.get<VaultDocument>(`/households/${hid}/documents/${doc.id}`), [client, hid, doc.id]);
  const [expiry, setExpiry] = useState(doc.expiry_date);
  const [number, setNumber] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, string> = {};
      if (expiry !== doc.expiry_date) body.expiry_date = expiry;
      if (number.trim()) body.number = number.trim();
      await client.send("PATCH", `/households/${hid}/documents/${doc.id}`, body);
      toast({ text: tr("vault.saved") });
      setConfirming(false);
      onChanged();
      full.reload();
    } catch (e: any) {
      setError(e?.message ?? tr("vault.failed"));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    try {
      await client.send("DELETE", `/households/${hid}/documents/${doc.id}`);
      await desk.loadActions();
      toast({ text: tr("vault.deleteAsked") });
    } catch (e: any) {
      setError(e?.message ?? tr("vault.failed"));
    } finally {
      setBusy(false);
    }
  };

  const changed = expiry !== doc.expiry_date || number.trim().length > 0;
  // Correcting and deleting are the owner's (documents.manage, §10.7).
  const manage = desk.can("documents.manage");
  return (
    <Card title={`${doc.member} · ${docLabel(doc.doc_type, doc.label)}`}
      right={<Button small kind="quiet" icon="close" label={tr("vault.close")} onPress={onClose} />}>
      <View style={styles.wrap}>
        <Status status={doc.status} label={when(doc.days_left)} size={14} />
        <Tag label={tr(`vault.source.${doc.source}`)} color={t.muted} />
      </View>
      <View style={{ gap: 8 }}>
        <T size={13} muted>{tr("vault.number")}</T>
        <T mono selectable size={15} style={{ writingDirection: "ltr", textAlign: "left" }}>{full.data?.number ?? "…"}</T>
        <T size={13} muted>{tr("vault.expiry")} · {date(doc.expiry_date, true)} {doc.expiry_date.slice(0, 4)}{doc.issue_date ? ` · ${tr("vault.issued")} ${date(doc.issue_date)} ${doc.issue_date.slice(0, 4)}` : ""}</T>
      </View>
      {desk.overview?.household?.synthetic ? <SampleFile doc={doc} number={full.data?.number} /> : null}
      {manage ? (
        <>
          <T w={700} size={12} muted label>{tr("vault.correct")}</T>
          <View style={styles.wrap}>
            <Field label={tr("vault.expiryField")} value={expiry} onChange={setExpiry} ltr placeholder="YYYY-MM-DD" />
            <Field label={tr("vault.numberField")} value={number} onChange={setNumber} ltr placeholder={tr("vault.numberHint")} />
          </View>
          {confirming ? (
            <ConfirmInline text={tr("vault.confirmEdit", { name: doc.member })} busy={busy} onConfirm={save} onCancel={() => setConfirming(false)} />
          ) : (
            <View style={styles.wrap}>
              <Button small icon="edit" label={tr("vault.saveChanges")} disabled={!changed} onPress={() => setConfirming(true)} />
              <Button small kind="danger" icon="delete-outline" label={tr("vault.delete")} busy={busy} onPress={remove} />
            </View>
          )}
          <T size={12} muted>{tr("vault.deleteNote")}</T>
        </>
      ) : <T size={12} muted>{tr("vault.readOnly")}</T>}
      <ErrorLine text={error} />
    </Card>
  );
}

/** Rows per page, so the list fits on one screen without scrolling. */
const PAGE = 5;
/** What the page needs besides the rows on a wide screen, and one row: the list takes as many rows as fit. */
const AROUND = 540, ROW = 55;

/** The widths of the columns on a wide screen: person, document, number, expiry. */
const COLUMNS = [163, 237, 163, 184];

/** One document: in columns on a wide screen; on a phone the document first, with the person and number under it. */
function DocumentRow({ d, columns, onPress }: { d: VaultDocument; columns: boolean; onPress: () => void }) {
  const t = useTheme();
  const { docLabel, when, rtl } = useI18n();
  const name = d.member.split(" ")[0];
  const doc = docLabel(d.doc_type, d.label);
  const number = d.number_last4 ? `•••• ${d.number_last4}` : "";
  const status = <Status status={d.status} label={when(d.days_left, true)} size={columns ? 14 : 13} />;
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={`${d.member} ${doc}`}
      style={({ pressed }) => [styles.row, { gap: columns ? 16 : 13, minHeight: columns ? 55 : 66, borderBottomWidth: 1, borderBottomColor: t.line, opacity: pressed ? 0.8 : 1 }]}>
      <Avatar name={d.member} />
      {columns ? (
        <>
          <T w={600} size={15} style={{ flex: COLUMNS[0] }}>{name}</T>
          <T w={600} size={15} style={{ flex: COLUMNS[1] }}>{doc}</T>
          <T size={15} muted style={{ flex: COLUMNS[2] }}>{number}</T>
          <View style={[styles.row, { flex: COLUMNS[3], justifyContent: "space-between" }]}>
            {status}
            <Icon name={rtl ? "chevron-left" : "chevron-right"} size={20} color={t.muted} />
          </View>
        </>
      ) : (
        <>
          <View style={{ flex: 1 }}>
            <T w={600} size={15}>{doc}</T>
            <T size={13} muted>{[name, number].filter(Boolean).join(" · ")}</T>
          </View>
          {status}
        </>
      )}
    </Pressable>
  );
}

export function VaultScreen({ client, desk, deviceNote }: { client: SpidyClient; desk: Desk; deviceNote?: string }) {
  const t = useTheme();
  const pad = useCardPadding();
  const { t: tr, docLabel } = useI18n();
  const { wide, width } = useWide();
  const { height } = useWindowDimensions();
  const hid = desk.overview?.household?.id;
  const [filter, setFilter] = useState<Filter>("all");
  const [member, setMember] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [person, setPerson] = useState<string | null>(null);
  const [open, setOpen] = useState<VaultDocument | null>(null);
  const docs = useLoad(
    async () => (hid ? client.get<VaultDocument[]>(`/households/${hid}/documents`) : []),
    [client, hid, desk.changes],
  );
  const all = docs.data ?? [];
  const people = Array.from(new Set(all.map((d) => d.member)));
  const chosen = member ? all.find((d) => d.member === member) : undefined;
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = all.filter((d) =>
    (filter === "all" || d.status === filter) && (!member || d.member === member) &&
    words.every((w) => `${d.member} ${docLabel(d.doc_type, d.label)} ${d.label}`.toLowerCase().includes(w)));
  const count = (f: Filter) => all.filter((d) => f === "all" || d.status === f).length;
  // A new search or filter starts again on page 1.
  const rows = wide ? Math.min(PAGE, Math.max(3, Math.floor((height - AROUND) / ROW))) : PAGE;
  const paged = usePaged(shown, rows, [filter, member, query, rows]);

  // The columns need room for the longest names; narrower, a row has two lines.
  const columns = width >= 1180;
  // Every status that has a document, urgent only when there is one.
  const counts = (["expired", "urgent", "due", "ok"] as const).filter((f) => f !== "urgent" || count(f))
    .map((f) => ({ status: f, n: count(f), label: tr(`readiness.${f}`) }));
  const overview = all.length ? (
    <Card style={wide ? { ...pad, flexDirection: "row", alignItems: "center", gap: 32 } : { gap: 12 }}>
      <View style={wide ? { flex: 1 } : undefined}><StatusBlocks docs={all} /></View>
      <StatusCounts counts={counts} />
    </Card>
  ) : null;

  const list = (
    <View testID="vault">
    <Card style={{ gap: 8 }}>
      <Field label={tr("vault.search")} value={query} onChange={setQuery} placeholder={tr("vault.searchHint")} icon="search" />
      <Segments<Filter> filter value={filter} onChange={setFilter} options={(["all", "expired", "urgent", "due", "ok"] as Filter[]).map((f) => ({
        key: f, label: tr(`vault.filter.${f}`), count: count(f),
      }))} />
      <View style={[styles.wrap, { columnGap: 24, rowGap: 0, alignItems: "center" }]}>
        <Chip label={tr("vault.everyone")} selected={!member} onPress={() => setMember(null)} />
        {people.map((p) => <Chip key={p} label={p.split(" ")[0]} selected={member === p} onPress={() => setMember(member === p ? null : p)} />)}
        {chosen ? <Button compact kind="ghost" icon="person" label={tr("person.open", { name: chosen.member.split(" ")[0] })} onPress={() => setPerson(chosen.member_id)} /> : null}
      </View>
      <ErrorLine text={docs.error} />
      {!hid ? <Empty icon="family-restroom" text={tr("family.empty")} /> : null}
      {hid && docs.loading && !docs.data ? <Skeleton shape="rows" count={5} /> : null}
      {hid && !docs.loading && !docs.error && !shown.length ? <Empty icon="search-off" text={tr("vault.none")} /> : null}
      {paged.items.length ? <View style={columns ? undefined : { borderTopWidth: 1, borderTopColor: t.line }}>
        {columns ? (
          <View style={[styles.row, { gap: 16, height: 38, borderBottomWidth: 1, borderBottomColor: t.line }]}>
            <View style={{ width: 28 }} />
            {["person", "doc", "number", "expiry"].map((c, k) => <T key={c} w={500} size={13.5} muted style={{ flex: COLUMNS[k] }}>{tr(`vault.col.${c}`)}</T>)}
          </View>
        ) : null}
        {paged.items.map((d) => <DocumentRow key={d.id} d={d} columns={columns} onPress={() => setOpen(d)} />)}
      </View> : null}
      <Pager paged={paged} />
    </Card>
    </View>
  );

  const add = !desk.can("household.all_records") ? null : (
    <Card title={tr("scan.title")}>
      <T size={14} muted>{tr("vault.addBody")}</T>
      <ScanPanel client={client} members={desk.overview?.members ?? []} docTypes={DOC_TYPES}
        onRun={(id) => { desk.showRun(id); desk.setRunState("done"); }} onSaved={() => { desk.refreshAll(); docs.reload(); }} />
    </Card>
  );

  const detail = open && hid ? (
    <DocumentDetail key={open.id} client={client} hid={hid} doc={open} desk={desk} onClose={() => setOpen(null)}
      onChanged={() => { docs.reload(); desk.refreshAll(); }} />
  ) : null;

  const privacy = (
    <View style={[styles.row, { paddingHorizontal: 8 }]}>
      <Icon name="lock" size={17} color={t.muted} />
      <T size={13} muted style={{ flex: 1 }}>{tr("vault.privacy")}</T>
    </View>
  );

  return (
    <Screen title={tr("vault.title")} subtitle={tr("vault.subtitle", { n: all.length })} hideBar>
      <Approvals desk={desk} deviceNote={deviceNote} />
      {person && hid ? <PersonPopup client={client} hid={hid} desk={desk} id={person} onClose={() => setPerson(null)} /> : null}
      {overview}
      {wide ? (
        <View style={{ flexDirection: "row", gap: 16, alignItems: "flex-start" }}>
          <View style={{ flex: 841, gap: 16 }}>{list}</View>
          <View style={{ flex: 391, gap: 16 }}>{detail}{add}{privacy}</View>
        </View>
      ) : (
        <>
          {detail}
          {list}
          {add}
          {privacy}
        </>
      )}
    </Screen>
  );
}
