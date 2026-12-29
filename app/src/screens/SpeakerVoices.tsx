// Another person's voice, trained in the app on the team's voice server (ADR 0052).
// The owner adds a speaker only with a recording of HER reading the consent line
// (the voice server checks it with Whisper) and attests that she agreed. Then she
// records takes, the owner picks a way to train (what the server can run), the
// card follows the job, plays a preview, and can make it the voice that reads
// SPIDY's replies. Removing it withdraws her consent and deletes her files on the
// server. Hidden unless the server turns in-app training on for this account.
import React, { useEffect, useState } from "react";
import { View } from "react-native";

import { playClip, resetPersonalVoice } from "../home/voice";
import { useI18n } from "../i18n";
import { canRecord, type Clip, type SpidyClient, SpidyError } from "../lib";
import { Button, Chip, Icon, styles, T, Tag, useTheme } from "../ui";
import { ConfirmInline, Empty, ErrorLine, Field, Row, useLoad, useToast } from "./kit";
import { LevelBar, useRecorder } from "./PersonalVoice";

type Route = {
  route: string; kind: string; min_seconds: number; languages: string[]; licence: string; gpu: boolean;
  available: boolean; unavailable_reason: string | null;
};
type Line = { id: string; category: string; text: string };
type Options = {
  available: boolean; reason?: string; is_mock?: boolean; owner_name?: string; routes?: Route[];
  consent?: { statement: string; spoken_line: string }; languages?: string[]; script?: Record<string, Line[]>;
  speaker_limit?: number; server?: { region: string; cross_border: boolean };
};
type Speaker = {
  id: string; display_name: string; relationship: string; language: string; state: string; route: string | null;
  active: boolean; failure_reason: string | null; takes: number; recorded_seconds: number;
  take_list?: { id: string; script_line_id: string | null; seconds: number }[];
  job?: { state: string; step: string | null; error: string | null } | null;
};

const S = "/me/voice/speakers";
const RELATIONS = ["partner", "spouse", "family", "friend"] as const;
const LANG_NAMES: Record<string, string> = { en: "English", ta: "தமிழ் (Tamil)", hi: "हिन्दी (Hindi)" };

const EN: Record<string, string> = {
  title: "Another person's voice",
  intro: "SPIDY can read your replies in the voice of someone close to you, trained on your voice server. She records her own consent and her own takes.",
  mock: "Mock voice server: training makes a tone, not a voice.",
  unavailable: "The voice server is not reachable right now.",
  none: "No voice added yet.",
  add: "Add a voice", cancel: "Cancel",
  displayName: "Name in SPIDY", displayHint: "e.g. Priya's voice",
  fullName: "Her full name", fullHint: "As she will say it in the consent line",
  relationship: "She is your", language: "Language she will record in",
  "rel.partner": "Partner", "rel.spouse": "Spouse", "rel.family": "Family", "rel.friend": "Friend",
  statement: "What she agrees to", readAloud: "She reads this aloud, in her own voice",
  record: "Record her consent", recordAgain: "Record again", stop: "Stop", recorded: "Recorded {s} s",
  attest: "She agreed to this, and the recording is her own voice",
  transfer: "Her recordings will be kept on a server in {region}, outside the UAE. I accept this for her.",
  save: "Add her voice", added: "Her consent was checked and saved",
  "state.collecting": "Recording", "state.training": "Training", "state.ready": "Ready",
  "state.failed": "Training failed", active: "Reads your replies",
  meter: "{s} s recorded · {n} takes",
  takes: "Record takes", closeTakes: "Close", lineOf: "Line {n} of {total}",
  free: "Ask her to speak naturally in {lang} for 5 to 20 seconds: a story, her day, anything.",
  recordTake: "Record", stopAndSend: "Stop and send", nextLine: "Next line",
  takeOk: "Kept: {s} s", takeList: "Takes", noTakes: "No takes yet.", deleteTake: "Delete",
  train: "Train", howToTrain: "How to train",
  "kind.zero-shot": "Instant copy, no training", "kind.instant": "Instant clone (sends her audio to the provider)",
  "kind.fine-tune": "Fine-tune (best quality, needs a GPU)", "kind.mock": "Mock",
  needs: "Needs {m} of her speech", gpu: "GPU",
  start: "Start training", trainingStep: "Training on the voice server: {step}",
  "step.prepare": "cleaning and checking her takes", "step.train": "training the model (this can take hours)",
  "step.create": "building the voice", "step.test": "testing the voice", "step.null": "waiting its turn",
  preview: "Play a sample", previewWeb: "Samples play in the web app for now.",
  use: "Use for replies", used: "SPIDY will read your replies in this voice",
  remove: "Remove", removeConfirm: "Remove {name}? Her consent is withdrawn and all her recordings and the voice are deleted from the voice server.",
  removed: "Removed. Her recordings were deleted from the voice server.",
  label: "AI voice", recordWeb: "Recording works in the web app for now.",
  "err.consent_not_heard": "The voice server did not hear the consent line. Ask her to read it again, exactly as written.",
  "err.cross_border_required": "Accept where her recordings will be kept first.",
  "err.voice_speaker_limit": "You can keep up to two voices. Remove one first.",
  "err.voice_needs_more_audio": "Record more takes first: {have} s of {need} s.",
  "err.voice_route_unavailable": "That way of training is not available on the voice server.",
  "err.recording_unusable": "That recording could not be used ({reasons}). Record it again somewhere quiet.",
  "err.recording_duplicate": "That take was already sent.",
  "err.voice_engine_unavailable": "The voice server is not available right now.",
  "err.voice_consent_revoked": "Her consent is no longer in force on the voice server.",
  "err.microphone": "The microphone could not start. Allow it in the browser.",
};

