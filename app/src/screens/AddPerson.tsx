/** Adds someone to the family: a name is enough; the rest helps SPIDY plan (whose visa sponsors theirs, a birthday). */
import React, { useState } from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import type { FamilyMember, SpidyClient } from "../lib";
import { Button, Chip, styles, T, Toggle } from "../ui";
import { ConfirmInline, ErrorLine, Field, useToast } from "./kit";

const RELATIONSHIPS = ["spouse", "child", "parent", "domestic_worker", "other"];

export function AddPerson({ client, hid, people, onAdded, short }: {
  client: SpidyClient; hid: string; people: { id: string; name: string }[]; onAdded: (person: FamilyMember) => void;
  /** Only what changes the renewal order: the name, the relationship and the sponsor. */
  short?: boolean;
}) {
  const { t: tr } = useI18n();
  const toast = useToast();
  const [name, setName] = useState("");
  const [relationship, setRelationship] = useState("child");
  const [sponsor, setSponsor] = useState<string | null>(null);
  const [birth, setBirth] = useState("");
  const [phone, setPhone] = useState("");
  const [emergency, setEmergency] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const add = async () => {
    setBusy(true);
    setError(null);
    try {
      const made = await client.send<FamilyMember>("POST", `/households/${hid}/members`, {
        full_name: name.trim(), relationship, sponsor_id: sponsor, birth_date: birth || null, phone: phone || null,
        is_emergency_contact: emergency,
      });
      toast({ text: tr("members.added", { name: name.trim() }) });
      setName(""); setBirth(""); setPhone(""); setEmergency(false); setConfirming(false);
      onAdded(made);
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View testID="add-person" style={{ gap: 12 }}>
      <View style={styles.wrap}>
        <Field label={tr("members.name")} value={name} onChange={setName} placeholder={tr("members.nameHint")} />
        {short ? null : <>
          <Field label={tr("members.birth")} value={birth} onChange={setBirth} ltr placeholder="YYYY-MM-DD" />
          <Field label={tr("members.phone")} value={phone} onChange={setPhone} ltr keyboard="phone-pad" placeholder="+971 …" />
        </>}
      </View>
      <View style={styles.wrap}>
        {RELATIONSHIPS.map((r) => <Chip key={r} label={tr(`members.rel.${r}`)} selected={relationship === r} onPress={() => setRelationship(r)} />)}
      </View>
      <T size={12} muted>{tr("members.sponsorQ")}</T>
      <View style={styles.wrap}>
        <Chip label={tr("members.noSponsor")} selected={!sponsor} onPress={() => setSponsor(null)} />
        {people.map((m) => <Chip key={m.id} label={m.name.split(" ")[0]} selected={sponsor === m.id} onPress={() => setSponsor(m.id)} />)}
      </View>
      {short ? null : (
        <View style={[styles.row, { gap: 8 }]}>
          <Toggle value={emergency} onValueChange={setEmergency} accessibilityLabel={tr("members.emergencyQ")} />
          <T size={14} style={{ flex: 1 }}>{tr("members.emergencyQ")}</T>
        </View>
      )}
      {confirming ? (
        <ConfirmInline busy={busy} onConfirm={add} onCancel={() => setConfirming(false)} text={tr("members.confirm", { name: name.trim() })} />
      ) : (
        <Button icon="person-add" label={tr("members.addButton")} disabled={!name.trim()} onPress={() => setConfirming(true)} />
      )}
      <ErrorLine text={error} />
    </View>
  );
}
