// Browser WebAuthn for passkeys (ADR 0016, ADR 0017). The server sends
// options as JSON (base64url for binary fields); this turns them into the
// browser's ArrayBuffer form, runs navigator.credentials.create/get, and
// returns the credential as JSON in the shape py_webauthn verifies. The
// conversions are written out by hand so the code does not depend on the
// newer PublicKeyCredential.parse*FromJSON / toJSON helpers.
//
// Native Android needs a passkey module and a development build (blocked on
// the phone), so `passkeysAvailable()` is false there and the app hides or
// explains the buttons.

type Json = Record<string, any>;

function fromB64url(s: string): ArrayBuffer {
  const b64 = s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4);
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
}

function toB64url(buf: ArrayBuffer | null | undefined): string | undefined {
  if (!buf) return undefined;
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

const descriptors = (list?: Json[]) => list?.map((c) => ({ ...c, id: fromB64url(c.id) }));

/** True where this platform can run a passkey ceremony (a browser with WebAuthn). */
export function passkeysAvailable(): boolean {
  const g = globalThis as any;
  return typeof g.PublicKeyCredential !== "undefined" && !!g.navigator?.credentials?.create && !!g.isSecureContext;
}

/** The user cancelled or the authenticator refused: not an error to show in red. */
export function isPasskeyCancel(e: any): boolean {
  return e?.name === "NotAllowedError" || e?.name === "AbortError";
}

export async function createPasskey(options: Json): Promise<Json> {
  const publicKey = {
    ...options,
    challenge: fromB64url(options.challenge),
    user: { ...options.user, id: fromB64url(options.user.id) },
    excludeCredentials: descriptors(options.excludeCredentials),
  };
  const cred = (await navigator.credentials.create({ publicKey } as any)) as any;
  const r = cred.response;
  return {
    id: cred.id, rawId: toB64url(cred.rawId), type: cred.type,
    response: {
      clientDataJSON: toB64url(r.clientDataJSON), attestationObject: toB64url(r.attestationObject),
      transports: typeof r.getTransports === "function" ? r.getTransports() : undefined,
    },
    authenticatorAttachment: cred.authenticatorAttachment ?? undefined,
    clientExtensionResults: cred.getClientExtensionResults?.() ?? {},
  };
}

export async function getPasskey(options: Json): Promise<Json> {
  const publicKey = { ...options, challenge: fromB64url(options.challenge), allowCredentials: descriptors(options.allowCredentials) };
  const cred = (await navigator.credentials.get({ publicKey } as any)) as any;
  const r = cred.response;
  return {
    id: cred.id, rawId: toB64url(cred.rawId), type: cred.type,
    response: {
      clientDataJSON: toB64url(r.clientDataJSON), authenticatorData: toB64url(r.authenticatorData),
      signature: toB64url(r.signature), userHandle: toB64url(r.userHandle),
    },
    authenticatorAttachment: cred.authenticatorAttachment ?? undefined,
    clientExtensionResults: cred.getClientExtensionResults?.() ?? {},
  };
}

/** The `X-Spidy-StepUp` header value: base64url of {challenge_id, credential}. */
export function stepUpHeader(challengeId: string, credential: Json): string {
  const bytes = new TextEncoder().encode(JSON.stringify({ challenge_id: challengeId, credential }));
  return toB64url(bytes.buffer as ArrayBuffer)!;
}
