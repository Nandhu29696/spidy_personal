/**
 * The guided tour of the judge demo (ADR 0048, ADR 0050): every part of Home, then
 * each other screen (the tour opens it), and back to Home: what it is, how it works and what to try, read aloud by the device's own
 * text-to-speech voice (no recording, no cloned voice; it can be turned off).
 * A panel docked under the screen (beside nothing, over nothing) scrolls each part
 * into view on the web and rings it; it folds to one line when a question is asked. It opens once per device in the demo build, and again from the
 * demo banner. It only points and explains: every action is the person's tap.
 */
import React, { useEffect, useState } from "react";
import { Platform, Pressable, useWindowDimensions, View } from "react-native";

import { useI18n } from "../i18n";
import type { SpidyClient } from "../lib";
import { Button, hoverTitle, Icon, IconName, styles, T, tap, personalTheme, useTheme } from "../ui";
import { speak, stopSpeaking } from "./voice";

export type TourTab = "home" | "chat" | "docs" | "plan" | "money" | "more";

/** One stop of the tour: the screen it opens (Home unless named), the part it points at (a testID) and its icon. */
export const STOPS: { key: string; target: string | null; icon: IconName; tab?: TourTab }[] = [
  { key: "welcome", target: null, icon: "waving-hand" },
  { key: "brief", target: "brief", icon: "wb-sunny" },
  { key: "caught", target: "caught", icon: "account-tree" },
  { key: "approve", target: "caught-actions", icon: "verified-user" },
  { key: "learn", target: "noticed", icon: "auto-awesome" },
  { key: "ask", target: "ask", icon: "chat-bubble-outline" },
  { key: "documents", target: "documents", icon: "health-and-safety" },
  { key: "chat", target: "chat-box", icon: "forum", tab: "chat" },
  { key: "vault", target: "vault", icon: "folder-shared", tab: "docs" },
  { key: "plan", target: "plan", icon: "checklist", tab: "plan" },
  { key: "money", target: "budgets", icon: "savings", tab: "money" },
  { key: "more", target: "members", icon: "tune", tab: "more" },
  { key: "safe", target: "trust", icon: "shield" },
];
const LAST = STOPS.length - 1;

function element(testId: string): HTMLElement | null {
  if (Platform.OS !== "web" || typeof document === "undefined") return null;
  return document.querySelector(`[data-testid="${testId}"]`);
}

/** The box that scrolls this part. */
function scroller(el: HTMLElement): HTMLElement | null {
  let box = el.parentElement;
  while (box && !/auto|scroll/.test(getComputedStyle(box).overflowY)) box = box.parentElement;
  return box;
}

/** Scrolls a part of the screen into view: centred when it fits, from its top when it is taller than the space. */
export function showPart(testId: string): void {
  const el = element(testId);
  if (!el) return;
  const box = scroller(el);
  const fits = el.offsetHeight + 24 <= (box?.clientHeight ?? window.innerHeight);
  el.style.scrollMarginTop = "12px";
  el.scrollIntoView({ behavior: "smooth", block: testId === "chat-box" ? "nearest" : fits ? "center" : "start" });
}

/** Points at a part, waiting for it if its screen is only just opening or still loading. */
function pointAt(testId: string | null, ring: string): () => void {
  if (!testId || Platform.OS !== "web") return () => {};
  let undo: (() => void) | null = null;
  let place: number[] = [];
  let timer: ReturnType<typeof setTimeout> | undefined;
  const until = Date.now() + 6000;
  // Where the part is, its size, and the room round it. Scrolling changes none of these; data arriving does.
  const where = () => {
    const el = element(testId);
    if (!el) return place;
    const box = scroller(el);
    let top = 0;
    for (let at: HTMLElement | null = el; at; at = at.offsetParent as HTMLElement | null) top += at.offsetTop;
    return [top, el.offsetHeight, box?.scrollHeight ?? 0, box?.clientHeight ?? 0];
  };
  const look = () => {
    if (!undo) {
      undo = ringRound(testId, ring);
      place = where();
    } else if (where().some((n, i) => Math.abs(n - (place[i] ?? n)) > 8)) {
      showPart(testId);
      place = where();
    }
    if (Date.now() < until) timer = setTimeout(look, 150);
  };
  look();
  return () => {
    clearTimeout(timer);
    undo?.();
  };
}

