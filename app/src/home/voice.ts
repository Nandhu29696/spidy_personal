import * as Speech from "expo-speech";
import { Platform } from "react-native";

// Each call to speak() replaces the one before; a newer call cancels an older one still waiting.
let generation = 0;

/** Speaks in the UI language when the text is Arabic, else British English.
 * Browsers drop speech queued straight after a stop, and Chrome cuts one long
 * utterance off after about 15 seconds, so the text is spoken a sentence at a
 * time, a moment after the previous speech is stopped. */
export function speak(text: string) {
  if (!text) return;
  const mine = ++generation;
  stopNow();
  const arabic = /[\u0600-\u06FF]/.test(text);
  const sentences = (text.match(/[^.!?؟]+[.!?؟]*/g) ?? [text]).map((s) => s.trim()).filter(Boolean);
  setTimeout(() => {
    if (mine !== generation) return;
    try {
      for (const sentence of sentences) Speech.speak(sentence, { language: arabic ? "ar-AE" : "en-GB", rate: 0.98 });
    } catch {
      // this device has no speech: the words are on screen
    }
  }, 150);
}

function stopNow() {
  try {
    Speech.stop();
  } catch {
    // nothing was speaking, or this device has no speech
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
