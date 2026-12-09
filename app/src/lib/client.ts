import { sha256 } from "@noble/hashes/sha256";
import { bytesToHex, randomBytes, utf8ToBytes } from "@noble/hashes/utils";

import { base64, DeviceKey, KeyValueStore } from "./keys";
import type { ActionResult, AgentReply, Briefing, Extraction, Overview, PendingAction, TraceStep } from "./types";

export class SpidyError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export interface ClientOptions {
  /** e.g. "https://spidy-business.onrender.com" — empty string means same origin (web build served by the backend). */
  baseUrl: string;
  key: DeviceKey;
  store: KeyValueStore;
  deviceName: string;
  /** Called when the session can no longer be refreshed. */
  onSignedOut?: () => void;
}

const K_REFRESH = "spidy.refresh";
const K_DEVICE = "spidy.device";

/**
 * SPIDY API client shared by the Personal and Business apps (web + mobile).
 * State-changing requests are signed with the device key exactly like the
 * Android app and the web console: METHOD\nPATH\nsha256(body)\nts\nnonce.
 */
export class SpidyClient {
  private access: string | null = null;
  private refresh: string | null = null;
  private deviceId: string | null = null;

  constructor(private readonly opts: ClientOptions) {}

  get signedIn(): boolean {
    return this.access !== null;
  }

  get keyIsHardwareBacked(): boolean {
    return this.opts.key.hardwareBacked;
  }

  /** Restore a saved session (refresh token + device id). */
  async restore(): Promise<boolean> {
    this.refresh = await this.opts.store.get(K_REFRESH);
    this.deviceId = await this.opts.store.get(K_DEVICE);
    return this.refreshTokens();
  }

  async signIn(email: string, password: string, createAccount: boolean): Promise<void> {
    if (createAccount) {
      const r = await this.post("/auth/signup", { email, password });
      if (!r.ok && r.status !== 409) throw new SpidyError(await detail(r, "Sign-up failed"), r.status);
    }
    this.deviceId = await this.opts.store.get(K_DEVICE);
    // Known device -> login bound to it (returns a refresh token).
    // Unknown or revoked -> plain login, then register this device.
    let r = this.deviceId ? await this.post("/auth/login", { email, password, device_id: this.deviceId }) : null;
    if (r && r.ok) {
      const t = await r.json();
      await this.setTokens(t.access_token, t.refresh_token);
      return;
    }
    r = await this.post("/auth/login", { email, password });
    if (!r.ok) throw new SpidyError("Email or password is wrong", r.status);
    this.access = (await r.json()).access_token;
    const d = await this.request<any>("POST", "/devices", {
      name: this.opts.deviceName,
      platform: this.opts.key.platform,
      identity_pubkey: await this.opts.key.publicKeyPem(),
      integrity_token: `${this.opts.key.platform}-app`,
    });
    this.deviceId = d.device.id;
    await this.opts.store.set(K_DEVICE, d.device.id);
    await this.setTokens(d.access_token, d.refresh_token);
  }

  async signOut(): Promise<void> {
    this.access = null;
    this.refresh = null;
    await this.opts.store.remove(K_REFRESH);
    this.opts.onSignedOut?.();
  }

  // ---------------------------------------------------------------- domain calls
  overview = () => this.request<Overview>("GET", "/compliance/overview");
  briefing = () => this.request<Briefing>("GET", "/compliance/briefing");
  activity = (limit = 50, runId?: string) =>
    this.request<TraceStep[]>("GET", `/compliance/activity?limit=${limit}${runId ? `&run_id=${runId}` : ""}`);
  actions = () => this.request<PendingAction[]>("GET", "/compliance/actions");
  seedDemo = () => this.request<any>("POST", "/compliance/demo/seed", {}, { signed: true });
  ask = (text: string) => this.request<AgentReply>("POST", "/agent/message", { text }, { signed: true });
  approve = (id: string, payloadHash: string | null | undefined) =>
    this.request<ActionResult>("POST", `/actions/${id}/authorize`, { payload_hash: payloadHash ?? null }, { signed: true });
  decline = (id: string) => this.request<any>("POST", `/actions/${id}/cancel`, {}, { signed: true });
  extractDocument = (imageBase64: string, mimeType = "image/jpeg") =>
    this.request<Extraction>("POST", "/compliance/documents/extract", { image_base64: imageBase64, mime_type: mimeType }, { signed: true });
  saveDocument = (doc: { employee_name?: string; employee_id?: string; doc_type: string; number?: string | null; expiry_date: string; issue_date?: string | null; source?: "manual" | "scan" }) =>
    this.request<any>("POST", "/compliance/documents", doc, { signed: true });
  calendarUrl = (actionId: string) => `${this.opts.baseUrl}/api/v1/compliance/actions/${actionId}/calendar.ics`;
  async calendarText(actionId: string): Promise<string> {
    const r = await this.raw("GET", `/compliance/actions/${actionId}/calendar.ics`);
    return r.text();
  }

  // ---------------------------------------------------------------- HTTP
  async request<T>(method: string, path: string, body?: unknown, o: { signed?: boolean } = {}): Promise<T> {
    const r = await this.raw(method, path, body, o);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new SpidyError(typeof data.detail === "string" ? data.detail : `HTTP ${r.status}`, r.status);
    return data as T;
  }

  private async raw(method: string, path: string, body?: unknown, o: { signed?: boolean } = {}, retried = false): Promise<Response> {
    const fullPath = `/api/v1${path}`;
    const text = body === undefined ? "" : JSON.stringify(body);
    const headers: Record<string, string> = {};
    if (this.access) headers.Authorization = `Bearer ${this.access}`;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (o.signed) Object.assign(headers, await this.signedHeaders(method, fullPath.split("?")[0], text));
    const r = await fetch(this.opts.baseUrl + fullPath, { method, headers, body: body === undefined ? undefined : text });
    if (r.status === 401 && !retried && (await this.refreshTokens())) return this.raw(method, path, body, o, true);
    if (r.status === 401) {
      await this.signOut();
      throw new SpidyError("Signed out", 401);
    }
    return r;
  }

  private async signedHeaders(method: string, path: string, body: string): Promise<Record<string, string>> {
    if (!this.deviceId) throw new SpidyError("This device is not registered", 0);
    const ts = Math.floor(Date.now() / 1000).toString();
    const nonce = base64(randomBytes(18)).replace(/[+/=]/g, "x");
    const signing = [method, path, bytesToHex(sha256(utf8ToBytes(body))), ts, nonce].join("\n");
    const sig = await this.opts.key.sign(utf8ToBytes(signing));
    return { "X-Spidy-Device": this.deviceId, "X-Spidy-Timestamp": ts, "X-Spidy-Nonce": nonce, "X-Spidy-Signature": base64(sig) };
  }

  private async refreshTokens(): Promise<boolean> {
    if (!this.refresh) return false;
    const r = await this.post("/auth/refresh", { refresh_token: this.refresh });
    if (!r.ok) return false;
    const t = await r.json();
    await this.setTokens(t.access_token, t.refresh_token ?? this.refresh);
    return true;
  }

  private async setTokens(access: string, refresh: string | null): Promise<void> {
    this.access = access;
    this.refresh = refresh;
    if (refresh) await this.opts.store.set(K_REFRESH, refresh);
  }

  private post(path: string, body: unknown): Promise<Response> {
    return fetch(`${this.opts.baseUrl}/api/v1${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }
}

async function detail(r: Response, fallback: string): Promise<string> {
  const data = await r.json().catch(() => ({}));
  return typeof data.detail === "string" ? data.detail : fallback;
}
