import { p256 } from "@noble/curves/p256";
import { sha256 } from "@noble/hashes/sha256";
import { bytesToHex, hexToBytes } from "@noble/hashes/utils";
import { Platform } from "react-native";
import * as SecureStore from "expo-secure-store";

import { DeviceKey, KeyValueStore, toPem } from "./keys";

// ------------------------------------------------------------------ web
// Non-extractable WebCrypto key kept in IndexedDB: page scripts can use it to
// sign but can never read the private key (same scheme as the web console).

function idb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open("spidy-app", 1);
    req.onupgradeneeded = () => req.result.createObjectStore("keys");
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
async function idbGet<T>(k: string): Promise<T | undefined> {
  const db = await idb();
  return new Promise((r) => {
    const q = db.transaction("keys").objectStore("keys").get(k);
    q.onsuccess = () => r(q.result as T);
    q.onerror = () => r(undefined);
  });
}
async function idbPut(k: string, v: unknown): Promise<void> {
  const db = await idb();
  return new Promise((r, reject) => {
    const t = db.transaction("keys", "readwrite");
    t.objectStore("keys").put(v, k);
    t.oncomplete = () => r();
    t.onabort = () => reject(t.error);
  });
}

function webKey(namespace: string): DeviceKey {
  const make = (): Promise<CryptoKeyPair> =>
    crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, false, ["sign", "verify"]);
  const open = async () => {
    let pair = await idbGet<CryptoKeyPair>(`${namespace}.identity`);
    if (!pair) {
      pair = await make();
      await idbPut(`${namespace}.identity`, pair);
    }
    return pair;
  };
  // One lookup shared by every caller, so two at once never make two keys; a failed one is tried again.
  let pair: Promise<CryptoKeyPair> | undefined;
  const load = () => (pair ??= open().catch((e) => { pair = undefined; throw e; }));
  return {
    platform: "web",
    hardwareBacked: true, // non-extractable: not readable by app code
    async fresh() {
      const made = make();
      pair = made;
      await idbPut(`${namespace}.identity`, await made);
    },
    async publicKeyPem() {
      const spki = await crypto.subtle.exportKey("spki", (await load()).publicKey);
      return toPem(new Uint8Array(spki));
    },
    async sign(data) {
      const sig = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, (await load()).privateKey, data as Uint8Array<ArrayBuffer>);
      return new Uint8Array(sig);
    },
  };
}

function webStore(namespace: string): KeyValueStore {
  return {
    get: async (k) => localStorage.getItem(`${namespace}.${k}`),
    set: async (k, v) => localStorage.setItem(`${namespace}.${k}`, v),
    remove: async (k) => localStorage.removeItem(`${namespace}.${k}`),
  };
}

// ------------------------------------------------------------------ native
// Interim: a software P-256 key stored in Expo SecureStore (encrypted at rest
// by the Android Keystore / iOS Keychain) and used in JS memory to sign.
// It is reported as NOT hardware-backed. A Keystore native module (private
// key never in app memory) replaces this; see competition/SPIDY_TWO_PRODUCT_PLAN.md.

const SPKI_P256_PREFIX = hexToBytes("3059301306072a8648ce3d020106082a8648ce3d030107034200");

function nativeKey(namespace: string): DeviceKey {
  const slot = `${namespace}.identity_p256`;
  let priv: Uint8Array | undefined;
  const load = async () => {
    if (priv) return priv;
    const saved = await SecureStore.getItemAsync(slot);
    if (saved) priv = hexToBytes(saved);
    else {
      priv = p256.utils.randomPrivateKey();
      await SecureStore.setItemAsync(slot, bytesToHex(priv));
    }
    return priv;
  };
  return {
    platform: Platform.OS === "ios" ? "ios" : "android",
    hardwareBacked: false,
    async publicKeyPem() {
      const pub = p256.getPublicKey(await load(), false); // 65-byte uncompressed point
      const spki = new Uint8Array(SPKI_P256_PREFIX.length + pub.length);
      spki.set(SPKI_P256_PREFIX);
      spki.set(pub, SPKI_P256_PREFIX.length);
      return toPem(spki);
    },
    async sign(data) {
      return p256.sign(sha256(data), await load()).toCompactRawBytes(); // raw r||s (P1363)
    },
  };
}

function nativeStore(namespace: string): KeyValueStore {
  const key = (k: string) => `${namespace}.${k}`.replace(/[^A-Za-z0-9._-]/g, "_");
  return {
    get: (k) => SecureStore.getItemAsync(key(k)),
    set: (k, v) => SecureStore.setItemAsync(key(k), v),
    remove: (k) => SecureStore.deleteItemAsync(key(k)),
  };
}

/** Device key + token store for this platform. `namespace` keeps the Personal
 * and Business apps apart when both run in the same browser. */
export function platformIdentity(namespace: string): { key: DeviceKey; store: KeyValueStore } {
  return Platform.OS === "web"
    ? { key: webKey(namespace), store: webStore(namespace) }
    : { key: nativeKey(namespace), store: nativeStore(namespace) };
}
