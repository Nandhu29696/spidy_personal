import { loadAsync, useFonts } from "expo-font";
import { SessionProvider } from "../lib";
import { I18nProvider, useI18n } from "../i18n";
import { ARABIC_FONTS, FONT_ASSETS, LATIN_FONTS, ThemeProvider, useTheme } from "../ui";
import { DarkTheme, DefaultTheme, Stack, ThemeProvider as NavigationTheme } from "expo-router";
import { StatusBar } from "expo-status-bar";
import React, { useEffect, useMemo } from "react";
import { ActivityIndicator, Platform, View } from "react-native";

// "same-origin": the web build is served by the backend itself (hosted).
// Unset: local development (phones reach this through adb reverse).
const CONFIGURED = process.env.EXPO_PUBLIC_SPIDY_API_URL;
const API_BASE = CONFIGURED === "same-origin" ? "" : (CONFIGURED ?? "http://127.0.0.1:8001");

const WEB = Platform.OS === "web";

/** The screens. The router paints its own background behind each one, so it gets the theme's colours too. */
function Screens() {
  const t = useTheme();
  const navigation = useMemo(() => {
    const base = t.dark ? DarkTheme : DefaultTheme;
    return { ...base, colors: { ...base.colors, background: t.bg, card: t.panel, text: t.text, border: t.line, primary: t.accent } };
  }, [t]);
  return (
    <>
      <StatusBar style={t.dark ? "light" : "dark"} />
      <Directional>
        <NavigationTheme value={navigation}>
          <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: t.bg } }} />
        </NavigationTheme>
      </Directional>
    </>
  );
}

/** While a phone loads its fonts. */
function Starting() {
  const t = useTheme();
  return (
    <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: t.bg }}>
      <ActivityIndicator color={t.accent} />
    </View>
  );
}

/** Mirrors the whole layout for Arabic: rows, start/end paddings and text. */
function Directional({ children }: { children: React.ReactNode }) {
  const { rtl } = useI18n();
  const t = useTheme();
  useEffect(() => {
    if (WEB && rtl) loadAsync(ARABIC_FONTS).catch(() => {}); // until then, and if it fails, the system's Arabic font shows
  }, [rtl]);
  return <View style={{ flex: 1, direction: rtl ? "rtl" : "ltr", backgroundColor: t.bg }}>{children}</View>;
}

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts(WEB ? LATIN_FONTS : FONT_ASSETS);
  // The web app starts while its fonts download, so nobody waits for them;
  // phones have the fonts inside the app and load them at once.
  if (!WEB && !fontsLoaded && !fontError) return <ThemeProvider><Starting /></ThemeProvider>;
  return (
    <ThemeProvider>
      <I18nProvider>
        <SessionProvider baseUrl={API_BASE} namespace="spidy.personal" deviceName={Platform.OS === "web" ? "SPIDY Personal (web)" : "SPIDY Personal (phone)"}>
          <Screens />
        </SessionProvider>
      </I18nProvider>
    </ThemeProvider>
  );
}
