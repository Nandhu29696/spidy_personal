import type { EmployeeOverview, Extraction, SpidyClient } from "../lib";
import { Body, Button, Chip, styles } from "./basics";
import { useTheme } from "./theme";
import * as ImagePicker from "expo-image-picker";
import React, { useState } from "react";
import { Image, Platform, Text, TextInput, View } from "react-native";

export const IDENTITY_DOC_TYPES: [string, string][] = [
  ["passport", "Passport"],
  ["residence_visa", "Residence visa"],
  ["emirates_id", "Emirates ID"],
];

/** Reader: photo -> checked fields -> the owner confirms -> saved. The image is not stored. */
export function ScanPanel({ client, employees, onRun, onSaved, docTypes = IDENTITY_DOC_TYPES, personLabel = "Employee" }: {
  client: SpidyClient; employees: EmployeeOverview[]; onRun: (runId: string) => void; onSaved: () => void;
  docTypes?: [string, string][]; personLabel?: string;
}) {
  const t = useTheme();
  const [uri, setUri] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<(Extraction & Record<string, any>) | null>(null);
  const [message, setMessage] = useState("");
  const [form, setForm] = useState({ name: "", employeeId: "", docType: "passport", number: "", issue: "", expiry: "" });

  const pick = async (camera: boolean) => {
    setMessage("");
    setResult(null);
    if (camera) {
      const perm = await ImagePicker.requestCameraPermissionsAsync();
      if (!perm.granted) return setMessage("Camera permission is needed to scan.");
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
      const match = employees.find((e) => r.full_name && e.employee.toLowerCase() === String(r.full_name).toLowerCase());
      setForm({
        name: r.full_name ?? "", employeeId: match?.id ?? "", docType: r.doc_type ?? "passport",
        number: r.document_number ?? "", issue: r.issue_date ?? "", expiry: r.expiry_date ?? "",
      });
    } catch (e: any) {
      setMessage(e?.message ?? "The Reader failed");
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    setBusy(true);
    try {
      const saved = await client.saveDocument({
        ...(form.employeeId ? { employee_id: form.employeeId } : { employee_name: form.name }),
        doc_type: form.docType, number: form.number || null, issue_date: form.issue || null, expiry_date: form.expiry, source: "scan",
      });
      setMessage(`Saved ${saved.employee}'s ${form.docType.replace("_", " ")}. SPIDY will plan from it.`);
      setResult(null);
      setUri(null);
      onSaved();
    } catch (e: any) {
      setMessage(e?.message ?? "Saving failed");
    } finally {
      setBusy(false);
    }
  };

  const input = { color: t.text, backgroundColor: t.panel2, borderColor: t.line, borderWidth: 1, borderRadius: 10, padding: 10, fontSize: 14 } as const;
  return (
    <View style={{ gap: 10 }}>
      <View style={styles.row}>
        {Platform.OS !== "web" ? <Button label="Take photo" onPress={() => pick(true)} busy={busy && !result} /> : null}
        <Button label={Platform.OS === "web" ? "Upload a document photo" : "Choose photo"} kind="ghost" onPress={() => pick(false)} disabled={busy} />
      </View>
      {uri ? <Image source={{ uri }} style={{ width: "100%", height: 160, borderRadius: 10, backgroundColor: t.panel2 }} resizeMode="contain" /> : null}
      {busy && !result ? <Body muted>The Reader is reading the document…</Body> : null}
      {result && result.status !== "ok" ? (
        <View style={{ borderColor: t.urgent, borderWidth: 1, borderRadius: 10, padding: 10, gap: 4 }}>
          <Text style={{ color: t.urgent, fontWeight: "800" }}>Retake needed</Text>
          <Body size={14}>{result.advice ?? "Please take the photo again."}</Body>
          <Body muted size={12}>Issues: {result.issues.join(", ")}</Body>
        </View>
      ) : null}
      {result && result.status === "ok" ? (
        <View style={{ gap: 8 }}>
          <Body size={14}>Read with confidence {String(result.confidence)}. Check every field, then confirm.</Body>
          <Text style={{ color: t.muted, fontSize: 12 }}>{personLabel}</Text>
          <View style={styles.wrap}>
            {employees.map((e) => (
              <Chip key={e.employee} label={(form.employeeId === e.id ? "✓ " : "") + e.employee} onPress={() => setForm({ ...form, employeeId: e.id })} />
            ))}
            <Chip label={(form.employeeId ? "" : "✓ ") + `New: ${form.name || personLabel.toLowerCase()}`} onPress={() => setForm({ ...form, employeeId: "" })} />
          </View>
          <TextInput style={input} value={form.name} onChangeText={(v) => setForm({ ...form, name: v })} placeholder="Name on document" placeholderTextColor={t.muted} />
          <View style={styles.wrap}>
            {docTypes.map(([k, label]) => (
              <Chip key={k} label={(form.docType === k ? "✓ " : "") + label} onPress={() => setForm({ ...form, docType: k })} />
            ))}
          </View>
          <TextInput style={input} value={form.number} onChangeText={(v) => setForm({ ...form, number: v })} placeholder="Document number" placeholderTextColor={t.muted} />
          <TextInput style={input} value={form.issue} onChangeText={(v) => setForm({ ...form, issue: v })} placeholder="Issue date (YYYY-MM-DD)" placeholderTextColor={t.muted} />
          <TextInput style={input} value={form.expiry} onChangeText={(v) => setForm({ ...form, expiry: v })} placeholder="Expiry date (YYYY-MM-DD)" placeholderTextColor={t.muted} />
          <View style={styles.row}>
            <Button label="Confirm and save" onPress={save} busy={busy} disabled={!/^\d{4}-\d{2}-\d{2}$/.test(form.expiry)} />
            <Button label="Discard" kind="ghost" onPress={() => { setResult(null); setUri(null); }} />
          </View>
        </View>
      ) : null}
      {message ? <Body muted size={13}>{message}</Body> : null}
    </View>
  );
}
