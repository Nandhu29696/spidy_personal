import { loadAsync, useFonts } from "expo-font";
import { SessionProvider } from "../lib";
import { I18nProvider, useI18n } from "../i18n";
import { ARABIC_FONTS, FONT_ASSETS, LATIN_FONTS, personalTheme, ThemeProvider } from "../ui";
import { DarkTheme, Stack, ThemeProvider as NavigationTheme } from "expo-router";
import { StatusBar } from "expo-status-bar";
import React, { useEffect } from "react";
import { ActivityIndicator, Platform, View } from "react-native";

// "same-origin": the web build is served by the backend itself (hosted).
// Unset: local development (phones reach this through adb reverse).
const CONFIGURED = process.env.EXPO_PUBLIC_SPIDY_API_URL;
const API_BASE = CONFIGURED === "same-origin" ? "" : (CONFIGURED ?? "http://127.0.0.1:8001");

const WEB = Platform.OS === "web";

// The router paints its own background behind every screen; its default is light grey.
const NAVIGATION = { ...DarkTheme, colors: { ...DarkTheme.colors, background: personalTheme.bg, card: personalTheme.panel,
  text: personalTheme.text, border: personalTheme.line, primary: personalTheme.accent } };

/** Mirrors the whole layout for Arabic: rows, start/end paddings and text. */
function Directional({ children }: { children: React.ReactNode }) {
  const { rtl } = useI18n();
  useEffect(() => {
    if (WEB && rtl) loadAsync(ARABIC_FONTS).catch(() => {}); // until then, and if it fails, the system's Arabic font shows
  }, [rtl]);
  return <View style={{ flex: 1, direction: rtl ? "rtl" : "ltr", backgroundColor: personalTheme.bg }}>{children}</View>;
}

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts(WEB ? LATIN_FONTS : FONT_ASSETS);
  // The web app starts while its fonts download, so nobody waits for them;
  // phones have the fonts inside the app and load them at once.
  if (!WEB && !fontsLoaded && !fontError) {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: personalTheme.bg }}>
        <ActivityIndicator color={personalTheme.accent} />
      </View>
    );
  }
  return (
    <ThemeProvider theme={personalTheme}>
      <I18nProvider>
        <SessionProvider baseUrl={API_BASE} namespace="spidy.personal" deviceName={Platform.OS === "web" ? "SPIDY Personal (web)" : "SPIDY Personal (phone)"}>
          <StatusBar style="light" />
          <Directional>
            <NavigationTheme value={NAVIGATION}>
              <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: personalTheme.bg } }} />
            </NavigationTheme>
          </Directional>
        </SessionProvider>
      </I18nProvider>
    </ThemeProvider>
  );
}
