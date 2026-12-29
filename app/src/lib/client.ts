import { sha256 } from "@noble/hashes/sha256";
import { bytesToHex, randomBytes, utf8ToBytes } from "@noble/hashes/utils";

import { base64, DeviceKey, KeyValueStore } from "./keys";
import { setOnline } from "./network";
import { createPasskey, getPasskey, stepUpHeader } from "./passkey";
import type { ActionResult, AgentReply, AiUsage, Briefing, ConversationSummary, ConversationThread, Extraction, HouseholdSummary, LiveStatus, LiveTicket, NotificationPage, NotificationStreamEvent, Overview, PendingAction, TraceStep } from "./types";

export class SpidyError extends Error {
  /** `code` and `traceId` come from the API's Problem Details body (ADR 0011), when present;
   * `retryAfter` (seconds) from the Retry-After header of a 429 (§14.7, ADR 0028);
   * `problem`, the whole Problem Details body (e.g. `renews_on` of quota_exceeded, ADR 0030). */
  constructor(message: string, readonly status: number, readonly code?: string, readonly traceId?: string,
    readonly retryAfter?: number, readonly problem?: Record<string, unknown>) {
    super(message);
  }
}

/** RFC 4122 version 4 id: Idempotency-Key values and client-started run ids. */
export function uuid4(): string {
  const b = randomBytes(16);
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

const sleep = (ms: number) => new Promise((done) => setTimeout(done, ms));

/** Today in the UAE (UTC+4, no daylight saving), for an overview with no household yet. */
function uaeToday(): string {
  return new Date(Date.now() + 4 * 3600_000).toISOString().slice(0, 10);
}

type RequestOptions = { signed?: boolean; headers?: Record<string, string>; signal?: AbortSignal; idempotencyKey?: string };

export interface ClientOptions {
  /** e.g. "https://spidy-business.onrender.com" — empty string means same origin (web build served by the backend). */
  baseUrl: string;
  key: DeviceKey;
  store: KeyValueStore;
  deviceName: string;
  /** Called when the session can no longer be refreshed. */
  /** `notice`: shown on the sign-in screen, e.g. after the account was deleted (ADR 0032). */
  onSignedOut?: (notice?: string) => void;
  /** Called after the user opens another household (ADR 0033): the screens start again in it. */
  onHouseholdChanged?: () => void;
}

const K_REFRESH = "spidy.refresh";
const K_DEVICE = "spidy.device";
/** The household the user last opened (ADR 0033); the account's own one when unset. */
const K_HOUSEHOLD = "spidy.household";
/** What the overview, briefing, agent, scans and the approval list need (`owned_household`). */
const ALL_RECORDS = "household.all_records";

/**
 * SPIDY API client shared by the Personal and Business apps (web + mobile).
 * State-changing requests are signed with the device key exactly like the
 * Android app and the web console: METHOD\nPATH\nsha256(body)\nts\nnonce.
 */
export class SpidyClient {
  private access: string | null = null;
  private refresh: string | null = null;
  private deviceId: string | null = null;
  /** The household open in the app (GET /households): the one last opened, else the
   * account's own, else the first one joined; undefined until looked up. */
  private hid: string | null | undefined = undefined;
  private current: HouseholdSummary | null = null;
  private joined: HouseholdSummary[] = [];
  /** The lookup in flight, shared by screens that ask at the same moment; `hidGen` drops one that a forget overtook. */
  private hidLookup: Promise<string | null> | null = null;
  private hidGen = 0;

  constructor(private readonly opts: ClientOptions) {}

  get signedIn(): boolean {
    return this.access !== null;
  }

  get keyIsHardwareBacked(): boolean {
    return this.opts.key.hardwareBacked;
  }

  /** Whether this device has already shown a one-time note (e.g. the first-run "AI agent" note). */
  async noteSeen(name: string): Promise<boolean> {
    return (await this.opts.store.get(`spidy.note.${name}`)) === "1";
  }

  async markNoteSeen(name: string): Promise<void> {
    await this.opts.store.set(`spidy.note.${name}`, "1");
  }

  /** Restore a saved session (refresh token + device id). */
  async restore(): Promise<boolean> {
    this.forgetHousehold();
    this.refresh = await this.opts.store.get(K_REFRESH);
    this.deviceId = await this.opts.store.get(K_DEVICE);
    return this.refreshTokens();
  }

  async signIn(email: string, password: string, createAccount: boolean): Promise<void> {
    this.forgetHousehold();
    if (createAccount) {
      const r = await this.post("/auth/signup", { email, password });
      if (r.status === 429) throw await limited(r);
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
    if (r && r.status === 429) throw await limited(r);
    // Only a device the server no longer knows is worth a second, plain login. A wrong password is not:
    // every attempt counts toward the account's sign-in limit (ADR 0059).
    if (r) {
      const why = await detail(r, "");
      if (why === "Account not active") throw new SpidyError("This account is closed.", r.status);
      if (why !== "Unknown or revoked device") throw new SpidyError("Email or password is wrong", r.status);
    }
    r = await this.post("/auth/login", { email, password });
    if (r.status === 429) throw await limited(r);
    if (!r.ok) {
      // The server checks the password before it says an account is closed (ADR 0032).
      const closed = r.status === 401 && (await detail(r, "")) === "Account not active";
      throw new SpidyError(closed ? "This account is closed." : "Email or password is wrong", r.status);
    }
    this.access = (await r.json()).access_token;
    await this.registerThisDevice();
  }

  /**
   * Sign in with a passkey (ADR 0016, 0017). The server's options name no
   * account; the browser offers this site's passkeys. A known device gets a
   * device-bound session at once; otherwise this device is registered next,
   * exactly as after a password sign-in.
   */
  async signInWithPasskey(): Promise<void> {
    this.forgetHousehold();
    const o = await this.post("/auth/passkey/login/options", {});
    if (!o.ok) throw new SpidyError(await detail(o, "Passkey sign-in is not available"), o.status);
    const { challenge_id, options } = await o.json();
    const credential = await getPasskey(options);
    this.deviceId = await this.opts.store.get(K_DEVICE);
    const r = await this.post("/auth/passkey/login/verify", { challenge_id, credential, ...(this.deviceId ? { device_id: this.deviceId } : {}) });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      throw new SpidyError(typeof data.detail === "string" ? data.detail : "Passkey sign-in failed", r.status, data.code);
    }
    if (data.refresh_token) {
      await this.setTokens(data.access_token, data.refresh_token);
      return;
    }
    this.access = data.access_token;
    await this.registerThisDevice();
  }

  private async registerThisDevice(): Promise<void> {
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

  /** Signs out on this device: the server first refuses this device's tokens
   * and ends its open streams (ADR 0038), then the session here is cleared.
   * Best effort: offline, the session is still cleared here, and the server
   * refuses the old refresh token once it expires or the user signs out everywhere. */
  async logout(): Promise<void> {
    if (this.access) {
      await fetch(`${this.opts.baseUrl}/api/v1/auth/logout`, { method: "POST", headers: { Authorization: `Bearer ${this.access}` } })
        .catch(() => undefined);
    }
    await this.signOut();
  }

  /** "Sign out everywhere" (POST /auth/logout-all; ADR 0038): every device's
   * tokens are refused and their open streams end; then this one is cleared. */
  async logoutAll(notice?: string): Promise<void> {
    const r = await this.raw("POST", "/auth/logout-all");
    if (!r.ok) throw new SpidyError(await detail(r, `HTTP ${r.status}`), r.status);
    await this.signOut(notice);
  }

  async signOut(notice?: string): Promise<void> {
    this.forgetHousehold();
    await this.opts.store.remove(K_HOUSEHOLD);
    this.access = null;
    this.refresh = null;
    await this.opts.store.remove(K_REFRESH);
    this.opts.onSignedOut?.(notice);
  }

  // ---------------------------------------------------------------- domain calls
  // Household data goes through /households/{hid}/... (§14.1, ADR 0011, ADR 0028).
  // The household is the one the user opened last, else the account's own,
  // else the first one it joined (ADR 0033). Before there is one, the screens
  // get an empty overview, the agent its user-level route and the briefing
  // its own, which says there is nothing to check yet; the demo seed, the
  // activity log and the calendar file have no household path in the
  // contract (§14.10) and keep theirs. In a household the role does not let
  // read everything (`household.all_records`), the overview names the
  // household only and the agent is not offered.
  households = () => this.get<HouseholdSummary[]>("/households");

  householdId(): Promise<string | null> {
    if (this.hid !== undefined) return Promise.resolve(this.hid);
    if (!this.hidLookup) {
      const gen = this.hidGen;
      const lookup = Promise.all([this.households(), this.opts.store.get(K_HOUSEHOLD)]).then(([list, chosen]) => {
        const pick = list.find((h) => h.id === chosen) ?? list.find((h) => h.primary) ?? list[0] ?? null;
        if (gen === this.hidGen) {
          this.hid = pick?.id ?? null;
          this.current = pick;
          this.joined = list;
        }
        return pick?.id ?? null;
      }).finally(() => {
        if (this.hidLookup === lookup) this.hidLookup = null;
      });
      this.hidLookup = lookup;
    }
    return this.hidLookup;
  }

  /** Look the household up again next time (after the demo seed, joining, or a 404). */
  forgetHousehold(): void {
    this.hid = undefined;
    this.hidLookup = null;
    this.hidGen++;
  }

  /** The household open in the app, once looked up. */
  get household(): HouseholdSummary | null {
    return this.current;
  }

  /** Every household this account can open, once looked up. */
  get householdList(): HouseholdSummary[] {
    return this.joined;
  }

  /** Whether the role in the open household has this permission (§10.7). */
  can(permission: string): boolean {
    return !!this.current?.permissions?.includes(permission);
  }

  /** Open another household this account belongs to; the screens start again in it. */
  async openHousehold(id: string): Promise<void> {
    await this.opts.store.set(K_HOUSEHOLD, id);
    this.forgetHousehold();
    this.opts.onHouseholdChanged?.();
  }

  private async inHousehold<T>(call: (hid: string) => Promise<T>, none: () => T | Promise<T>, permission?: string): Promise<T> {
    const hid = await this.householdId();
    if (!hid || (permission && !this.can(permission))) return none();
    try {
      return await call(hid);
    } catch (e) {
      if (!(e instanceof SpidyError) || e.status !== 404) throw e;
      this.forgetHousehold(); // it may have gone: look again once
      const again = await this.householdId();
      if (!again || again === hid || (permission && !this.can(permission))) throw e;
      return call(again);
    }
  }

  private noHousehold = (): never => {
    throw new SpidyError("Set up your household first", 409, "household_required");
  };

  overview = () => this.inHousehold(
    (hid) => this.request<Overview>("GET", `/households/${hid}/overview`),
    (): Overview => {
      const h = this.current;
      return { household: h ? { id: h.id, name: h.name, emirate: h.emirate, synthetic: h.synthetic } : null, today: uaeToday(), members: [] };
    }, ALL_RECORDS);
  briefing = () => this.inHousehold<Briefing | null>(
    (hid) => this.request<Briefing>("POST", `/households/${hid}/briefings`),
    // No household: the user-level briefing says there is nothing to check yet.
    // Another's household: no briefing (Home says what the role can do).
    () => (this.current ? null : this.request<Briefing>("GET", "/compliance/briefing")), ALL_RECORDS);
  usage = () => this.inHousehold<AiUsage | null>((hid) => this.get<AiUsage>(`/households/${hid}/usage`), () => null, ALL_RECORDS);
  activity = (limit = 50, runId?: string) =>
    this.request<TraceStep[]>("GET", `/compliance/activity?limit=${limit}${runId ? `&run_id=${runId}` : ""}`);
  // The account's own proposals, whichever household it is in: account
  // deletion and export need approving with no household of one's own too.
  actions = (status?: string) => this.inHousehold(
    (hid) => this.request<PendingAction[]>("GET", `/households/${hid}/actions${status ? `?status=${status}` : ""}`),
    () => this.request<PendingAction[]>("GET", `/compliance/actions${status ? `?status=${status}` : ""}`), ALL_RECORDS);
  /**
   * The judge demo (ADR 0048): no sign-in. The server makes a short-lived
   * account; this device registers its own key exactly as after a sign-in, so
   * approvals stay signed; then the synthetic family is seeded.
   */
  async startDemo(): Promise<void> {
    this.forgetHousehold();
    // A demo is always a new device, so the web app uses a new key without waiting for it to be saved (see setTokens).
    this.keySaved = this.opts.key.fresh?.() ?? null;
    this.keySaved?.catch(() => {}); // unsaved: the demo works until the page is reloaded, then a new one starts
    const r = await this.post("/demo/start", {});
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new SpidyError(typeof data.detail === "string" ? data.detail : "The demo could not start", r.status, data.code);
    this.access = data.access_token;
    await this.registerThisDevice();
    await this.seedDemo();
  }
  async seedDemo(): Promise<any> {
    const made = await this.request<any>("POST", "/compliance/demo/seed", {}, { signed: true });
    this.forgetHousehold();
    return made;
  }
  /** `thread`: a stored conversation's id, "new" for a new one, or none to continue the latest (ADR 0034). */
  ask = (text: string, runId?: string, thread?: string | null, files: { name: string; base64: string }[] = []) => {
    const body: Record<string, unknown> = { text };
    if (files.length) body.attachments = files.map((f) => ({ name: f.name, base64: f.base64 }));
    if (runId) body.run_id = runId;
    if (thread === "new") body.new_conversation = true;
    else if (thread) body.conversation_id = thread;
    return this.inHousehold(
      (hid) => this.request<AgentReply>("POST", `/households/${hid}/agent/messages`, body, { signed: true }),
      () => {
        if (this.current) throw new SpidyError("SPIDY's assistant works in a household you own", 403, "owner_only");
        return this.request<AgentReply>("POST", "/agent/message", body, { signed: true });
      }, ALL_RECORDS);
  };

  // Stored chats (ADR 0034): the owner's own, in the open household; the
  // account's own when it has none. Chat is not offered in another's household.
  conversations = () => this.inHousehold<ConversationSummary[]>(
    (hid) => this.get<ConversationSummary[]>(`/households/${hid}/conversations`),
    () => (this.current ? [] : this.get<ConversationSummary[]>("/me/conversations")), ALL_RECORDS);
  /** Forgets a thread from its `userTurn`-th question on (0 is the first), before an edited question is asked again. */
  rewindConversation = (id: string, userTurn: number, text: string) => this.inHousehold<{ id: string; kept: number }>(
    (hid) => this.send("POST", `/households/${hid}/conversations/${id}/rewind`, { user_turn: userTurn, text }),
    () => this.send("POST", `/me/conversations/${id}/rewind`, { user_turn: userTurn, text }), ALL_RECORDS);
  conversation = (id: string) => this.inHousehold<ConversationThread>(
    (hid) => this.get<ConversationThread>(`/households/${hid}/conversations/${id}/messages`),
    () => this.get<ConversationThread>(`/me/conversations/${id}/messages`), ALL_RECORDS);
  deleteConversation = (id: string) => this.inHousehold(
    (hid) => this.send("DELETE", `/households/${hid}/conversations/${id}`),
    () => this.send("DELETE", `/me/conversations/${id}`), ALL_RECORDS);

  /** What the chat's + menu may offer on this server (ADR 0070). */
  chatOptions = () => this.request<{ pictures: boolean }>("GET", "/agent/options");
  /** Live voice (ADR 0056): whether it can start here, and a one-time ticket for its socket. */
  liveStatus = () => this.request<LiveStatus>("GET", "/me/voice/live");
  liveTicket = () => this.request<LiveTicket>("POST", "/me/voice/live/ticket", undefined, { signed: true });
  /** Stop a running turn before its next step (ADR 0058). 404 until the server has started the run. */
  cancelRun = (runId: string) => this.request<{ status: string }>("POST", `/agent/runs/${runId}/cancel`, {}, { signed: true });
  /** The socket address for a ticket's path: the API's own host, ws(s) for http(s). */
  socketUrl(path: string): string {
    return this.opts.baseUrl.replace(/^http/i, "ws") + path;
  }

  /** True where fetch exposes a readable body stream (web). Native falls back to polling. */
  get canStream(): boolean {
    return typeof ReadableStream !== "undefined" && typeof TextDecoder !== "undefined";
  }

  /**
   * Server-Sent Events for one run (GET /agent/runs/{id}/events). Calls onStep
   * for each step as it is committed; resolves when the run replies, times
   * out or is aborted.
   */
  streamRun(runId: string, onStep: (s: TraceStep) => void, signal?: AbortSignal): Promise<void> {
    return this.readEvents(`/agent/runs/${runId}/events`, (event, data) => {
      if (event === "step") onStep(data);
      return event !== "end";
    }, signal);
  }

  /**
   * The live notification feed (GET /notifications/stream; ADR 0018). Calls
   * onEvent for `unread`, `notification` and `reset`; resolves when the
   * server ends the stream (its time limit) or it is aborted, and rejects
   * when it drops. `lastEventId` replays what arrived after that notification.
   */
  streamNotifications(hid: string, onEvent: (e: NotificationStreamEvent, id?: string) => void, signal?: AbortSignal, lastEventId?: string): Promise<void> {
    return this.readEvents(`/notifications/stream?household_id=${hid}`, (event, data, id) => {
      if (event === "unread" || event === "notification" || event === "reset") onEvent({ type: event, data } as NotificationStreamEvent, id);
      return event !== "end";
    }, signal, lastEventId ? { "Last-Event-ID": lastEventId } : undefined);
  }

  /** Reads a text/event-stream with fetch, so the bearer token can be sent
   * (and refreshed once on a 401). onEvent returns false to stop reading. */
  private async readEvents(path: string, onEvent: (event: string, data: any, id?: string) => boolean,
    signal?: AbortSignal, headers?: Record<string, string>): Promise<void> {
    const r = await this.raw("GET", path, undefined, { signal, headers: { Accept: "text/event-stream", ...headers } });
    if (!r.ok) throw new SpidyError(await detail(r, `HTTP ${r.status}`), r.status);
    if (!r.body || !this.canStream) throw new SpidyError("Streaming is not available here", r.status, "stream_unsupported");
    const reader = r.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) return;
        buffer += decoder.decode(value, { stream: true });
        let cut: number;
        while ((cut = buffer.indexOf("\n\n")) >= 0) {
          const lines = buffer.slice(0, cut).split("\n");
          buffer = buffer.slice(cut + 2);
          const event = lines.find((l) => l.startsWith("event: "))?.slice(7);
          const id = lines.find((l) => l.startsWith("id: "))?.slice(4);
          const data = lines.filter((l) => l.startsWith("data: ")).map((l) => l.slice(6)).join("\n");
          if (event && data && onEvent(event, JSON.parse(data), id) === false) return;
        }
      }
    } finally {
      reader.cancel().catch(() => {});
    }
  }

  // ---------------------------------------------------------------- household (Phase 2)
  /** GET under /api/v1 (bearer only). */
  get = <T = any>(path: string) => this.request<T>("GET", path);
  /** Device-signed write under /api/v1. */
  send = <T = any>(method: "POST" | "PATCH" | "PUT" | "DELETE", path: string, body?: unknown) =>
    this.request<T>(method, path, body, { signed: true });
  async downloadExport(actionId: string): Promise<string> {
    const data = await this.get(`/me/export/${actionId}`);
    return JSON.stringify(data, null, 2);
  }
  approve = (id: string, payloadHash: string | null | undefined, stepUp?: string) =>
    this.request<ActionResult>("POST", `/actions/${id}/authorize`, { payload_hash: payloadHash ?? null },
      { signed: true, headers: stepUp ? { "X-Spidy-StepUp": stepUp } : undefined });
  decline = (id: string) => this.request<any>("POST", `/actions/${id}/cancel`, {}, { signed: true });
  extractDocument = (imageBase64: string, mimeType = "image/jpeg") => this.inHousehold(
    (hid) => this.request<Extraction>("POST", `/households/${hid}/documents/extract`, { image_base64: imageBase64, mime_type: mimeType }, { signed: true }),
    this.noHousehold, ALL_RECORDS);
  saveDocument = (doc: { member_name?: string; member_id?: string; doc_type: string; number?: string | null; expiry_date: string; issue_date?: string | null; source?: "manual" | "scan" }) =>
    this.inHousehold((hid) => this.request<any>("POST", `/households/${hid}/documents`, doc, { signed: true }), this.noHousehold, ALL_RECORDS);
  // Notification feed (Screen 16; ADR 0015). Reads are bearer-only; marking read is a signed L1 write.
  notifications = (hid: string, o: { cursor?: string | null; limit?: number } = {}) =>
    this.get<NotificationPage>(`/households/${hid}/notifications?limit=${o.limit ?? 30}${o.cursor ? `&cursor=${encodeURIComponent(o.cursor)}` : ""}`);
  markNotificationRead = (id: string) => this.send<any>("POST", `/notifications/${id}/read`);
  markAllNotificationsRead = (hid: string) => this.send<{ marked: number; unread: number }>("POST", `/households/${hid}/notifications/read-all`);
  // Passkeys (ADR 0016, 0017): add one to this account, list, remove.
  passkeys = () => this.get<{ id: string; name: string | null; created_at: string | null; last_used_at: string | null }[]>("/auth/passkeys");
  async addPasskey(name: string): Promise<void> {
    const { challenge_id, options } = await this.request<any>("POST", "/auth/passkey/register/options", {});
    const credential = await createPasskey(options);
    await this.send("POST", "/auth/passkey/register/verify", { challenge_id, credential, name });
  }
  removePasskey = (id: string) => this.send("DELETE", `/auth/passkeys/${id}`);
  /** L4 step-up: a passkey check bound to this action; returns the X-Spidy-StepUp value. */
  async stepUp(actionId: string): Promise<string> {
    const { challenge_id, options } = await this.request<any>("POST", `/actions/${actionId}/step-up/options`, {});
    return stepUpHeader(challenge_id, await getPasskey(options));
  }
  calendarUrl = (actionId: string) => `${this.opts.baseUrl}/api/v1/compliance/actions/${actionId}/calendar.ics`;
  async calendarText(actionId: string): Promise<string> {
    const r = await this.raw("GET", `/compliance/actions/${actionId}/calendar.ics`);
    return r.text();
  }

  // ---------------------------------------------------------------- HTTP
  /**
   * One API call. A signed write carries an `Idempotency-Key` (§14.5, ADR 0011,
   * ADR 0028), the same on every try of that write. So it is tried once more
   * after a dropped connection (the first try may have reached the server: the
   * server then answers with the stored result instead of acting twice), and
   * again after `409 idempotency_in_progress` once its `Retry-After` has passed.
   */
  async request<T>(method: string, path: string, body?: unknown, o: RequestOptions = {}): Promise<T> {
    const write = !!o.signed && method !== "GET";
    const opts: RequestOptions = write ? { ...o, idempotencyKey: o.idempotencyKey ?? uuid4() } : o;
    let r: Response;
    for (let attempt = 0; ; attempt++) {
      try {
        r = await this.raw(method, path, body, opts);
      } catch (e) {
        if (write && attempt === 0 && !(e instanceof SpidyError)) {
          await sleep(600);
          continue;
        }
        throw e;
      }
      if (write && r.status === 409 && attempt < 3 && r.headers.get("Retry-After")) {
        const code = (await r.clone().json().catch(() => ({}))).code;
        if (code === "idempotency_in_progress") {
          await sleep(1000 * Math.min(5, Number(r.headers.get("Retry-After")) || 1));
          continue;
        }
      }
      break;
    }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      const retryAfter = Number(r.headers.get("Retry-After")) || undefined;
      throw new SpidyError(typeof data.detail === "string" ? data.detail : `HTTP ${r.status}`, r.status, data.code, data.trace_id,
        retryAfter, data && typeof data === "object" ? data : undefined);
    }
    return data as T;
  }

  private async raw(method: string, path: string, body?: unknown, o: RequestOptions = {}, retried = false): Promise<Response> {
    const fullPath = `/api/v1${path}`;
    const text = body === undefined ? "" : JSON.stringify(body);
    const headers: Record<string, string> = {};
    if (this.access) headers.Authorization = `Bearer ${this.access}`;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (o.signed) Object.assign(headers, await this.signedHeaders(method, fullPath.split("?")[0], text));
    if (o.idempotencyKey) headers["Idempotency-Key"] = o.idempotencyKey;
    if (o.headers) Object.assign(headers, o.headers);
    const r = await reach(fetch(this.opts.baseUrl + fullPath, { method, headers, body: body === undefined ? undefined : text, signal: o.signal }));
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
    // Too many refreshes from this network: keep the session and say so, rather than signing out (ADR 0059).
    if (r.status === 429) throw await limited(r);
    if (!r.ok) return false;
    const t = await r.json();
    await this.setTokens(t.access_token, t.refresh_token ?? this.refresh);
    return true;
  }

  /** The new demo's device key, while the browser is still saving it. */
  private keySaved: Promise<void> | null = null;

  private async setTokens(access: string, refresh: string | null): Promise<void> {
    this.access = access;
    this.refresh = refresh;
    if (!refresh) return;
    const saving = this.keySaved;
    if (!saving) return this.opts.store.set(K_REFRESH, refresh);
    // The session is kept only once its device key is: a reload never finds one without the other.
    saving.then(async () => {
      if (this.keySaved === saving) this.keySaved = null;
      if (this.refresh === refresh) await this.opts.store.set(K_REFRESH, refresh); // not if signed out or renewed meanwhile
    }).catch(() => {});
  }

  private post(path: string, body: unknown): Promise<Response> {
    return reach(fetch(`${this.opts.baseUrl}/api/v1${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }));
  }
}

/** Notes whether SPIDY answered (any response) or could not be reached (no response; not a cancel). */
async function reach(request: Promise<Response>): Promise<Response> {
  try {
    const r = await request;
    setOnline(true);
    return r;
  } catch (e: any) {
    if (e?.name !== "AbortError") setOnline(false);
    throw e;
  }
}

/** A 429 from a sign-in route, with the server's message and its Retry-After. */
async function limited(r: Response): Promise<SpidyError> {
  const after = Number(r.headers.get("Retry-After"));
  return new SpidyError(await detail(r, "Too many attempts. Please wait a few minutes."), 429, "rate_limited",
    undefined, Number.isFinite(after) && after > 0 ? after : undefined);
}

async function detail(r: Response, fallback: string): Promise<string> {
  const data = await r.json().catch(() => ({}));
  return typeof data.detail === "string" ? data.detail : fallback;
}