const AR: Record<string, string> = {
  title: "صوت شخص آخر",
  intro: "يمكن لـ SPIDY أن يقرأ ردودك بصوت شخص قريب منك، يُدرَّب على خادم الصوت الخاص بك. هي من تسجّل موافقتها وتسجيلاتها بنفسها.",
  mock: "خادم صوت تجريبي: التدريب يُنتج نغمة وليس صوتًا.",
  unavailable: "خادم الصوت غير متاح الآن.",
  none: "لم تتم إضافة صوت بعد.",
  add: "إضافة صوت", cancel: "إلغاء",
  displayName: "الاسم في SPIDY", displayHint: "مثل: صوت بريا",
  fullName: "اسمها الكامل", fullHint: "كما ستنطقه في جملة الموافقة",
  relationship: "هي بالنسبة لك", language: "اللغة التي ستسجّل بها",
  "rel.partner": "شريكة", "rel.spouse": "زوجة", "rel.family": "العائلة", "rel.friend": "صديقة",
  statement: "ما توافق عليه", readAloud: "تقرأ هذا بصوت عالٍ، بصوتها هي",
  record: "سجّل موافقتها", recordAgain: "سجّل مرة أخرى", stop: "إيقاف", recorded: "تم التسجيل {s} ث",
  attest: "وافقت على ذلك، والتسجيل بصوتها هي",
  transfer: "ستُحفظ تسجيلاتها على خادم في {region} خارج الإمارات. أقبل ذلك نيابة عنها.",
  save: "أضف صوتها", added: "تم التحقق من موافقتها وحفظها",
  "state.collecting": "قيد التسجيل", "state.training": "قيد التدريب", "state.ready": "جاهز",
  "state.failed": "فشل التدريب", active: "يقرأ ردودك",
  meter: "{s} ث مسجّلة · {n} تسجيلات",
  takes: "سجّل مقاطع", closeTakes: "إغلاق", lineOf: "السطر {n} من {total}",
  free: "اطلب منها أن تتحدث بشكل طبيعي بـ {lang} لمدة 5 إلى 20 ثانية.",
  recordTake: "تسجيل", stopAndSend: "إيقاف وإرسال", nextLine: "السطر التالي",
  takeOk: "تم الحفظ: {s} ث", takeList: "المقاطع", noTakes: "لا توجد مقاطع بعد.", deleteTake: "حذف",
  train: "تدريب", howToTrain: "طريقة التدريب",
  "kind.zero-shot": "نسخة فورية دون تدريب", "kind.instant": "استنساخ فوري (يرسل صوتها إلى المزوّد)",
  "kind.fine-tune": "تدريب دقيق (أفضل جودة، يحتاج GPU)", "kind.mock": "تجريبي",
  needs: "يحتاج {m} من كلامها", gpu: "GPU",
  start: "ابدأ التدريب", trainingStep: "التدريب على خادم الصوت: {step}",
  "step.prepare": "تنظيف مقاطعها وفحصها", "step.train": "تدريب النموذج (قد يستغرق ساعات)",
  "step.create": "بناء الصوت", "step.test": "اختبار الصوت", "step.null": "في الانتظار",
  preview: "تشغيل عيّنة", previewWeb: "العيّنات تعمل في تطبيق الويب حاليًا.",
  use: "استخدمه للردود", used: "سيقرأ SPIDY ردودك بهذا الصوت",
  remove: "إزالة", removeConfirm: "إزالة {name}؟ تُسحب موافقتها وتُحذف كل تسجيلاتها والصوت من خادم الصوت.",
  removed: "تمت الإزالة. حُذفت تسجيلاتها من خادم الصوت.",
  label: "صوت ذكاء اصطناعي", recordWeb: "التسجيل يعمل في تطبيق الويب حاليًا.",
  "err.consent_not_heard": "لم يسمع خادم الصوت جملة الموافقة. اطلب منها قراءتها مرة أخرى كما هي.",
  "err.cross_border_required": "اقبل أولًا مكان حفظ تسجيلاتها.",
  "err.voice_speaker_limit": "يمكنك الاحتفاظ بصوتين فقط. أزل واحدًا أولًا.",
  "err.voice_needs_more_audio": "سجّل مقاطع أكثر أولًا: {have} ث من {need} ث.",
  "err.voice_route_unavailable": "طريقة التدريب هذه غير متاحة على خادم الصوت.",
  "err.recording_unusable": "تعذّر استخدام التسجيل ({reasons}). سجّله مرة أخرى في مكان هادئ.",
  "err.recording_duplicate": "تم إرسال هذا المقطع من قبل.",
  "err.voice_engine_unavailable": "خادم الصوت غير متاح الآن.",
  "err.voice_consent_revoked": "لم تعد موافقتها سارية على خادم الصوت.",
  "err.microphone": "تعذّر تشغيل الميكروفون. اسمح به في المتصفح.",
};

