import * as Speech from "expo-speech";
import { Platform } from "react-native";

// Each call to speak() replaces the one before; a newer call cancels an older one still waiting.
let generation = 0;

/** Speaks in the UI language when the text is Arabic, else British English.
 * Browsers drop speech queued straight after a stop, and Chrome cuts one long
 * utterance off after about 15 seconds, so the text is spoken a sentence at a
 * time, a moment after the previous speech is stopped. */
export function speak(text: string, onDone?: () => void) {
  if (!text) return onDone?.();
  // A browser refuses speech before the first click or key press, and logs a warning for trying.
  if (Platform.OS === "web" && (globalThis.navigator as any)?.userActivation?.hasBeenActive === false) return onDone?.();
  const mine = ++generation;
  stopNow();
  const arabic = /[\u0600-\u06FF]/.test(text);
  const sentences = (text.match(/[^.!?؟]+[.!?؟]*/g) ?? [text]).map((s) => s.trim()).filter(Boolean);
  setTimeout(() => {
    if (mine !== generation) return;
    try {
      sentences.forEach((sentence, i) => Speech.speak(sentence, {
        language: arabic ? "ar-AE" : "en-GB", rate: 0.98,
        ...(onDone && i === sentences.length - 1 ? { onDone, onStopped: onDone, onError: onDone } : {}),
      }));
    } catch {
      // this device has no speech: the words are on screen
      onDone?.();
    }
  }, 150);
}

function stopNow() {
  try {
    Speech.stop();
  } catch {
    // nothing was speaking, or this device has no speech
  }
  if (personalAudio) {
    personalAudio.pause();
    personalAudio = null;
  }
}

// ---- Personal voice (ADR 0051): SPIDY's replies in the consented speaker's voice, from the voice server.

type SpeakClient = { request<T>(method: string, path: string, body?: unknown): Promise<T> };

let personalAudio: { pause(): void } | null = null;
let personalAvailable: boolean | null = null;

/** Whether this account can hear replies in the personal voice (asked once per session). */
export async function personalVoiceAvailable(client: SpeakClient): Promise<boolean> {
  if (personalAvailable === null) {
    try {
      personalAvailable = (await client.request<{ available: boolean }>("GET", "/me/voice/speak")).available;
    } catch {
      personalAvailable = false;
    }
  }
  return personalAvailable;
}

// ---- Natural voice (ADR 0055): SPIDY's replies read by an AI text-to-speech voice, not the device voice.

let naturalAvailable: boolean | null = null;

/** Whether this account can hear replies in the natural AI voice (asked once per session). */
export async function naturalVoiceAvailable(client: SpeakClient): Promise<boolean> {
  if (naturalAvailable === null) {
    try {
      naturalAvailable = (await client.request<{ available: boolean }>("GET", "/me/voice/natural")).available;
    } catch {
      naturalAvailable = false;
    }
  }
  return naturalAvailable;
}

/** Forget whether the natural voice is available, e.g. after the AI switch changes. */
export function resetNaturalVoice() {
  naturalAvailable = null;
  naturalPausedUntil = 0;
}

const NATURAL_WAIT_MS = 10000;

// When the server says the AI voice is paused (Google refused it), replies go straight to the device voice
// until the pause ends, instead of asking again for each reply.
let naturalPausedUntil = 0;

/** Asks the server for one reply's audio and plays it, unless a newer speech started meanwhile.
 * Throws when the server refuses, is too slow, or the browser blocks playback. */
async function playFromServer(client: SpeakClient, path: string, body: unknown, mine: number,
    onDone?: () => void, waitMs?: number): Promise<void> {
  const asked = client.request<{ mime_type: string; base64: string }>("POST", path, body);
  const out = waitMs
    ? await Promise.race([asked, new Promise<never>((_, no) => setTimeout(() => no(new Error("slow")), waitMs))])
    : await asked;
  if (mine !== generation) return;
  const audio = new (window as any).Audio(`data:${out.mime_type};base64,${out.base64}`);
  if (onDone) audio.onended = onDone;
  personalAudio = audio;
  await audio.play();
}

export type ReplyVoice = "personal" | "natural" | "device";

/** Reads one of SPIDY's replies (by its message id) aloud: in the personal voice when the account has one,
 * else in the natural AI voice when it is on, else in the device voice. Each falls back to the next when it is
 * off, refused, too slow, or on a phone (native playback needs an audio module in a development build).
 * Returns which voice was used, so the screen can show the "AI voice" label. */
export async function speakReply(client: SpeakClient, messageId: string, text: string, speed = 1.0,
    onDone?: () => void): Promise<ReplyVoice> {
  const mine = ++generation;
  stopNow();
  const web = Platform.OS === "web" && typeof window !== "undefined" && Boolean((window as any).Audio);
  if (web && (await personalVoiceAvailable(client))) {
    try {
      await playFromServer(client, "/me/voice/speak", { message_id: messageId, speed }, mine, onDone);
      return "personal";
    } catch {
      // refused (e.g. the reply repeats the user's words), server down, or autoplay blocked
    }
  }
  if (web && mine === generation && Date.now() >= naturalPausedUntil && (await naturalVoiceAvailable(client))) {
    try {
      await playFromServer(client, "/me/voice/natural", { message_id: messageId }, mine, onDone, NATURAL_WAIT_MS);
      return "natural";
    } catch (e) {
      // the AI switch is off, the allowance is used up, the model is slow or down, or autoplay blocked
      const err = e as { code?: string; retryAfter?: number };
      if (err?.code === "voice_paused") naturalPausedUntil = Date.now() + (err.retryAfter || 300) * 1000;
    }
  }
  if (mine === generation) speak(text, onDone);
  return "device";
}

/** Forget whether the personal voice is available, e.g. after choosing a trained voice. */
export function resetPersonalVoice() {
  personalAvailable = null;
}

/** Plays a clip the server sent (base64), e.g. a preview of a trained voice. Web only for now;
 * returns false where it cannot play, so the screen can say so. */
export async function playClip(mime: string, base64: string): Promise<boolean> {
  const mine = ++generation;
  stopNow();
  if (Platform.OS !== "web" || typeof window === "undefined" || !(window as any).Audio) return false;
  try {
    const audio = new (window as any).Audio(`data:${mime};base64,${base64}`);
    if (mine !== generation) return true;
    personalAudio = audio;
    await audio.play();
    return true;
  } catch {
    return false;
  }
}

/** Stops anything being read aloud, including speech about to start. */
export function stopSpeaking() {
  generation++;
  stopNow();
}

/** Browser speech recognition (Chrome/Edge). Phones use typing for now: the
 * Expo app has no on-device recognizer module yet. */
export function canListen(): boolean {
  if (Platform.OS !== "web" || typeof window === "undefined") return false;
  const w = window as any;
  return Boolean(w.SpeechRecognition || w.webkitSpeechRecognition);
}

export function listenOnce(onText: (text: string) => void, onEnd: () => void, lang: "en" | "ar" = "en"): void {
  const w = window as any;
  const SR = w.SpeechRecognition || w.webkitSpeechRecognition;
  const rec = new SR();
  rec.lang = lang === "ar" ? "ar-AE" : "en-GB";
  rec.interimResults = false;
  rec.onresult = (e: any) => onText(e.results[0][0].transcript);
  rec.onend = onEnd;
  rec.onerror = onEnd;
  rec.start();
}
