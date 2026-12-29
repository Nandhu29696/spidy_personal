/**
 * Trust labels (tracker W83, mentor session of 11 Dec 2026): people should
 * always know they are dealing with an AI agent, and that it never acts
 * without their approval. `AiTag` marks what SPIDY wrote; `AiNote` is shown
 * once per device, until the person closes it.
 */
import React, { useEffect, useState } from "react";
import { Pressable, View } from "react-native";

import { useI18n } from "../i18n";
import type { SpidyClient } from "../lib";
import { hoverTitle, Icon, styles, T, Tag, tap, useTheme } from "../ui";

export function AiTag({ small, color }: { small?: boolean; color?: string }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  if (small) {
    return <T w={700} size={11} color={color ?? t.violet} accessibilityLabel={tr("trust.aiAgent")}>{`· ${tr("trust.aiAgent")}`}</T>;
  }
  return <Tag label={tr("trust.aiAgent")} color={t.violet} />;
}

export function AiNote({ client }: { client: SpidyClient }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const [show, setShow] = useState(false);
  useEffect(() => {
    let alive = true;
    client.noteSeen("ai-agent").then((seen) => { if (alive) setShow(!seen); }).catch(() => undefined);
    return () => { alive = false; };
  }, [client]);
  if (!show) return null;
  const close = () => {
    setShow(false);
    void client.markNoteSeen("ai-agent");
  };
  return (
    <View testID="ai-note" style={[styles.row, { alignItems: "flex-start", gap: 10, ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, padding: 12 }]}>
      <Icon name="smart-toy" size={18} color={t.muted} />
      <T size={13} style={{ flex: 1, lineHeight: 20 }}>{tr("trust.firstRun")}</T>
      <Pressable ref={hoverTitle(tr("trust.gotIt"))} onPress={close} accessibilityRole="button" accessibilityLabel={tr("trust.gotIt")} hitSlop={8} style={tap(18)}>
        <Icon name="close" size={18} color={t.muted} />
      </Pressable>
    </View>
  );
}
