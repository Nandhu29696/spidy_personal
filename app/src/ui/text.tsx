// Typography for SPIDY Night: Plus Jakarta Sans (Latin), IBM Plex Sans Arabic
// and JetBrains Mono, all SIL OFL 1.1, bundled with the app (ADR 0004).
// Android picks a weight by family name, not by fontWeight, so every weight
// is its own family and <T> chooses it from the weight and the language.
import { PlusJakartaSans_400Regular } from "@expo-google-fonts/plus-jakarta-sans/400Regular";
import { PlusJakartaSans_500Medium } from "@expo-google-fonts/plus-jakarta-sans/500Medium";
import { PlusJakartaSans_600SemiBold } from "@expo-google-fonts/plus-jakarta-sans/600SemiBold";
import { PlusJakartaSans_700Bold } from "@expo-google-fonts/plus-jakarta-sans/700Bold";
import { PlusJakartaSans_800ExtraBold } from "@expo-google-fonts/plus-jakarta-sans/800ExtraBold";
import { IBMPlexSansArabic_400Regular } from "@expo-google-fonts/ibm-plex-sans-arabic/400Regular";
import { IBMPlexSansArabic_500Medium } from "@expo-google-fonts/ibm-plex-sans-arabic/500Medium";
import { IBMPlexSansArabic_600SemiBold } from "@expo-google-fonts/ibm-plex-sans-arabic/600SemiBold";
import { IBMPlexSansArabic_700Bold } from "@expo-google-fonts/ibm-plex-sans-arabic/700Bold";
import { JetBrainsMono_400Regular } from "@expo-google-fonts/jetbrains-mono/400Regular";
import React from "react";
import { Platform, Text, TextProps, TextStyle, useWindowDimensions } from "react-native";

import { useI18n } from "../i18n";
import { useTheme } from "./theme";

export const LATIN_FONTS = {
  PlusJakartaSans_400Regular, PlusJakartaSans_500Medium, PlusJakartaSans_600SemiBold, PlusJakartaSans_700Bold,
  PlusJakartaSans_800ExtraBold, JetBrainsMono_400Regular,
};
/** About 900 KB, so the web app downloads them only when Arabic is chosen. */
export const ARABIC_FONTS = {
  IBMPlexSansArabic_400Regular, IBMPlexSansArabic_500Medium, IBMPlexSansArabic_600SemiBold, IBMPlexSansArabic_700Bold,
};
export const FONT_ASSETS = { ...LATIN_FONTS, ...ARABIC_FONTS };

export type Weight = 400 | 500 | 600 | 700 | 800;
const LATIN: Record<Weight, string> = {
  400: "PlusJakartaSans_400Regular", 500: "PlusJakartaSans_500Medium", 600: "PlusJakartaSans_600SemiBold",
  700: "PlusJakartaSans_700Bold", 800: "PlusJakartaSans_800ExtraBold",
};
const ARABIC: Record<Weight, string> = {
  400: "IBMPlexSansArabic_400Regular", 500: "IBMPlexSansArabic_500Medium", 600: "IBMPlexSansArabic_600SemiBold",
  700: "IBMPlexSansArabic_700Bold", 800: "IBMPlexSansArabic_700Bold",
};
export const MONO = "JetBrainsMono_400Regular";

/** Font style for a weight in the current language. */
export function useFont() {
  const { rtl } = useI18n();
  return (weight: Weight = 400): TextStyle => {
    const fontFamily = (rtl ? ARABIC : LATIN)[weight];
    // Web can also synthesise with fontWeight; native must not, or Android falls back.
    return Platform.OS === "web" ? { fontFamily, fontWeight: String(weight) as TextStyle["fontWeight"] } : { fontFamily };
  };
}

/** On phones (under 480 px) headings come down toward body size: 28 -> 23, 24 -> 21, 21 -> 19.
 *  Text under 18 px stays as it is, so reading size never drops. */
export function phoneSize(size: number, width: number): number {
  return width < 480 && size > 17 ? Math.round(17 + (size - 17) * 0.55) : size;
}

/** Text in the brand type scale. `w` weight, `size` px, `color` (defaults to text),
 * `muted` for secondary text, `mono` for hashes and ids, `label` for small caps labels
 * (letter-spaced in Latin only: Arabic letters must stay joined). */
export function T({ w = 400, size = 15, color, muted, mono, label, style, children, ...rest }: TextProps & {
  w?: Weight; size?: number; color?: string; muted?: boolean; mono?: boolean; label?: boolean; children?: React.ReactNode;
}) {
  const t = useTheme();
  const font = useFont();
  const { rtl } = useI18n();
  const { width } = useWindowDimensions();
  const px = phoneSize(size, width);
  const base: TextStyle = {
    color: color ?? (muted ? t.muted : t.text),
    fontSize: px,
    lineHeight: Math.round(px * (rtl ? 1.6 : 1.45)),
    // Latin text (names, server replies) inside an Arabic layout still lines up on the right.
    ...(rtl ? { textAlign: "right" } : null),
    ...(mono ? { fontFamily: MONO } : font(w)),
    ...(label ? { textTransform: rtl ? "none" : "uppercase", letterSpacing: rtl ? 0 : 1.2 } : null),
  };
  return (
    <Text {...rest} style={[base, style]}>
      {children}
    </Text>
  );
}