function useStrings() {
  const { lang } = useI18n();
  const table = lang === "ar" ? AR : EN;
  return (key: string, vars: Record<string, string | number> = {}) =>
    (table[key] ?? EN[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
}

type Tr = ReturnType<typeof useStrings>;

function problem(e: any, s: Tr): string {
  if (e instanceof SpidyError && e.code) {
    const p: any = e.problem ?? {};
    if (e.code === "voice_needs_more_audio") return s("err.voice_needs_more_audio", { have: p.recorded_seconds ?? 0, need: p.needed_seconds ?? 0 });
    if (e.code === "recording_unusable") return s("err.recording_unusable", { reasons: (p.quality?.reasons ?? []).join(", ") });
    if (e.code === "voice_route_unavailable" && e.message) return e.message;
    const k = `err.${e.code}`;
    if (EN[k]) return s(k);
  }
  return e?.message ?? String(e);
}

const minutes = (sec: number) => (sec >= 60 ? `${Math.round(sec / 60)} min` : `${sec} s`);

export function SpeakerVoices({ client }: { client: SpidyClient }) {
  const t = useTheme();
  const s = useStrings();
  const opts = useLoad(() => client.get<Options>(`${S}/options`), [client]);
  const o = opts.data;
  const list = useLoad(() => (o?.available ? client.get<Speaker[]>(S) : Promise.resolve([] as Speaker[])), [client, o?.available]);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);

  if (!o || (!o.available && o.reason !== "voice_engine_unavailable")) return null;
  const speakers = list.data ?? [];
  const full = speakers.length >= (o.speaker_limit ?? 2);
  return (
    <View style={{ gap: 8, borderTopColor: t.line, borderTopWidth: 1, paddingTop: 12 }}>
      <View style={[styles.row, { gap: 8 }]}>
        <Icon name="record-voice-over" size={18} color={t.muted} />
        <T w={700} size={15} style={{ flex: 1 }}>{s("title")}</T>
        <Tag label={s("label")} color={t.muted} />
      </View>
      {!o.available ? <T size={13} muted>{s("unavailable")}</T> : (
        <>
          <T size={13} muted>{s("intro")}</T>
          {o.is_mock ? <T size={12} muted>{s("mock")}</T> : null}
          {list.data && speakers.length === 0 && !adding ? <Empty icon="graphic-eq" text={s("none")} /> : null}
          {speakers.map((sp) => (
            <SpeakerRow key={sp.id} client={client} o={o} sp={sp} open={open === sp.id}
              onToggle={() => setOpen(open === sp.id ? null : sp.id)} onChange={list.reload} />
          ))}
          {adding
            ? <AddSpeaker client={client} o={o} onDone={() => { setAdding(false); void list.reload(); }} onCancel={() => setAdding(false)} />
            : <Button small kind="ghost" icon="person-add" label={s("add")} disabled={full} onPress={() => setAdding(true)} />}
          <ErrorLine text={list.error} />
        </>
      )}
    </View>
  );
}

function AddSpeaker({ client, o, onDone, onCancel }: { client: SpidyClient; o: Options; onDone: () => void; onCancel: () => void }) {
  const s = useStrings();
  const toast = useToast();
  const [display, setDisplay] = useState("");
  const [fullName, setFullName] = useState("");
  const [relation, setRelation] = useState<string>("partner");
  const [language, setLanguage] = useState("en");
  const [attest, setAttest] = useState(false);
  const [transfer, setTransfer] = useState(false);
  const [clip, setClip] = useState<Clip | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mic = useRecorder(() => setError(s("err.microphone")));
  const fill = (x: string) => x.replace("{full_name}", fullName.trim() || "…").replace("{owner}", o.owner_name ?? "…");
  const crossBorder = !!o.server?.cross_border;

  const save = async () => {
    if (!clip) return;
    setBusy(true);
    setError(null);
    try {
      await client.send("POST", S, {
        display_name: display.trim(), full_name: fullName.trim(), relationship: relation, language,
        attest: true, accept_transfer: transfer, consent: { mime_type: "audio/wav", base64: clip.base64 },
      });
      toast({ text: s("added") });
      onDone();
    } catch (e: any) {
      setError(problem(e, s));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ gap: 8 }}>
      <Field label={s("displayName")} value={display} onChange={setDisplay} placeholder={s("displayHint")} testId="speaker-display" />
      <Field label={s("fullName")} value={fullName} onChange={setFullName} placeholder={s("fullHint")} testId="speaker-full-name" />
      <T w={700} size={12} muted>{s("relationship")}</T>
      <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
        {RELATIONS.map((r) => <Chip key={r} label={s(`rel.${r}`)} selected={relation === r} onPress={() => setRelation(r)} />)}
      </View>
      <T w={700} size={12} muted>{s("language")}</T>
      <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
        {(o.languages ?? ["en"]).map((l) => <Chip key={l} label={LANG_NAMES[l] ?? l} selected={language === l} onPress={() => setLanguage(l)} />)}
      </View>
      <T w={700} size={12} muted label>{s("statement")}</T>
      <T size={14}>{fill(o.consent?.statement ?? "")}</T>
      <T w={700} size={12} muted label>{s("readAloud")}</T>
      <T size={15} w={600} style={{ fontStyle: "italic" }}>“{fill(o.consent?.spoken_line ?? "")}”</T>
      {!canRecord() ? <T size={13} muted>{s("recordWeb")}</T> : (
        <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
          {mic.recording
            ? <Button small kind="ghost" icon="stop" label={s("stop")} onPress={async () => setClip(await mic.stop())} />
            : <Button small kind="ghost" icon="mic" label={clip ? s("recordAgain") : s("record")} disabled={!fullName.trim()}
                onPress={async () => { setError(null); setClip(null); await mic.start(); }} />}
          {mic.recording ? <LevelBar level={mic.level} /> : null}
          {clip ? <T size={13} muted>{s("recorded", { s: clip.seconds.toFixed(1) })}</T> : null}
        </View>
      )}
      <Chip label={`${attest ? "☑" : "☐"} ${s("attest")}`} selected={attest} onPress={() => setAttest(!attest)} />
      {crossBorder
        ? <Chip label={`${transfer ? "☑" : "☐"} ${s("transfer", { region: o.server?.region ?? "" })}`} selected={transfer} onPress={() => setTransfer(!transfer)} />
        : null}
      <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
        <Button small icon="verified-user" label={s("save")} busy={busy} onPress={save}
          disabled={!clip || !attest || (crossBorder && !transfer) || !display.trim() || !fullName.trim() || !!mic.recording} />
        <Button small kind="ghost" label={s("cancel")} onPress={onCancel} disabled={busy} />
      </View>
      <ErrorLine text={error} />
    </View>
  );
}

