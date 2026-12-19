import { Platform } from "react-native";

import type { SpidyClient } from "../lib/client";

/**
 * Live two-way voice (ADR 0056), web only. The microphone is streamed to SPIDY's server
 * (16 kHz, 16-bit mono), which relays it to Gemini Live; SPIDY's spoken answer comes back
 * (24 kHz) and is played as it arrives. Nothing is recorded in the browser either.
 *
 * SPIDY does not hear itself: while it is speaking the microphone is not sent, so on
 * loudspeakers the person interrupts with the Stop button rather than by talking over it.
 */

export type LiveState = "connecting" | "listening" | "speaking" | "ended";
export type LiveEvent =
  | { type: "ready"; max_seconds: number }
  | { type: "heard"; text: string }
  | { type: "said"; text: string }
  | { type: "tool"; name: string; agent: string; ok: boolean }
  | { type: "approval"; action_id: string; summary: string }
  | { type: "interrupted" }
  | { type: "turn_done"; conversation_id: string; reply_message_id: string; run_id: string }
  | { type: "error"; code: string; message: string }
  | { type: "ended"; reason: string; conversation_id: string | null };

export type LiveHandlers = {
  onEvent: (e: LiveEvent) => void;
  onState: (s: LiveState) => void;
};

const IN_RATE = 16000;
const OUT_RATE = 24000;
const FRAME = IN_RATE / 10; // 100 ms of microphone audio per message

const MIC_WORKLET = `
class SpidyMic extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) this.port.postMessage(ch.slice(0));
    return true;
  }
}
registerProcessor("spidy-mic", SpidyMic);
`;

/** Whether this browser can hold a live call (microphone, audio worklets and WebSockets). */
export function canTalkLive(): boolean {
  if (Platform.OS !== "web" || typeof window === "undefined") return false;
  const w = window as any;
  return Boolean(w.WebSocket && w.AudioContext && w.AudioWorkletNode && navigator.mediaDevices?.getUserMedia);
}

/** One live call. `start()` asks for a ticket, the microphone, and opens the socket. */
export class LiveCall {
  private ws: WebSocket | null = null;
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private mic: AudioWorkletNode | null = null;
  private sources: AudioBufferSourceNode[] = [];
  private playUntil = 0;
  private dropAnswer = false;
  private pending: number[] = [];
  private carry = 0;
  private state: LiveState = "connecting";
  private watch: ReturnType<typeof setInterval> | null = null;
  private closed = false;
  private ready = false;

  constructor(private readonly client: SpidyClient, private readonly on: LiveHandlers) {}

  async start(): Promise<void> {
    this.setState("connecting");
    // Made at once, inside the tap: a browser may keep audio made later, after the awaits, silent.
    const ctx = new AudioContext();
    this.ctx = ctx;
    try {
      await this.open(ctx);
    } catch (e) {
      this.cleanup();
      throw e;
    }
  }

  private async open(ctx: AudioContext): Promise<void> {
    await ctx.resume().catch(() => {});
    const ticket = await this.client.liveTicket();
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
    const url = URL.createObjectURL(new Blob([MIC_WORKLET], { type: "text/javascript" }));
    try {
      await ctx.audioWorklet.addModule(url);
    } finally {
      URL.revokeObjectURL(url);
    }
    const source = ctx.createMediaStreamSource(this.stream);
    this.mic = new AudioWorkletNode(ctx, "spidy-mic");
    this.mic.port.onmessage = (m) => this.fromMic(m.data as Float32Array);
    source.connect(this.mic);

    const ws = new WebSocket(this.client.socketUrl(ticket.path), [ticket.protocol, ticket.ticket]);
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    ws.onmessage = (m) => {
      if (typeof m.data === "string") this.fromServer(JSON.parse(m.data) as LiveEvent);
      else this.play(m.data as ArrayBuffer);
    };
    ws.onclose = () => {
      // Refused before it was ready (an expired or used ticket, or another site): say so.
      if (!this.ready && !this.closed) this.on.onEvent({ type: "error", code: "connect_failed", message: "" });
      this.cleanup();
    };
    this.watch = setInterval(() => this.tick(), 150);
  }

  /** Stops SPIDY speaking now; the rest of that answer is dropped. */
  interrupt(): void {
    this.stopPlayback();
    this.dropAnswer = true;
    this.setState("listening");
  }

  /** Ends the call; the server saves the finished turns and says "ended". */
  end(): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "end" }));
    else this.cleanup();
  }

  private fromServer(e: LiveEvent) {
    if (e.type === "ready") {
      this.ready = true;
      this.setState("listening");
    }
    if (e.type === "turn_done" || e.type === "interrupted") this.dropAnswer = false;
    if (e.type === "interrupted") this.stopPlayback();
    this.on.onEvent(e);
    if (e.type === "ended" || e.type === "error") this.cleanup();
  }

  private speaking(): boolean {
    return !!this.ctx && this.ctx.currentTime < this.playUntil + 0.25;
  }

  private tick() {
    if (this.state === "speaking" && !this.speaking()) this.setState("listening");
  }

  private fromMic(input: Float32Array) {
    const ctx = this.ctx;
    if (!ctx || this.ws?.readyState !== WebSocket.OPEN || this.state === "connecting") return;
    if (this.speaking()) {  // SPIDY must not hear itself
      this.pending = [];
      return;
    }
    // Downsample to 16 kHz by averaging each step of the input, keeping the fraction between chunks.
    const step = ctx.sampleRate / IN_RATE;
    let pos = this.carry;
    while (pos + step <= input.length) {
      let sum = 0;
      const from = Math.floor(pos);
      const to = Math.min(input.length, Math.floor(pos + step));
      for (let i = from; i < to; i++) sum += input[i];
      this.pending.push(sum / Math.max(1, to - from));
      pos += step;
    }
    this.carry = pos - input.length;
    while (this.pending.length >= FRAME) {
      const frame = this.pending.splice(0, FRAME);
      const pcm = new Int16Array(FRAME);
      for (let i = 0; i < FRAME; i++) pcm[i] = Math.max(-32768, Math.min(32767, Math.round(frame[i] * 32767)));
      this.ws.send(pcm.buffer);
    }
  }

  private play(data: ArrayBuffer) {
    const ctx = this.ctx;
    if (!ctx || this.dropAnswer || data.byteLength < 2) return;
    const pcm = new Int16Array(data, 0, Math.floor(data.byteLength / 2));
    const buffer = ctx.createBuffer(1, pcm.length, OUT_RATE);
    const out = buffer.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) out[i] = pcm[i] / 32768;
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(ctx.destination);
    const at = Math.max(ctx.currentTime + 0.05, this.playUntil);
    src.start(at);
    this.playUntil = at + buffer.duration;
    this.sources.push(src);
    src.onended = () => {
      this.sources = this.sources.filter((s) => s !== src);
    };
    this.setState("speaking");
  }

  private stopPlayback() {
    for (const s of this.sources) {
      try {
        s.stop();
      } catch {
        // already stopped
      }
    }
    this.sources = [];
    this.playUntil = 0;
  }

  private setState(s: LiveState) {
    if (this.state === s || this.state === "ended") return;
    this.state = s;
    this.on.onState(s);
  }

  private cleanup() {
    if (this.closed) return;
    this.closed = true;
    if (this.watch) clearInterval(this.watch);
    this.stopPlayback();
    this.mic?.disconnect();
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close().catch(() => {});
    if (this.ws && this.ws.readyState <= WebSocket.OPEN) this.ws.close();
    this.setState("ended");
  }
}
