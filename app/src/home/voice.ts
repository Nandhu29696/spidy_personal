import * as Speech from "expo-speech";
import { Platform } from "react-native";

export function speak(text: string) {
  if (!text) return;
  Speech.stop();
  Speech.speak(text, { language: "en-GB", rate: 0.98 });
}

/** Browser speech recognition (Chrome/Edge). Phones use typing for now: the
 * Expo app has no on-device recognizer module yet. */
export function canListen(): boolean {
  if (Platform.OS !== "web" || typeof window === "undefined") return false;
  const w = window as any;
  return Boolean(w.SpeechRecognition || w.webkitSpeechRecognition);
}

export function listenOnce(onText: (text: string) => void, onEnd: () => void): void {
  const w = window as any;
  const SR = w.SpeechRecognition || w.webkitSpeechRecognition;
  const rec = new SR();
  rec.lang = "en-GB";
  rec.interimResults = false;
  rec.onresult = (e: any) => onText(e.results[0][0].transcript);
  rec.onend = onEnd;
  rec.onerror = onEnd;
  rec.start();
}
