// A sample file for a record of the synthetic demo family: a one-page record
// sheet made on this device from the record itself, marked as synthetic and as
// not an official document. Preview opens it in a pop-up; Download saves it as
// an SVG image. Real families' files come only after hosting in the UAE.
import * as FileSystem from "expo-file-system/legacy";
import * as Sharing from "expo-sharing";
import React, { useState } from "react";
import { Modal, Platform, Pressable, ScrollView, useWindowDimensions, View } from "react-native";
import { SvgXml } from "react-native-svg";

import { useI18n } from "../i18n";
import type { VaultDocument } from "../lib";
import { Button, hoverTitle, Icon, IconButton, styles, T, useTheme } from "../ui";
import { useToast } from "./kit";

const W = 720;
const H = 460;

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** The record sheet as SVG. Every value comes from the record; nothing is made up. */
export function sampleSvg(fields: { title: string; holder: string; number: string; issued?: string; expires: string; status: string }): string {
  const rows: [string, string][] = [
    ["Holder", fields.holder],
    ["Document number", fields.number],
    ...(fields.issued ? [["Issued", fields.issued] as [string, string]] : []),
    ["Expires", fields.expires],
    ["Status", fields.status],
  ];
  const body = rows.map(([k, v], i) => {
    const y = 172 + i * 46;
    return `<text x="40" y="${y}" font-size="13" fill="#5E7C77">${esc(k)}</text>`
      + `<text x="40" y="${y + 22}" font-size="18" font-weight="700" fill="#0B1514">${esc(v)}</text>`;
  }).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" font-family="Arial, Helvetica, sans-serif">`
    + `<rect width="${W}" height="${H}" rx="18" fill="#F4F8F7"/>`
    + `<rect width="${W}" height="72" rx="18" fill="#0F3A33"/><rect y="54" width="${W}" height="18" fill="#0F3A33"/>`
    + `<text x="40" y="45" font-size="21" font-weight="700" fill="#FFFFFF">SPIDY · Sample document record</text>`
    + `<text x="${W - 40}" y="45" font-size="13" font-weight="700" fill="#3EE6C1" text-anchor="end">SYNTHETIC SAMPLE</text>`
    + `<text x="${W / 2}" y="330" font-size="58" font-weight="700" fill="#0F3A33" fill-opacity="0.07" text-anchor="middle" transform="rotate(-16 ${W / 2} 300)">SYNTHETIC · NOT OFFICIAL</text>`
    + `<text x="40" y="124" font-size="28" font-weight="700" fill="#0B1514">${esc(fields.title)}</text>`
    + body
    + `<line x1="40" y1="${H - 52}" x2="${W - 40}" y2="${H - 52}" stroke="#C9D6D3"/>`
    + `<text x="40" y="${H - 26}" font-size="12" fill="#5E7C77">Invented data for the SPIDY demo family. This is not an official document and cannot be used as one.</text>`
    + `</svg>`;
}

/** The sample file's row in a document's panel: its name, Preview and Download. */
export function SampleFile({ doc, number }: { doc: VaultDocument; number?: string | null }) {
  const t = useTheme();
  const { t: tr, docLabel, date, when } = useI18n();
  const toast = useToast();
  const { width } = useWindowDimensions();
  const [open, setOpen] = useState(false);
  const label = docLabel(doc.doc_type, doc.label);
  const name = `${doc.member}-${doc.doc_type}-sample.svg`.toLowerCase().replace(/[^a-z0-9.]+/g, "-");
  // A record needs the year, which the app's short dates leave out.
  const full = (iso: string) => `${date(iso, false)} ${iso.slice(0, 4)}`;
  const svg = sampleSvg({
    title: label, holder: doc.member,
    number: number ?? (doc.number_last4 ? `•••• ${doc.number_last4}` : "—"),
    issued: doc.issue_date ? full(doc.issue_date) : undefined,
    expires: full(doc.expiry_date), status: when(doc.days_left),
  });

  const download = async () => {
    if (Platform.OS === "web") {
      const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
      Object.assign(document.createElement("a"), { href: url, download: name }).click();
      URL.revokeObjectURL(url);
    } else {
      const uri = `${FileSystem.cacheDirectory}${name}`;
      await FileSystem.writeAsStringAsync(uri, svg);
      await Sharing.shareAsync(uri, { mimeType: "image/svg+xml" });
    }
    toast({ text: tr("vault.file.downloaded", { name }) });
  };

  const shown = Math.min(W, width - 64);
  return (
    <View style={{ gap: 8 }}>
      <T w={700} size={12} muted label>{tr("vault.file.title")}</T>
      <View testID="sample-file" style={[styles.row, { gap: 12, ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, padding: 12, flexWrap: "wrap" }]}>
        <Pressable ref={hoverTitle(tr("vault.file.preview"))} onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel={tr("vault.file.preview")}
          style={{ width: 40, height: 40, borderRadius: 10, backgroundColor: t.accentTint, alignItems: "center", justifyContent: "center" }}>
          <Icon name="insert-drive-file" size={20} color={t.muted} />
        </Pressable>
        <View style={{ flex: 1, minWidth: 140, gap: 2 }}>
          <T w={700} size={13} numberOfLines={1}>{name}</T>
          <T size={12} muted>{tr("vault.file.kind")}</T>
        </View>
        <Button small kind="quiet" icon="visibility" label={tr("vault.file.preview")} onPress={() => setOpen(true)} />
        <Button small kind="quiet" icon="download" label={tr("vault.file.download")} onPress={() => void download()} />
      </View>
      <T size={12} muted>{tr("vault.file.note")}</T>
      {open ? (
        <Modal visible transparent animationType="fade" onRequestClose={() => setOpen(false)}>
          <View style={{ flex: 1, backgroundColor: t.scrim, alignItems: "center", justifyContent: "center", padding: 16 }}>
            <View accessibilityViewIsModal {...({ role: "dialog", "aria-modal": true } as any)}
              style={{ width: shown + 40, maxWidth: "100%", maxHeight: "94%", ...t.card, backgroundColor: t.panel, borderRadius: t.radius, borderWidth: 1, borderColor: t.lineStrong }}>
              <ScrollView contentContainerStyle={{ padding: 20, gap: 14 }}>
                <View style={[styles.row, { gap: 10 }]}>
                  <View style={{ flex: 1 }}>
                    <T w={800} size={18} accessibilityRole="header">{`${doc.member} · ${label}`}</T>
                    <T size={12} muted>{name}</T>
                  </View>
                  <IconButton icon="close" label={tr("vault.close")} onPress={() => setOpen(false)} />
                </View>
                <View style={{ borderRadius: t.radiusInner, overflow: "hidden", alignSelf: "center" }}>
                  <SvgXml xml={svg} width={shown} height={(shown * H) / W} />
                </View>
                <View style={[styles.row, { gap: 10, justifyContent: "flex-end", flexWrap: "wrap" }]}>
                  <Button small kind="ghost" label={tr("vault.close")} onPress={() => setOpen(false)} />
                  <Button small icon="download" label={tr("vault.file.download")} onPress={() => void download()} />
                </View>
              </ScrollView>
            </View>
          </View>
        </Modal>
      ) : null}
    </View>
  );
}