function SpeakerRow({ client, o, sp, open, onToggle, onChange }: {
  client: SpidyClient; o: Options; sp: Speaker; open: boolean; onToggle: () => void; onChange: () => void;
}) {
  const t = useTheme();
  const s = useStrings();
  const toast = useToast();
  const [live, setLive] = useState<Speaker>(sp);
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setLive(sp), [sp]);

  // While it trains, ask the server every few seconds how the job is going.
  useEffect(() => {
    if (live.state !== "training") return;
    const timer = setInterval(async () => {
      try {
        const next = await client.get<Speaker>(`${S}/${sp.id}/job`);
        setLive(next);
        if (next.state !== "training") {
          clearInterval(timer);
          resetPersonalVoice();
          onChange();
        }
      } catch {
        // a missed poll is retried on the next tick
      }
    }, 4000);
    return () => clearInterval(timer);
  }, [live.state, sp.id, client]);

  const act = async (work: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    setError(null);
    try {
      await work();
      if (done) toast({ text: done });
    } catch (e: any) {
      setError(problem(e, s));
    } finally {
      setBusy(false);
    }
  };
  const color = live.state === "ready" ? t.ok : live.state === "failed" ? t.expired : t.text;
  const canRecordTakes = live.state !== "training";

  return (
    <View style={{ gap: 8 }}>
      <Row lead={<Icon name="graphic-eq" size={19} color={t.muted} />} title={live.display_name}
        sub={[s(`state.${live.state}`), LANG_NAMES[live.language] ?? live.language, s("meter", { s: Math.round(live.recorded_seconds), n: live.takes })].join(" · ")}
        trail={<View style={[styles.row, { gap: 8 }]}>
          {live.active ? <Tag label={s("active")} color={t.ok} /> : <Tag label={s(`state.${live.state}`)} color={color} />}
        </View>} />
      {live.state === "training" ? (
        <T size={13} muted>{s("trainingStep", { step: s(`step.${live.job?.step ?? "null"}`) })}</T>
      ) : null}
      {live.state === "failed" && live.failure_reason ? <T size={13} color={t.expired}>{live.failure_reason}</T> : null}
      <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
        {canRecordTakes ? <Button small kind="ghost" icon={open ? "expand-less" : "mic"} label={open ? s("closeTakes") : s("takes")} onPress={onToggle} disabled={busy} /> : null}
        {live.state === "ready" ? (
          <Button small kind="ghost" icon="play-arrow" label={s("preview")} disabled={busy} onPress={() => act(async () => {
            const out = await client.send<{ mime_type: string; base64: string }>("POST", `${S}/${sp.id}/preview`, {});
            if (!(await playClip(out.mime_type, out.base64))) toast({ text: s("previewWeb") });
          })} />
        ) : null}
        {live.state === "ready" && !live.active ? (
          <Button small kind="ghost" icon="record-voice-over" label={s("use")} disabled={busy} onPress={() => act(async () => {
            await client.send("POST", `${S}/${sp.id}/use`);
            resetPersonalVoice();
            onChange();
          }, s("used"))} />
        ) : null}
        <Button small kind="ghost" icon="delete-outline" label={s("remove")} disabled={busy} onPress={() => setRemoving(true)} />
      </View>
      {removing ? (
        <ConfirmInline text={s("removeConfirm", { name: live.display_name })} busy={busy} onCancel={() => setRemoving(false)}
          onConfirm={() => act(async () => {
            await client.send("DELETE", `${S}/${sp.id}`);
            setRemoving(false);
            resetPersonalVoice();
            onChange();
          }, s("removed"))} />
      ) : null}
      {open && canRecordTakes ? <Takes client={client} o={o} sp={live} onChange={(x) => { setLive(x); onChange(); }} /> : null}
      {open && canRecordTakes ? <TrainPanel client={client} o={o} sp={live} onStarted={(x) => setLive(x)} /> : null}
      <ErrorLine text={error} />
    </View>
  );
}

