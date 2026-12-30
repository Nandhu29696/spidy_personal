// Where an answer from the web came from: shown under it in Chat and in Ask SPIDY on Home.
import React from "react";
import { Linking, Pressable, View } from "react-native";

import { useI18n } from "../i18n";
import type { Source } from "../lib";
import { hoverTitle } from "./hover";
import { Icon } from "./icon";
import { styles } from "./basics";
import { T } from "./text";
import { useTheme } from "./theme";

const isWeather = (s: Source) => /^https?:\/\/([a-z0-9-]+\.)*open-meteo\.com(\/|$)/i.test(s.url);

/** The web pages an answer came from; each opens in the browser. A weather answer gets only Open-Meteo's credit,
 *  and "Rules change" stands only under an answer about rules. */
export function Sources({ sources }: { sources: Source[] }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const weatherOnly = sources.every(isWeather);
  return (
    <View testID="sources" style={{ gap: 4, paddingTop: 8, borderTopWidth: 1, borderTopColor: t.line }}>
      {weatherOnly ? null : (
        <View style={[styles.row, { gap: 8 }]}>
          <Icon name="public" size={13} color={t.muted} />
          <T size={12} w={700} muted>{tr("chat.sources")}</T>
        </View>
      )}
      {sources.map((s, k) => (
        <Pressable key={s.url} onPress={() => void Linking.openURL(s.url)} accessibilityRole="link"
          accessibilityLabel={tr("chat.openSource", { site: s.title })} ref={hoverTitle(s.url)}
          style={({ hovered }: any) => ({ alignSelf: "flex-start", opacity: hovered ? 0.75 : 1 })}>
          <T size={13} style={{ textDecorationLine: "underline" }}>{weatherOnly ? s.title : `${k + 1}. ${s.title}`}</T>
        </Pressable>
      ))}
      {sources.some((s) => !isWeather(s) && s.rules !== false) ? <T size={11} muted>{tr("chat.sourcesNote")}</T> : null}
    </View>
  );
}
