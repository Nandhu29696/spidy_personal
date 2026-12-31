/**
 * "Test it yourself": the demo with the visitor's own made-up case. Add a person and a document with any expiry date,
 * and SPIDY works out the new order with the same rules as for the demo family. Nothing here is a shortcut: it saves
 * through the same doors as More and Documents. Start over clears it.
 */
import React, { useState } from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import type { SpidyClient } from "../lib";
import { Button, Chip, Icon, styles, T, useTheme } from "../ui";
import { AddPerson } from "./AddPerson";
import { ErrorLine, Field, Popup } from "./kit";
import type { Desk } from "./Shell";

const DAY = 86_400_000;
const SOON = [10, 30, 90, 365];

/** The date `days` after `today`, both as YYYY-MM-DD. */
export function dayAfter(today: string, days: number): string {
  return new Date(Date.parse(`${today}T00:00:00Z`) + days * DAY).toISOString().slice(0, 10);
}

export function TryOwn({ client, hid, desk, docTypes, onClose, onAsk }: {
  client: SpidyClient; hid: string; desk: Desk; docTypes: string[]; onClose: () => void; onAsk: (question: string) => void;
}) {
  const t = useTheme();
  const { t: tr, docLabel } = useI18n();
  const people = desk.overview?.members ?? [];
  const today = desk.overview?.today ?? new Date().toISOString().slice(0, 10);
  const [part, setPart] = useState<"person" | "document">("person");
  const [who, setWho] = useState<string | null>(null);
  const [type, setType] = useState<string | null>(null);
  const [expiry, setExpiry] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<{ name: string; doc: string } | null>(null);
  const person = people.find((p) => p.id === who);
  // A document already on record is changed on Documents, not added a second time here.
  const free = docTypes.filter((d) => !person?.documents.some((x) => x.doc_type === d));
  const ready = !!person && !!type && free.includes(type) && /^\d{4}-\d{2}-\d{2}$/.test(expiry) && !Number.isNaN(Date.parse(expiry));

  const save = async () => {
    if (!person || !type) return;
    setBusy(true);
    setError(null);
    try {
      await client.saveDocument({ member_id: person.id, doc_type: type, expiry_date: expiry, source: "manual" });
      setSaved({ name: person.name.split(" ")[0], doc: docLabel(type) });
      setType(null);
      setExpiry("");
      desk.refreshAll();
    } catch (e: any) {
      setError(e?.message ?? tr("scan.saveFailed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Popup title={tr("tryOwn.title")} icon="tune" onClose={onClose}>
      <T size={14} muted style={{ lineHeight: 21 }}>{tr("tryOwn.intro")}</T>
      <View style={styles.wrap}>
        <Chip label={tr("tryOwn.person")} selected={part === "person"} onPress={() => setPart("person")} />
        <Chip label={tr("tryOwn.document")} selected={part === "document"} onPress={() => setPart("document")} />
      </View>
      {part === "person" ? (
        <AddPerson short client={client} hid={hid} people={people} onAdded={(made) => { desk.refreshAll(); setWho(made.id); setSaved(null); setPart("document"); }} />
      ) : (
        <View testID="try-document" style={{ gap: 12 }}>
          <T size={12} muted>{tr("tryOwn.whose")}</T>
          <View style={styles.wrap}>
            {people.map((p) => <Chip key={p.id} label={p.name.split(" ")[0]} selected={who === p.id} onPress={() => { setWho(p.id); setType(null); }} />)}
          </View>
          {person ? <>
            <T size={12} muted>{tr("tryOwn.which")}</T>
            <View style={styles.wrap}>
              {free.map((d) => <Chip key={d} label={docLabel(d)} selected={type === d} onPress={() => setType(d)} />)}
            </View>
            {free.length ? null : <T size={13} muted>{tr("tryOwn.allThere")}</T>}
          </> : null}
          <T size={12} muted>{tr("tryOwn.expires")}</T>
          <View style={styles.wrap}>
            {SOON.map((n) => <Chip key={n} label={tr("tryOwn.inDays", { n })} selected={expiry === dayAfter(today, n)} onPress={() => setExpiry(dayAfter(today, n))} />)}
          </View>
          <Field label={tr("scan.expiry")} value={expiry} onChange={setExpiry} ltr placeholder="YYYY-MM-DD" />
          <Button icon="check" label={tr("tryOwn.save")} busy={busy} disabled={!ready} onPress={() => void save()} />
          <ErrorLine text={error} />
        </View>
      )}
      {saved ? (
        <View style={{ backgroundColor: t.okTint, borderRadius: t.radiusInner, padding: 12, gap: 8 }}>
          <View style={styles.row}>
            <Icon name="check-circle" size={18} color={t.ok} />
            <T size={14} style={{ flex: 1 }} accessibilityLiveRegion="polite">{tr("tryOwn.saved", saved)}</T>
          </View>
          <View style={styles.wrap}>
            <Button small label={tr("tryOwn.see")} onPress={onClose} />
            <Button small kind="ghost" label={tr("tryOwn.ask")} onPress={() => onAsk(tr("tryOwn.askText"))} />
          </View>
        </View>
      ) : null}
    </Popup>
  );
}
