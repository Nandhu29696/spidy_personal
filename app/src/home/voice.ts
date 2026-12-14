import * as Speech from "expo-speech";
import { Platform } from "react-native";

/** Speaks in the UI language when the text is Arabic, else British English. */
export function speak(text: string) {
  if (!text) return;
  Speech.stop();
  const arabic = /[\u0600-\u06FF]/.test(text);
  Speech.speak(text, { language: arabic ? "ar-AE" : "en-GB", rate: 0.98 });
}

/** Stops anything being read aloud. */
export function stopSpeaking() {
  try {
    Speech.stop();
  } catch {
    // nothing was speaking, or this device has no speech
  }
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