function Takes({ client, o, sp, onChange }: { client: SpidyClient; o: Options; sp: Speaker; onChange: (sp: Speaker) => void }) {
  const t = useTheme();
  const s = useStrings();
  const detail = useLoad(() => client.get<Speaker>(`${S}/${sp.id}`), [client, sp.id, sp.takes]);
  const [index, setIndex] = useState(0);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const mic = useRecorder(() => setError(s("err.microphone")));
  const lines = o.script?.[sp.language] ?? [];
  const done = new Set((detail.data?.take_list ?? []).map((x) => x.script_line_id));
  const firstOpen = Math.max(0, lines.findIndex((l) => !done.has(l.id)));
  const at = lines.length ? (index || firstOpen) % lines.length : 0;
  const line = lines[at];

  const send = async () => {
    const clip = await mic.stop();
    if (!clip) return;
    setBusy(true);
    try {
      const res = await client.send<{ take: { seconds: number }; speaker: Speaker }>("POST", `${S}/${sp.id}/takes`, {
        script_line_id: line?.id ?? null, audio: { mime_type: "audio/wav", base64: clip.base64 },
      });
      setNote(s("takeOk", { s: res.take.seconds.toFixed(1) }));
      setIndex(0);
      onChange(res.speaker);
    } catch (e: any) {
      setError(problem(e, s));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ gap: 8, borderColor: t.line, borderWidth: 1, borderRadius: t.radiusInner, padding: 12 }}>
      {line ? (
        <>
          <T w={700} size={12} muted label>{s("lineOf", { n: at + 1, total: lines.length })}</T>
          <T size={15} w={600} style={{ fontStyle: "italic" }}>“{line.text}”</T>
        </>
      ) : <T size={14}>{s("free", { lang: LANG_NAMES[sp.language] ?? sp.language })}</T>}
      {!canRecord() ? <T size={13} muted>{s("recordWeb")}</T> : (
        <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
          {mic.recording
            ? <Button small kind="ghost" icon="stop" label={s("stopAndSend")} onPress={send} />
            : <Button small kind="ghost" icon="mic" label={s("recordTake")} busy={busy}
                onPress={async () => { setError(null); setNote(null); await mic.start(); }} />}
          {mic.recording ? <LevelBar level={mic.level} /> : null}
          {!mic.recording && line ? <Button small kind="ghost" icon="skip-next" label={s("nextLine")} disabled={busy}
            onPress={() => setIndex(at + 1)} /> : null}
        </View>
      )}
      {note ? <View style={[styles.row, { gap: 8 }]}><Icon name="check-circle" size={17} color={t.ok} /><T size={13}>{note}</T></View> : null}
      <T w={700} size={12} muted label>{s("takeList")}</T>
      {detail.data && !detail.data.take_list?.length ? <T size={13} muted>{s("noTakes")}</T> : null}
      {(detail.data?.take_list ?? []).map((x, k) => (
        <Row key={x.id} first={k === 0} lead={<Icon name="check-circle" size={18} color={t.ok} />}
          title={`${x.seconds.toFixed(1)} s`} sub={x.script_line_id ?? ""}
          trail={<Button small kind="ghost" icon="delete-outline" label={s("deleteTake")} onPress={async () => {
            setError(null);
            try {
              await client.send("DELETE", `${S}/${sp.id}/takes/${x.id}`);
              onChange(await client.get<Speaker>(`${S}/${sp.id}`));
            } catch (e: any) {
              setError(problem(e, s));
            }
          }} />} />
      ))}
      <ErrorLine text={error ?? detail.error} />
    </View>
  );
}

