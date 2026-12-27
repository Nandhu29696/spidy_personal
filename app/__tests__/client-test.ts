// The API client (lib/client.ts): every approval is signed with the device key
// over METHOD\nPATH\nsha256(body)\nts\nnonce, carries one Idempotency-Key on
// every try, and errors keep the server's code. fetch is a stand-in: nothing
// here reaches a network.
import { sha256 } from "@noble/hashes/sha256";
import { bytesToHex, utf8ToBytes } from "@noble/hashes/utils";

import { isOnline, setOnline, SpidyClient, SpidyError, uuid4 } from "../src/lib";
import { limitMessage } from "../src/lib/limits";
import type { DeviceKey, KeyValueStore } from "../src/lib";

type Call = { url: string; method: string; headers: Record<string, string>; body?: string };
type Reply = { status?: number; body?: unknown; headers?: Record<string, string> } | Error;

function fakeResponse(r: Exclude<Reply, Error>) {
  const status = r.status ?? 200;
  const res = {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: (k: string) => r.headers?.[k] ?? null },
    json: async () => r.body ?? {},
    text: async () => JSON.stringify(r.body ?? {}),
    clone: () => res,
  };
  return res;
}

function setup(replies: Record<string, Reply[]>, saved: Record<string, string> = { "spidy.refresh": "r1", "spidy.device": "dev1" }) {
  const calls: Call[] = [];
  const signed: string[] = [];
  const kv = new Map(Object.entries(saved));
  const store: KeyValueStore = {
    get: async (k) => kv.get(k) ?? null,
    set: async (k, v) => void kv.set(k, v),
    remove: async (k) => void kv.delete(k),
  };
  const key: DeviceKey = {
    platform: "web", hardwareBacked: true,
    publicKeyPem: async () => "PEM",
    sign: async (data) => { signed.push(new TextDecoder().decode(data)); return new Uint8Array([1, 2, 3]); },
  };
  (globalThis as any).fetch = jest.fn(async (url: string, init: any = {}) => {
    const path = url.replace("https://spidy.test", "").split("?")[0];
    calls.push({ url, method: init.method ?? "GET", headers: init.headers ?? {}, body: init.body });
    const queue = replies[path];
    const next = queue?.length ? queue.shift()! : { status: 404, body: { detail: "no stand-in" } };
    if (next instanceof Error) throw next;
    return fakeResponse(next);
  });
  const signedOut = jest.fn();
  const client = new SpidyClient({ baseUrl: "https://spidy.test", key, store, deviceName: "test", onSignedOut: signedOut });
  return { client, calls, signed, kv, signedOut, key };
}

const REFRESH = "/api/v1/auth/refresh";
const AUTHORIZE = "/api/v1/actions/act1/authorize";

