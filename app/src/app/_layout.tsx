import { useFonts } from "expo-font";
import { SessionProvider } from "../lib";
import { I18nProvider, useI18n } from "../i18n";
import { FONT_ASSETS, personalTheme, ThemeProvider } from "../ui";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import React from "react";
import { ActivityIndicator, Platform, View } from "react-native";

// "same-origin": the web build is served by the backend itself (hosted).
// Unset: local development (phones reach this through adb reverse).
const CONFIGURED = process.env.EXPO_PUBLIC_SPIDY_API_URL;
const API_BASE = CONFIGURED === "same-origin" ? "" : (CONFIGURED ?? "http://127.0.0.1:8001");

/** Mirrors the whole layout for Arabic: rows, start/end paddings and text. */
function Directional({ children }: { children: React.ReactNode }) {
  const { rtl } = useI18n();
  return <View style={{ flex: 1, direction: rtl ? "rtl" : "ltr", backgroundColor: personalTheme.bg }}>{children}</View>;
}

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts(FONT_ASSETS);
  if (!fontsLoaded && !fontError) {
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
            <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: personalTheme.bg } }} />
          </Directional>
        </SessionProvider>
      </I18nProvider>
    </ThemeProvider>
  );
}