function TrainPanel({ client, o, sp, onStarted }: { client: SpidyClient; o: Options; sp: Speaker; onStarted: (sp: Speaker) => void }) {
  const t = useTheme();
  const s = useStrings();
  const routes = (o.routes ?? []).filter((r) => !r.languages.length || r.languages.includes(sp.language));
  const [pick, setPick] = useState<string | null>(routes.find((r) => r.available)?.route ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chosen = routes.find((r) => r.route === pick);
  const enough = !!chosen && sp.recorded_seconds >= chosen.min_seconds;

  return (
    <View style={{ gap: 8 }}>
      <T w={700} size={12} muted label>{s("howToTrain")}</T>
      {routes.map((r) => (
        <Row key={r.route} lead={<Icon name={pick === r.route ? "radio-button-checked" : "radio-button-unchecked"} size={19}
          color={r.available ? t.accent : t.muted} />}
          title={`${r.route} · ${s(`kind.${r.kind}`)}`}
          sub={[s("needs", { m: minutes(r.min_seconds) }), r.licence, r.available ? null : r.unavailable_reason].filter(Boolean).join(" · ")}
          onPress={r.available ? () => setPick(r.route) : undefined} />
      ))}
      <Button small icon="model-training" label={s("start")} busy={busy} disabled={!chosen?.available || !enough}
        onPress={async () => {
          setBusy(true);
          setError(null);
          try {
            onStarted(await client.send<Speaker>("POST", `${S}/${sp.id}/train`, { route: pick }));
          } catch (e: any) {
            setError(problem(e, s));
          } finally {
            setBusy(false);
          }
        }} />
      {chosen && !enough
        ? <T size={12} muted>{s("err.voice_needs_more_audio", { have: Math.round(sp.recorded_seconds), need: chosen.min_seconds })}</T>
        : null}
      <ErrorLine text={error} />
    </View>
  );
}
