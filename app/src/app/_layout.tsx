import { SessionProvider } from "../lib";
import { personalTheme, ThemeProvider } from "../ui";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import React from "react";
import { Platform } from "react-native";

// "same-origin": the web build is served by the backend itself (hosted).
// Unset: local development (phones reach this through adb reverse).
const CONFIGURED = process.env.EXPO_PUBLIC_SPIDY_API_URL;
const API_BASE = CONFIGURED === "same-origin" ? "" : (CONFIGURED ?? "http://127.0.0.1:8001");

export default function RootLayout() {
  return (
    <ThemeProvider theme={personalTheme}>
      <SessionProvider baseUrl={API_BASE} namespace="spidy.personal" deviceName={Platform.OS === "web" ? "SPIDY Personal (web)" : "SPIDY Personal (phone)"}>
        <StatusBar style="dark" />
        <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: personalTheme.bg } }} />
      </SessionProvider>
    </ThemeProvider>
  );
}
