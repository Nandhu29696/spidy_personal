import { limitMessage, type Extraction, type MemberOverview, type SpidyClient } from "../lib";
import { useI18n } from "../i18n";
import * as ImagePicker from "expo-image-picker";
import React, { useState } from "react";
import { Image, Platform, TextInput, View } from "react-native";

import { Button, Chip, styles } from "./basics";
import { T, useFont } from "./text";
import { useTheme } from "./theme";

export const IDENTITY_DOC_TYPES = ["passport", "residence_visa", "emirates_id"];

const words = (name: string) => name.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter(Boolean);

/** Whose records a document with this name joins: the same name, or the only person whose name has every
 *  word of it (as the server matches, find_employee). Null: a new person is added. */
export function ownerOf(name: string, members: MemberOverview[]): MemberOverview | null {
  const asked = words(name);
  if (!asked.length) return null;
  const exact = members.filter((m) => words(m.name).join(" ") === asked.join(" "));
  if (exact.length === 1) return exact[0];
  const partial = members.filter((m) => { const known = words(m.name); return asked.every((w) => known.includes(w)); });
  return partial.length === 1 ? partial[0] : null;
}

/** Reader: photo -> checked fields -> the owner confirms -> saved. The image is not stored. */
export function ScanPanel({ client, members, onRun, onSaved, docTypes = IDENTITY_DOC_TYPES }: {
  client: SpidyClient; members: MemberOverview[]; onRun: (runId: string) => void; onSaved: () => void; docTypes?: string[];
}) {
  const t = useTheme();
  const font = useFont();
  const { t: tr, docLabel, rtl, date } = useI18n();
  const [uri, setUri] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<(Extraction & Record<string, any>) | null>(null);
  const [message, setMessage] = useState("");
  const [form, setForm] = useState({ name: "", docType: "passport", number: "", issue: "", expiry: "" });

  const owner = ownerOf(form.name, members);

  const pick = async (camera: boolean) => {
    setMessage("");
    setResult(null);
    if (camera) {
      const perm = await ImagePicker.requestCameraPermissionsAsync();
      if (!perm.granted) return setMessage(tr("scan.cameraNeeded"));
    }
    const options: ImagePicker.ImagePickerOptions = { mediaTypes: ["images"], base64: true, quality: 0.7 };
    const res = camera ? await ImagePicker.launchCameraAsync(options) : await ImagePicker.launchImageLibraryAsync(options);
    if (res.canceled || !res.assets?.[0]?.base64) return;
    const asset = res.assets[0];
    setUri(asset.uri);
    setBusy(true);
    try {
      const mime = asset.mimeType === "image/png" || asset.mimeType === "image/webp" ? asset.mimeType : "image/jpeg";
      const r = (await client.extractDocument(asset.base64!, mime)) as Extraction & Record<string, any>;
      setResult(r);
      onRun(r.run_id);
      setForm({
        name: r.full_name ?? "", docType: r.doc_type ?? "passport",
        number: r.document_number ?? "", issue: r.issue_date ?? "", expiry: r.expiry_date ?? "",
      });
    } catch (e: any) {
      setMessage(limitMessage(e, tr, date) ?? e?.message ?? tr("scan.readerFailed"));
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    setBusy(true);
    try {
      const saved = await client.saveDocument({
        ...(owner ? { member_id: owner.id } : { member_name: form.name.trim() }),
        doc_type: form.docType, number: form.number || null, issue_date: form.issue || null, expiry_date: form.expiry, source: "scan",
      });
      setMessage(tr("scan.saved", { name: saved.member, doc: docLabel(form.docType) }));
      setResult(null);
      setUri(null);
      onSaved();
    } catch (e: any) {
      setMessage(e?.message ?? tr("scan.saveFailed"));
    } finally {
      setBusy(false);
    }
  };

  const input = {
    color: t.text, backgroundColor: t.panel2, borderColor: t.lineStrong, borderWidth: 1, borderRadius: t.radiusControl,
    paddingHorizontal: 12, minHeight: 46, fontSize: 15, textAlign: rtl ? "right" : "left", ...font(500),
  } as const;
  const dateInput = { ...input, writingDirection: "ltr", textAlign: rtl ? "right" : "left" } as const;
  return (
    <View style={{ gap: 12 }}>
      <View style={Platform.OS === "web" ? undefined : [styles.row, { flexWrap: "wrap" }]}>
        {Platform.OS !== "web" ? <Button kind={result ? "ghost" : "primary"} label={tr("scan.takePhoto")} icon="photo-camera" onPress={() => pick(true)} busy={busy && !result} /> : null}
        <Button small={Platform.OS === "web"} block={Platform.OS === "web"} label={Platform.OS === "web" ? tr("scan.upload") : tr("scan.choose")} icon="upload-file" kind={Platform.OS === "web" && !result ? "primary" : "ghost"} onPress={() => pick(false)} disabled={busy} />
      </View>
      {uri ? <Image source={{ uri }} style={{ width: "100%", height: 160, borderRadius: t.radiusInner, backgroundColor: t.panel2 }} resizeMode="contain" /> : null}
      {busy && !result ? <T size={14} muted>{tr("scan.reading")}</T> : null}
      {result && result.status !== "ok" ? (
        <View style={{ backgroundColor: t.expiredTint, borderColor: t.expired, borderWidth: 1, borderRadius: t.radiusInner, padding: 12, gap: 4 }}>
          <T w={800} color={t.expired}>{tr("scan.retake")}</T>
          <T size={14}>{result.advice ?? tr("scan.retakeAdvice")}</T>
          <T size={12} muted>{tr("scan.issues", { list: result.issues.join(", ") })}</T>
        </View>
      ) : null}
      {result && result.status === "ok" ? (
        <View style={{ gap: 8 }}>
          <T size={14}>{tr("scan.check", { c: String(result.confidence) })}</T>
          {/* Only what the document says: no list of family names to choose from. */}
          <T w={700} size={12} muted>{tr("scan.nameOnDoc")}</T>
          <TextInput id="scan-name" style={input} value={form.name} onChangeText={(v) => setForm({ ...form, name: v })} placeholder={tr("scan.nameOnDoc")} placeholderTextColor={t.muted} accessibilityLabel={tr("scan.nameOnDoc")} />
          {form.name.trim() ? <T size={12} muted>{owner ? tr("scan.savedWith", { name: owner.name }) : tr("scan.willAdd", { name: form.name.trim() })}</T> : null}
          <View style={styles.wrap}>
            {docTypes.map((k) => (
              <Chip key={k} label={docLabel(k)} selected={form.docType === k} onPress={() => setForm({ ...form, docType: k })} />
            ))}
          </View>
          <TextInput id="scan-number" style={input} value={form.number} onChangeText={(v) => setForm({ ...form, number: v })} placeholder={tr("scan.number")} placeholderTextColor={t.muted} accessibilityLabel={tr("scan.number")} />
          <TextInput id="scan-issue" style={dateInput} value={form.issue} onChangeText={(v) => setForm({ ...form, issue: v })} placeholder={tr("scan.issue")} placeholderTextColor={t.muted} accessibilityLabel={tr("scan.issue")} />
          <TextInput id="scan-expiry" style={dateInput} value={form.expiry} onChangeText={(v) => setForm({ ...form, expiry: v })} placeholder={tr("scan.expiry")} placeholderTextColor={t.muted} accessibilityLabel={tr("scan.expiry")} />
          <View style={[styles.row, { flexWrap: "wrap" }]}>
            <Button label={tr("scan.save")} icon="check" onPress={save} busy={busy} disabled={!form.name.trim() || !/^\d{4}-\d{2}-\d{2}$/.test(form.expiry)} />
            <Button label={tr("scan.discard")} kind="ghost" onPress={() => { setResult(null); setUri(null); }} />
          </View>
        </View>
      ) : null}
      {message ? <T size={13} muted accessibilityLiveRegion="polite">{message}</T> : null}
    </View>
  );
}
