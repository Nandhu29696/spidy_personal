// Personal voice, V1 (ADR 0025, ADR 0041; docs/voice/). The owner reads the
// consent statement, types their name, records the spoken line and gives
// consent; then they can keep up to two draft voices. Recording takes,
// training and speaking come in V2 to V5. The server keeps the feature off
// unless it is turned on, and only synthetic voices may be used until the
// data gate (D-V2): the card says both.
import React, { useEffect, useRef, useState } from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import { canRecord, startRecording, type Clip, type Recording, type SpidyClient, SpidyError } from "../lib";
import { Button, Card, Icon, styles, T, Tag, useTheme } from "../ui";
import { ConfirmInline, Empty, ErrorLine, Field, Row, useLoad, useToast } from "./kit";

type Consent = {
  enabled: boolean;
  synthetic_only: boolean;
  statement: { version: string; text: string; spoken_line: string };
  voice_clone?: { granted: boolean; at: string | null };
  provider?: { name: string; is_mock: boolean };
};
type Profile = { id: string; name: string; state: string; languages: string[] };

const V = "/me/voice";

export function PersonalVoice({ client }: { client: SpidyClient }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const consent = useLoad(() => client.get<Consent>(`${V}/consent`), [client]);
  const c = consent.data;
  const granted = !!c?.voice_clone?.granted;
  return (
    <Card title={tr("voice.title")} icon="record-voice-over"
      right={c ? <Tag label={!c.enabled ? tr("privacy.off") : granted ? tr("voice.consented") : tr("voice.noConsent")}
        color={!c.enabled ? t.muted : granted ? t.ok : t.due} /> : undefined}>
      {!c ? <ErrorLine text={consent.error} /> : !c.enabled ? (
        <T size={14} muted>{tr("voice.off")}</T>
      ) : (
        <View style={{ gap: 12 }}>
          <View style={[styles.row, { alignItems: "flex-start" }]}>
            <Icon name="warning-amber" size={18} color={t.due} />
            <T size={13} style={{ flex: 1 }}>{tr("voice.syntheticOnly")}</T>
          </View>
          {c.provider?.is_mock ? <T size={12} muted>{tr("voice.mockProvider")}</T> : null}
          {granted
            ? <Profiles client={client} at={c.voice_clone?.at ?? null} onWithdrawn={consent.reload} />
            : <GiveConsent client={client} statement={c.statement} onGiven={consent.reload} />}
        </View>
      )}
    </Card>
  );
}

function problemText(e: any, tr: (k: string, v?: Record<string, string>) => string): string {
  if (e instanceof SpidyError && e.code) {
    if (e.code === "recording_unusable") {
      const reasons = ((e.problem?.quality as any)?.reasons ?? []) as string[];
      return tr("voice.err.recording_unusable", { reasons: reasons.map((r) => tr(`voice.reason.${r}`)).join(", ") });
    }
    const known = ["consent_name_mismatch", "consent_name_unknown", "consent_version_stale", "voice_profile_limit",
      "unsupported_audio", "recording_too_large"];
    if (known.includes(e.code)) return tr(`voice.err.${e.code}`);
  }
  return e?.message ?? tr("plan.failed");
}

