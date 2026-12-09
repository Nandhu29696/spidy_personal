import React, { useState } from "react";
import { Text, TextInput, View } from "react-native";

import { Body, Button, Card, styles } from "./basics";
import { useTheme } from "./theme";

export function SignInCard({ title, subtitle, onSignIn, footnote }: {
  title: string; subtitle: string; footnote?: string;
  onSignIn: (email: string, password: string, create: boolean) => Promise<void>;
}) {
  const t = useTheme();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState<"in" | "up" | null>(null);
  const [error, setError] = useState("");
  const go = async (create: boolean) => {
    setBusy(create ? "up" : "in");
    setError("");
    try {
      await onSignIn(email.trim(), password, create);
    } catch (e: any) {
      setError(e?.message ?? "Sign-in failed");
    } finally {
      setBusy(null);
    }
  };
  const input = { color: t.text, backgroundColor: t.panel2, borderColor: t.line, borderWidth: 1, borderRadius: 10, padding: 12, fontSize: 15 } as const;
  return (
    <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: 20, backgroundColor: t.bg }}>
      <Card style={{ width: "100%", maxWidth: 420, gap: 14 }}>
        <Text style={{ color: t.text, fontSize: 26, fontWeight: "900" }}>{title}</Text>
        <Body muted>{subtitle}</Body>
        <TextInput style={input} placeholder="Email" placeholderTextColor={t.muted} autoCapitalize="none" keyboardType="email-address" value={email} onChangeText={setEmail} accessibilityLabel="Email" />
        <TextInput style={input} placeholder="Password" placeholderTextColor={t.muted} secureTextEntry value={password} onChangeText={setPassword} onSubmitEditing={() => go(false)} accessibilityLabel="Password" />
        {error ? <Text style={{ color: t.expired }}>{error}</Text> : null}
        <View style={styles.row}>
          <Button label="Sign in" onPress={() => go(false)} busy={busy === "in"} disabled={!email || !password} />
          <Button label="Create account" kind="ghost" onPress={() => go(true)} busy={busy === "up"} disabled={!email || password.length < 8} />
        </View>
        {footnote ? <Body muted size={12}>{footnote}</Body> : null}
      </Card>
    </View>
  );
}
