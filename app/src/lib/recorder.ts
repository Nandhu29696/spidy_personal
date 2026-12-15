// Recording a short voice clip in the browser, sent as 16-bit PCM WAV (ADR 0041).
// The browser records in its own format (WebM/Opus in Chrome); the page decodes
// that with Web Audio and writes WAV, so the server needs no audio decoder.
// Android recording waits for a development build with an audio module and the
// phone check (W42); until then `canRecord()` is false there.
import { Platform } from "react-native";

import { base64 } from "./keys";

export type Clip = { base64: string; seconds: number };
export type Recording = { stop: () => Promise<Clip>; cancel: () => void; level: () => number };

export function canRecord(): boolean {
  return Platform.OS === "web" && typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia
    && typeof (globalThis as any).MediaRecorder !== "undefined" && typeof (globalThis as any).AudioContext !== "undefined";
}

export async function startRecording(): Promise<Recording> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const AudioCtx = (globalThis as any).AudioContext;
  const ctx: AudioContext = new AudioCtx();
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  ctx.createMediaStreamSource(stream).connect(analyser);
  const samples = new Float32Array(analyser.fftSize);
  const recorder = new MediaRecorder(stream);
  const chunks: Blob[] = [];
  recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
  recorder.start();
  const release = () => {
    stream.getTracks().forEach((track) => track.stop());
    ctx.close().catch(() => {});
  };
  return {
    level: () => {
      analyser.getFloatTimeDomainData(samples);
      let sum = 0;
      for (const v of samples) sum += v * v;
      return Math.min(1, Math.sqrt(sum / samples.length) * 4);
    },
    cancel: () => {
      if (recorder.state !== "inactive") recorder.stop();
      release();
    },
    stop: () => new Promise<Clip>((resolve, reject) => {
      recorder.onstop = async () => {
        try {
          const data = await new Blob(chunks, { type: recorder.mimeType }).arrayBuffer();
          const decoder: AudioContext = new AudioCtx();
          const audio = await decoder.decodeAudioData(data);
          decoder.close().catch(() => {});
          resolve({ base64: base64(wav(audio.getChannelData(0), audio.sampleRate)), seconds: audio.duration });
        } catch (e) {
          reject(e);
        } finally {
          release();
        }
      };
      recorder.stop();
    }),
  };
}

/** Mono 16-bit PCM WAV. */
export function wav(channel: Float32Array, sampleRate: number): Uint8Array {
  const out = new DataView(new ArrayBuffer(44 + channel.length * 2));
  const text = (at: number, s: string) => { for (let i = 0; i < s.length; i++) out.setUint8(at + i, s.charCodeAt(i)); };
  text(0, "RIFF");
  out.setUint32(4, 36 + channel.length * 2, true);
  text(8, "WAVE");
  text(12, "fmt ");
  out.setUint32(16, 16, true);
  out.setUint16(20, 1, true); // PCM
  out.setUint16(22, 1, true); // mono
  out.setUint32(24, sampleRate, true);
  out.setUint32(28, sampleRate * 2, true);
  out.setUint16(32, 2, true);
  out.setUint16(34, 16, true);
  text(36, "data");
  out.setUint32(40, channel.length * 2, true);
  for (let i = 0; i < channel.length; i++) {
    const v = Math.max(-1, Math.min(1, channel[i]));
    out.setInt16(44 + i * 2, v < 0 ? v * 0x8000 : v * 0x7fff, true);
  }
  return new Uint8Array(out.buffer);
}
