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
type SpeakOut = { mime_type: string; base64: string; ai_generated: boolean; label: string; is_mock: boolean };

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

/** Reads one of SPIDY's replies (by its message id) in the personal voice, labelled as an AI voice.
 * Falls back to the device voice when the personal voice is off, unavailable, refused, or on a phone
 * (native playback needs an audio module in a development build; until then phones use the device voice).
 * Returns which voice was used, so the screen can show the "AI voice" label. */
export async function speakReply(client: SpeakClient, messageId: string, text: string, speed = 1.0,
    onDone?: () => void): Promise<"personal" | "device"> {
  const mine = ++generation;
  stopNow();
  if (Platform.OS === "web" && typeof window !== "undefined" && (await personalVoiceAvailable(client))) {
    try {
      const out = await client.request<SpeakOut>("POST", "/me/voice/speak", { message_id: messageId, speed });
      if (mine !== generation) return "personal";
      const audio = new (window as any).Audio(`data:${out.mime_type};base64,${out.base64}`);
      if (onDone) audio.onended = onDone;
      personalAudio = audio;
      await audio.play();
      return "personal";
    } catch {
      // refused (e.g. the reply repeats the user's words), server down, or autoplay blocked: use the device voice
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