describe("SpidyClient", () => {
  afterEach(() => setOnline(true));

  it("signs an approval over method, path, body hash, time and nonce", async () => {
    const { client, calls, signed } = setup({
      [REFRESH]: [{ body: { access_token: "a1" } }],
      [AUTHORIZE]: [{ body: { status: "executed" } }],
    });
    expect(await client.restore()).toBe(true);
    await client.approve("act1", "hash1");

    const call = calls.find((c) => c.url.endsWith("/authorize"))!;
    expect(call.method).toBe("POST");
    expect(call.body).toBe(JSON.stringify({ payload_hash: "hash1" }));
    const h = call.headers;
    expect(h.Authorization).toBe("Bearer a1");
    expect(h["X-Spidy-Device"]).toBe("dev1");
    expect(h["X-Spidy-Signature"]).toBe("AQID");
    expect(h["Idempotency-Key"]).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    expect(signed).toEqual([[
      "POST", AUTHORIZE, bytesToHex(sha256(utf8ToBytes(call.body!))), h["X-Spidy-Timestamp"], h["X-Spidy-Nonce"],
    ].join("\n")]);
  });

  it("sends an L4 passkey proof only when there is one", async () => {
    const { client, calls } = setup({
      [REFRESH]: [{ body: { access_token: "a1" } }],
      [AUTHORIZE]: [{ body: {} }, { body: {} }],
    });
    await client.restore();
    await client.approve("act1", "h", "proof");
    await client.approve("act1", "h");
    const sent = calls.filter((c) => c.url.endsWith("/authorize")).map((c) => c.headers["X-Spidy-StepUp"]);
    expect(sent).toEqual(["proof", undefined]);
  });

  it("tries a dropped approval once more with the same Idempotency-Key and a new nonce", async () => {
    const { client, calls } = setup({
      [REFRESH]: [{ body: { access_token: "a1" } }],
      [AUTHORIZE]: [new TypeError("network down"), { body: { status: "executed" } }],
    });
    await client.restore();
    await expect(client.approve("act1", "h")).resolves.toEqual({ status: "executed" });
    const tries = calls.filter((c) => c.url.endsWith("/authorize"));
    expect(tries).toHaveLength(2);
    expect(tries[0].headers["Idempotency-Key"]).toBe(tries[1].headers["Idempotency-Key"]);
    expect(tries[0].headers["X-Spidy-Nonce"]).not.toBe(tries[1].headers["X-Spidy-Nonce"]);
  });

  it("waits out 409 idempotency_in_progress, then reads the stored result", async () => {
    const { client, calls } = setup({
      [REFRESH]: [{ body: { access_token: "a1" } }],
      [AUTHORIZE]: [{ status: 409, body: { code: "idempotency_in_progress" }, headers: { "Retry-After": "1" } }, { body: { status: "executed" } }],
    });
    await client.restore();
    await expect(client.approve("act1", "h")).resolves.toEqual({ status: "executed" });
    expect(calls.filter((c) => c.url.endsWith("/authorize"))).toHaveLength(2);
  });

  it("refuses to sign on a device that is not registered", async () => {
    const { client, calls } = setup({ [REFRESH]: [{ body: { access_token: "a1" } }] }, { "spidy.refresh": "r1" });
    await client.restore();
    await expect(client.approve("act1", "h")).rejects.toThrow("This device is not registered");
    expect(calls.some((c) => c.url.endsWith("/authorize"))).toBe(false);
  });

  it("keeps the server's code, Retry-After and body on an error", async () => {
    const { client } = setup({
      [REFRESH]: [{ body: { access_token: "a1" } }],
      [AUTHORIZE]: [{ status: 429, body: { detail: "Monthly allowance used", code: "quota_exceeded", renews_on: "2027-01-01" }, headers: { "Retry-After": "120" } }],
    });
    await client.restore();
    const e: SpidyError = await client.approve("act1", "h").catch((x) => x);
    expect(e).toBeInstanceOf(SpidyError);
    expect([e.status, e.code, e.retryAfter, e.message]).toEqual([429, "quota_exceeded", 120, "Monthly allowance used"]);
    expect(e.problem?.renews_on).toBe("2027-01-01");
    const tr = (k: string, v?: Record<string, string | number>) => `${k}${v ? JSON.stringify(v) : ""}`;
    expect(limitMessage(e, tr, (iso) => `on ${iso}`)).toBe('ask.quotaReached{"date":"on 2027-01-01"}');
  });

  it("refreshes an expired session once and repeats the call", async () => {
    const { client, calls } = setup({
      [REFRESH]: [{ body: { access_token: "a1" } }, { body: { access_token: "a2" } }],
      [AUTHORIZE]: [{ status: 401 }, { body: { status: "executed" } }],
    });
    await client.restore();
    await client.approve("act1", "h");
    const tries = calls.filter((c) => c.url.endsWith("/authorize")).map((c) => c.headers.Authorization);
    expect(tries).toEqual(["Bearer a1", "Bearer a2"]);
  });

  it("signs out and forgets the refresh token when the session cannot be renewed", async () => {
    const { client, kv, signedOut } = setup({
      [REFRESH]: [{ body: { access_token: "a1" } }, { status: 401 }],
      [AUTHORIZE]: [{ status: 401 }],
    });
    await client.restore();
    await expect(client.approve("act1", "h")).rejects.toMatchObject({ status: 401, message: "Signed out" });
    expect(signedOut).toHaveBeenCalled();
    expect(kv.has("spidy.refresh")).toBe(false);
    expect(client.signedIn).toBe(false);
  });

  it("marks the app offline when SPIDY cannot be reached, and online again on any answer", async () => {
    const { client } = setup({
      [REFRESH]: [new TypeError("offline"), { status: 500 }],
    });
    await expect(client.restore()).rejects.toThrow("offline");
    expect(isOnline()).toBe(false);
    await expect(client.restore()).resolves.toBe(false);
    expect(isOnline()).toBe(true);
  });

  const DEMO = () => ({
    "/api/v1/demo/start": [{ status: 201, body: { access_token: "a1" } }],
    "/api/v1/devices": [{ status: 201, body: { device: { id: "dev9" }, access_token: "a2", refresh_token: "r9" } }],
    "/api/v1/compliance/demo/seed": [{ body: {} }],
    "/api/v1/auth/logout": [{ body: {} }],
  });
  const tick = () => new Promise((r) => setTimeout(r, 0));

  it("opens the demo before the browser has saved its key, and keeps the session only after", async () => {
    const { client, calls, key, kv } = setup(DEMO(), {});
    let saved = () => {};
    key.fresh = jest.fn(() => new Promise<void>((r) => { saved = r; }));
    await client.startDemo();
    expect(key.fresh).toHaveBeenCalledTimes(1);
    expect(calls.map((c) => c.url.replace("https://spidy.test/api/v1", ""))).toEqual(["/demo/start", "/devices", "/compliance/demo/seed"]);
    expect(calls[2].headers["X-Spidy-Device"]).toBe("dev9");
    await tick();
    expect(kv.has("spidy.refresh")).toBe(false);
    saved();
    await tick();
    expect(kv.get("spidy.refresh")).toBe("r9");
  });

  it("does not bring back a demo that was signed out while its key was being saved, or whose key was not saved", async () => {
    const out = setup(DEMO(), {});
    let saved = () => {};
    out.key.fresh = () => new Promise<void>((r) => { saved = r; });
    await out.client.startDemo();
    await out.client.logout();
    saved();
    await tick();
    expect(out.kv.has("spidy.refresh")).toBe(false);

    const failed = setup(DEMO(), {});
    failed.key.fresh = () => Promise.reject(new Error("storage full"));
    await failed.client.startDemo();
    await tick();
    expect(failed.kv.has("spidy.refresh")).toBe(false);
  });

  it("keeps the session at once where the key is saved first (phones)", async () => {
    const { client, kv } = setup(DEMO(), {});
    await client.startDemo();
    expect(kv.get("spidy.refresh")).toBe("r9");
  });

  it("makes version 4 ids", () => {
    const ids = new Set(Array.from({ length: 50 }, uuid4));
    expect(ids.size).toBe(50);
    for (const id of ids) expect(id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  });
});

describe("limitMessage", () => {
  const tr = (k: string, v?: Record<string, string | number>) => `${k}${v ? JSON.stringify(v) : ""}`;
  it("names the AI switch and the hourly limit, and nothing else", () => {
    expect(limitMessage({ code: "ai_consent_off" }, tr, () => "")).toBe("ask.aiOff");
    expect(limitMessage({ status: 429, retryAfter: 61 }, tr, () => "")).toBe('ask.rateLimited{"minutes":2}');
    expect(limitMessage({ status: 500 }, tr, () => "")).toBeNull();
    // The whole server's day (ADR 0069) is its own message, not "try again in 600 minutes".
    expect(limitMessage({ code: "daily_budget_reached", status: 429, retryAfter: 36000 }, tr, () => "")).toBe("ask.dailyReached");
    // In the judge demo a used-up family is replaced with Start over, not next month.
    expect(limitMessage({ code: "quota_exceeded", status: 429 }, tr, () => "", true)).toBe("ask.quotaReachedDemo");
  });
});