/** Scrolls a part into view and draws a clean 2px line round it. Null when it is not on the screen yet. */
function ringRound(testId: string, ring: string): (() => void) | null {
  const el = element(testId);
  if (!el) return null;
  showPart(testId);
  const before = { outline: el.style.outline, offset: el.style.outlineOffset, radius: el.style.borderRadius };
  el.style.outline = `2px solid ${ring}`;
  el.style.outlineOffset = "2px";
  if (!before.radius) el.style.borderRadius = `${personalTheme.radius}px`;
  return () => {
    el.style.outline = before.outline;
    el.style.outlineOffset = before.offset;
    el.style.borderRadius = before.radius;
  };
}

/** Opens by itself once per device. */
export function useTour(client: SpidyClient, enabled: boolean) {
  const [step, setStep] = useState<number | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    client.noteSeen("tour").then((seen) => { if (alive && !seen) setStep(0); });
    return () => { alive = false; };
  }, [client, enabled]);
  const close = () => {
    stopSpeaking();
    setStep(null);
    void client.markNoteSeen("tour");
  };
  return { step, setStep, open: () => setStep(0), close };
}

export function Tour({ step, setStep, close, pending, made, onAsk, onTab, muted = false }: {
  step: number | null; setStep: (n: number) => void; close: () => void;
  /** Approvals waiting, and renewal packs made: the approval stop follows them. */
  pending: number; made: number; onAsk: (question: string) => void;
  /** Opens the screen a stop is about. */
  onTab: (tab: TourTab) => void;
  /** Home's Read aloud is off: the tour is silent too, until its own speaker is turned on. */
  muted?: boolean;
}) {
  const t = useTheme();
  const { t: tr, lang } = useI18n();
  const { width } = useWindowDimensions();
  const wide = width >= 900;
  const small = width < 480;
  const [voice, setVoice] = useState(!muted);
  /** The stop that was folded to one line, so an answer has the room. The next stop is open from its first
   *  drawing, so scrolling to its part already knows how much room there is. */
  const [foldedAt, setFoldedAt] = useState<number | null>(null);
  const folded = step !== null && foldedAt === step;
  const setFolded = (on: boolean) => setFoldedAt(on ? step : null);
  useEffect(() => {
    if (muted) stopSpeaking();
    setVoice(!muted);
  }, [muted]);
  const [madeAtStart, setMadeAtStart] = useState(made);
  const stop = step === null ? null : STOPS[step];
  const approving = stop?.key === "approve";
  const doneHere = approving && made > madeAtStart;
  const what = !stop ? "" : approving && doneHere ? tr("tour.approve.done") : approving && pending > 0 ? tr("tour.approve.pending") : tr(`tour.${stop.key}.what`);
  const how = stop && !(approving && (pending > 0 || doneHere)) ? tr(`tour.${stop.key}.how`) : "";
  const tryIt = stop && !(approving && (pending > 0 || doneHere)) ? tr(`tour.${stop.key}.try`) : "";
  const title = stop ? tr(`tour.${stop.key}.title`) : "";

  useEffect(() => {
    if (approving) setMadeAtStart(made);
    if (stop) onTab(stop.tab ?? "home");
    return stop ? pointAt(stop.target, t.accent) : undefined;
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (approving && pending > 0) return pointAt("approvals", t.accent);
    return undefined;
  }, [approving, pending]); // eslint-disable-line react-hooks/exhaustive-deps

  // Each stop is read aloud when it opens (and when the approval moves on).
  useEffect(() => {
    if (!stop || !voice) return;
    try {
      // A title has no full stop; add one so it is read as its own sentence.
      speak([title, what, how, tryIt].filter(Boolean).map((p) => (/[.!?؟»”]$/.test(p) ? p : `${p}.`)).join(" "));
    } catch {
      // No speech on this device: the words are on the panel.
    }
  }, [step, voice, what, lang]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => stopSpeaking(), []);

  if (step === null || !stop) return null;
  const toggleVoice = () => {
    if (voice) stopSpeaking();
    setVoice(!voice);
  };

  const next = step < LAST
    ? <Button small label={step === 0 ? tr("tour.start") : tr("tour.next")} onPress={() => setStep(step + 1)} />
    : <Button small label={tr("tour.finish")} onPress={close} />;
  const foldLabel = tr(folded ? "tour.unfold" : "tour.fold");
  const words = { size: small ? 14 : 15, lineHeight: small ? 20 : 22 };

  // Part of the page's column, not an overlay: the screen gets shorter, so nothing on it is ever behind the panel.
  return (
    <View testID="tour" style={{ backgroundColor: t.bg, alignItems: "center", paddingHorizontal: small ? 8 : 12, paddingTop: 8, paddingBottom: small ? 8 : 12 }}>
      <View style={{ width: "100%", maxWidth: wide ? 1080 : 600, ...t.card, backgroundColor: t.raised, borderRadius: t.radius, borderWidth: 1,
        borderColor: t.accent, padding: small ? 12 : 16, gap: 8 }}>
        <View style={[styles.row, { gap: 8 }]}>
          <Icon name={stop.icon} size={18} color={t.muted} />
          <T w={700} size={12} muted label numberOfLines={1} style={{ flex: 1 }}>
            {step === 0 ? tr("tour.label") : folded ? `${step}/${LAST} · ${title}` : tr("tour.step", { n: step, of: LAST })}
          </T>
          {folded ? next : null}
          <Pressable ref={hoverTitle(foldLabel)} onPress={() => setFolded(!folded)} accessibilityRole="button" aria-expanded={!folded}
            accessibilityLabel={foldLabel} hitSlop={8} style={tap(20)}>
            <Icon name={folded ? "expand-less" : "expand-more"} size={20} color={t.muted} />
          </Pressable>
          <Pressable ref={hoverTitle(voice ? tr("tour.voiceOff") : tr("tour.voiceOn"))} onPress={toggleVoice} accessibilityRole="switch" aria-checked={voice}
            accessibilityLabel={voice ? tr("tour.voiceOff") : tr("tour.voiceOn")} hitSlop={8} style={tap(19)}>
            <Icon name={voice ? "volume-up" : "volume-off"} size={19} color={voice ? t.accent : t.muted} />
          </Pressable>
          <Pressable ref={hoverTitle(tr("tour.skip"))} onPress={close} accessibilityRole="button" accessibilityLabel={tr("tour.skip")} hitSlop={8} style={tap(18)}>
            <Icon name="close" size={18} color={t.muted} />
          </Pressable>
        </View>
        {folded ? null : (
          <>
            <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? 24 : 8 }}>
              <View style={{ flex: wide ? 1 : undefined, gap: 4 }}>
                <T w={800} size={small ? 16 : 18} accessibilityRole="header">{title}</T>
                <T size={words.size} style={{ lineHeight: words.lineHeight }} accessibilityLiveRegion="polite">{what}</T>
              </View>
              {how || tryIt ? (
                <View style={{ flex: wide ? 1 : undefined, gap: 8 }}>
                  {how ? (
                    <View style={[styles.row, { gap: 8, alignItems: "flex-start" }]}>
                      <Icon name="settings-suggest" size={16} color={t.muted} />
                      <T size={small ? 12 : 13} muted style={{ flex: 1, lineHeight: small ? 17 : 19 }}>{how}</T>
                    </View>
                  ) : null}
                  {tryIt ? (
                    <View style={[styles.row, { gap: 8, alignItems: "flex-start", backgroundColor: t.accentTint, borderRadius: t.radiusInner, paddingHorizontal: 8, paddingVertical: 8 }]}>
                      <Icon name="touch-app" size={16} color={t.muted} />
                      <T w={700} size={13} style={{ flex: 1, lineHeight: 18 }}>{tryIt}</T>
                    </View>
                  ) : null}
                </View>
              ) : null}
            </View>
            {stop.key === "ask" ? (
              <Button small kind="ghost" icon="chat-bubble-outline" label={tr("tour.question")}
                onPress={() => { setFolded(true); onAsk(tr("tour.question")); }} />
            ) : null}
            <View style={[styles.row, { gap: 8 }]}>
              <View style={[styles.row, { gap: small ? 4 : 8, flex: 1 }]}>
                {STOPS.map((s, k) => (
                  <View key={s.key} style={{ width: k === step ? 18 : 6, height: 6, borderRadius: 3, backgroundColor: k === step ? t.accent : t.lineStrong }} />
                ))}
              </View>
              {step === 0 ? <Button small kind="quiet" label={tr("tour.skip")} onPress={close} /> : null}
              {step > 0 ? <Button small kind="quiet" label={tr("tour.back")} onPress={() => setStep(step - 1)} /> : null}
              {next}
            </View>
          </>
        )}
      </View>
    </View>
  );
}
