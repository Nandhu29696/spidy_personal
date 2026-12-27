/** A device identity key. The private key never leaves the platform keystore
 * where one exists (WebCrypto non-extractable key on web). */
export interface DeviceKey {
  /** "web" | "android" | "ios" — sent when registering the device. */
  platform: "web" | "android" | "ios";
  /** True when the private key is hardware/OS-protected and not readable by app code. */
  hardwareBacked: boolean;
  publicKeyPem(): Promise<string>;
  /** Web: a new key, in use at once; resolves when it is saved. A browser can take
   * seconds to open its storage the first time, and a new demo need not wait for that. */
  fresh?(): Promise<void>;
  /** ECDSA P-256 / SHA-256 signature (raw r||s or DER; the backend accepts both). */
  sign(data: Uint8Array): Promise<Uint8Array>;
}

/** Small async key-value store for tokens and the device id. */
export interface KeyValueStore {
  get(key: string): Promise<string | null>;
  set(key: string, value: string): Promise<void>;
  remove(key: string): Promise<void>;
}

export function toPem(spkiDer: Uint8Array): string {
  const b64 = base64(spkiDer);
  return `-----BEGIN PUBLIC KEY-----\n${b64.match(/.{1,64}/g)!.join("\n")}\n-----END PUBLIC KEY-----\n`;
}

const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
export function base64(bytes: Uint8Array): string {
  let out = "";
  for (let i = 0; i < bytes.length; i += 3) {
    const n = (bytes[i] << 16) | ((bytes[i + 1] ?? 0) << 8) | (bytes[i + 2] ?? 0);
    out += B64[(n >> 18) & 63] + B64[(n >> 12) & 63];
    out += i + 1 < bytes.length ? B64[(n >> 6) & 63] : "=";
    out += i + 2 < bytes.length ? B64[n & 63] : "=";
  }
  return out;
}
