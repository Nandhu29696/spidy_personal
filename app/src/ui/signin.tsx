import { useI18n } from "../i18n";
import { isPasskeyCancel, passkeysAvailable } from "../lib/passkey";
import React, { useState } from "react";
import { TextInput, View } from "react-native";

import { Button, Card, styles } from "./basics";
import { T, useFont } from "./text";
import { useTheme } from "./theme";
import { Logo, Wordmark } from "./visual";

export function SignInCard({ title, subtitle, onSignIn, onPasskey, footnote, notice }: {
  title: string; subtitle: string; footnote?: string;
  /** Why the user is here, e.g. their account was just closed (ADR 0032). */
  notice?: string | null;
  onSignIn: (email: string, password: string, create: boolean) => Promise<void>;
  /** Sign in with a passkey (ADR 0017); shown only where the platform can do it. */
  onPasskey?: () => Promise<void>;
}) {
  const t = useTheme();
  const font = useFont();
  const { t: tr, rtl, toggle } = useI18n();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState<"in" | "up" | "key" | null>(null);
  const [error, setError] = useState("");
  // Too many attempts (ADR 0059): say how long to wait, in the user's language.
  const message = (e: any) => e?.status === 429
    ? tr("signin.tooMany", { minutes: Math.max(1, Math.ceil((e?.retryAfter ?? 900) / 60)) })
    : e?.message ?? tr("signin.failed");
  const go = async (create: boolean) => {
    setBusy(create ? "up" : "in");
    setError("");
    try {
      await onSignIn(email.trim(), password, create);
    } catch (e: any) {
      setError(message(e));
    } finally {
      setBusy(null);
    }
  };
  const passkey = async () => {
    if (!onPasskey) return;
    setBusy("key");
    setError("");
    try {
      await onPasskey();
    } catch (e: any) {
      setError(isPasskeyCancel(e) ? tr("passkey.cancelled") : message(e));
    } finally {
      setBusy(null);
    }
  };
  const input = {
    color: t.text, backgroundColor: t.panel2, borderColor: t.lineStrong, borderWidth: 1, borderRadius: t.radiusControl,
    paddingHorizontal: 16, minHeight: 50, fontSize: 16, textAlign: rtl ? "right" : "left", ...font(500),
  } as const;
  return (
    <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: 16, backgroundColor: t.bg }}>
      <Card style={{ width: "100%", maxWidth: 440, gap: 16, padding: 24 }}>
        <View style={[styles.row, { gap: 8 }]}>
          <Logo size={48} />
          <Wordmark />
          <View style={{ flex: 1 }} />
          <Button small kind="ghost" label={tr("lang.other")} onPress={toggle} />
        </View>
        <T w={800} size={26} accessibilityRole="header">{title}</T>
        <T size={15} muted>{subtitle}</T>
        {notice ? (
          <View accessibilityRole="alert" style={{ borderRadius: t.radiusControl, borderWidth: 1, borderColor: t.lineStrong, backgroundColor: t.panel2, padding: 12 }}>
            <T size={14}>{notice}</T>
          </View>
        ) : null}
        <TextInput id="email" style={input} placeholder={tr("signin.email")} placeholderTextColor={t.muted} autoCapitalize="none" keyboardType="email-address"
          value={email} onChangeText={setEmail} accessibilityLabel={tr("signin.email")} />
        <TextInput id="password" style={input} placeholder={tr("signin.password")} placeholderTextColor={t.muted} secureTextEntry value={password}
          onChangeText={setPassword} onSubmitEditing={() => go(false)} accessibilityLabel={tr("signin.password")} />
        {error ? <T size={14} color={t.expired} accessibilityLiveRegion="polite">{error}</T> : null}
        <View style={[styles.row, { flexWrap: "wrap" }]}>
          <Button label={tr("signin.signIn")} onPress={() => go(false)} busy={busy === "in"} disabled={!email || !password} />
          <Button label={tr("signin.create")} kind="ghost" onPress={() => go(true)} busy={busy === "up"} disabled={!email || password.length < 8} />
        </View>
        {onPasskey && passkeysAvailable() ? (
          <Button label={tr("signin.passkey")} icon="fingerprint" kind="ghost" onPress={passkey} busy={busy === "key"} />
        ) : null}
        {footnote ? <T size={12} muted>{footnote}</T> : null}
      </Card>
    </View>
  );
}