function GiveConsent({ client, statement, onGiven }: {
  client: SpidyClient; statement: Consent["statement"]; onGiven: () => void;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const toast = useToast();
  const [name, setName] = useState("");
  const [clip, setClip] = useState<Clip | null>(null);
  const [recording, setRecording] = useState<Recording | null>(null);
  const [level, setLevel] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => () => {
    if (timer.current) clearInterval(timer.current);
    recording?.cancel();
  }, [recording]);

  const record = async () => {
    setError(null);
    setClip(null);
    try {
      const r = await startRecording();
      setRecording(r);
      timer.current = setInterval(() => setLevel(r.level()), 100);
    } catch (e: any) {
      setError(tr("voice.err.microphone"));
    }
  };
  const stop = async () => {
    if (!recording) return;
    if (timer.current) clearInterval(timer.current);
    try {
      setClip(await recording.stop());
    } catch {
      setError(tr("voice.err.microphone"));
    } finally {
      setRecording(null);
      setLevel(0);
    }
  };
  const give = async () => {
    if (!clip) return;
    setBusy(true);
    setError(null);
    try {
      await client.send("POST", `${V}/consent`, {
        version: statement.version, purpose: "voice_clone", typed_name: name,
        spoken: { mime_type: "audio/wav", base64: clip.base64 },
      });
      toast({ text: tr("voice.given") });
      onGiven();
    } catch (e: any) {
      setError(problemText(e, tr));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ gap: 10 }}>
      <T w={700} size={12} muted label>{tr("voice.statement")}</T>
      <T size={14}>{statement.text}</T>
      <Field label={tr("voice.typedName")} value={name} onChange={setName} placeholder={tr("voice.typedNameHint")} testId="voice-name" />
      <T w={700} size={12} muted label>{tr("voice.readAloud")}</T>
      <T size={15} w={600} style={{ fontStyle: "italic" }}>“{statement.spoken_line}”</T>
      {!canRecord() ? <T size={13} muted>{tr("voice.recordWebOnly")}</T> : (
        <View style={[styles.row, { gap: 10, flexWrap: "wrap" }]}>
          {recording
            ? <Button small icon="stop" label={tr("voice.stop")} onPress={stop} />
            : <Button small kind="ghost" icon="mic" label={clip ? tr("voice.recordAgain") : tr("voice.record")} onPress={record} />}
          {recording ? (
            <View accessibilityLabel={tr("voice.level")} style={{ width: 120, height: 8, borderRadius: 4, backgroundColor: t.panel2 }}>
              <View style={{ width: `${Math.round(level * 100)}%`, height: 8, borderRadius: 4, backgroundColor: t.accent }} />
            </View>
          ) : null}
          {clip ? <T size={13} muted>{tr("voice.recorded", { s: clip.seconds.toFixed(1) })}</T> : null}
        </View>
      )}
      <Button small icon="verified-user" label={tr("voice.give")} busy={busy}
        disabled={!clip || !name.trim() || !!recording} onPress={give} />
      <ErrorLine text={error} />
    </View>
  );
}

function Profiles({ client, at, onWithdrawn }: { client: SpidyClient; at: string | null; onWithdrawn: () => void }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const toast = useToast();
  const list = useLoad(() => client.get<Profile[]>(`${V}/profiles`), [client]);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [withdrawing, setWithdrawing] = useState(false);

  const act = async (work: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    setError(null);
    try {
      await work();
      if (done) toast({ text: done });
    } catch (e: any) {
      setError(problemText(e, tr));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ gap: 10 }}>
      <T size={13} muted>{tr("voice.consentedOn", { date: at ? at.slice(0, 10) : "" })}</T>
      <T w={700} size={12} muted label>{tr("voice.profiles")}</T>
      {list.data && list.data.length === 0 ? <Empty icon="graphic-eq" text={tr("voice.noProfiles")} /> : null}
      {(list.data ?? []).map((p, k) => (
        <View key={p.id}>
          <Row first={k === 0} lead={<Icon name="graphic-eq" size={19} color={t.violet} />} title={p.name}
            sub={[tr(`voice.state.${p.state}`), p.languages.join(", ").toUpperCase()].join(" · ")}
            trail={<Button small kind="ghost" icon="delete-outline" label={tr("voice.delete")}
              onPress={() => setDeleting(p.id)} disabled={busy} />} />
          {deleting === p.id ? (
            <ConfirmInline text={tr("voice.deleteConfirm", { name: p.name })} busy={busy} onCancel={() => setDeleting(null)}
              onConfirm={() => act(async () => {
                await client.send("DELETE", `${V}/profiles/${p.id}`);
                setDeleting(null);
                await list.reload();
              }, tr("voice.deleted"))} />
          ) : null}
        </View>
      ))}
      <View style={[styles.row, { gap: 10, alignItems: "flex-end", flexWrap: "wrap" }]}>
        <Field label={tr("voice.newName")} value={name} onChange={setName} placeholder={tr("voice.newNameHint")} testId="voice-profile-name" />
        <Button small icon="add" label={tr("voice.create")} disabled={!name.trim() || busy} onPress={() => act(async () => {
          await client.send("POST", `${V}/profiles`, { name: name.trim(), languages: ["en"] });
          setName("");
          await list.reload();
        }, tr("voice.created"))} />
      </View>
      <T size={12} muted>{tr("voice.next")}</T>
      {withdrawing ? (
        <ConfirmInline text={tr("voice.withdrawConfirm")} busy={busy} onCancel={() => setWithdrawing(false)}
          onConfirm={() => act(async () => {
            await client.send("DELETE", `${V}/consent/voice_clone`);
            setWithdrawing(false);
            onWithdrawn();
          }, tr("voice.withdrawn"))} />
      ) : (
        <Button small kind="ghost" icon="block" label={tr("voice.withdraw")} onPress={() => setWithdrawing(true)} />
      )}
      <ErrorLine text={error ?? list.error} />
    </View>
  );
}
