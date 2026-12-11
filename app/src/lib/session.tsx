import "./polyfills";

import { SpidyClient } from "./client";
import { platformIdentity } from "./platform";
import React, { createContext, useContext, useEffect, useMemo, useState } from "react";

interface Session {
  client: SpidyClient;
  ready: boolean;
  signedIn: boolean;
  signIn: (email: string, password: string, create: boolean) => Promise<void>;
  signInWithPasskey: () => Promise<void>;
  /** The judge demo (ADR 0048): a short-lived account with the synthetic family, no sign-in. */
  startDemo: () => Promise<void>;
  signOut: () => Promise<void>;
  /** A message for the sign-in screen, such as "your account is closed" (ADR 0032). */
  notice: string | null;
  /** Changes when the user opens another household (ADR 0033): the signed-in screens start again. */
  householdKey: number;
}

const SessionContext = createContext<Session | null>(null);

/** `baseUrl`: backend origin. The app passes it (EXPO_PUBLIC_SPIDY_API_URL is
 * inlined only in app code), e.g. http://127.0.0.1:8000 over adb reverse. */
export function SessionProvider({ baseUrl, namespace, deviceName, children }: { baseUrl: string; namespace: string; deviceName: string; children: React.ReactNode }) {
  const [ready, setReady] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [householdKey, setHouseholdKey] = useState(0);
  const client = useMemo(() => {
    const { key, store } = platformIdentity(namespace);
    return new SpidyClient({ baseUrl, key, store, deviceName, onSignedOut: (text) => {
      setSignedIn(false);
      // Requests still in flight sign out again with no notice: they must not wipe it.
      if (text) setNotice(text);
    }, onHouseholdChanged: () => setHouseholdKey((n) => n + 1) });
  }, [baseUrl, namespace, deviceName]);

  useEffect(() => {
    client.restore().then(setSignedIn).catch(() => setSignedIn(false)).finally(() => setReady(true));
  }, [client]);

  const value: Session = {
    client,
    ready,
    signedIn,
    signIn: async (email, password, create) => {
      await client.signIn(email, password, create);
      setNotice(null);
      setSignedIn(true);
    },
    signInWithPasskey: async () => {
      await client.signInWithPasskey();
      setNotice(null);
      setSignedIn(true);
    },
    startDemo: async () => {
      await client.startDemo();
      setNotice(null);
      setSignedIn(true);
    },
    signOut: () => client.logout(),
    notice,
    householdKey,
  };
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const s = useContext(SessionContext);
  if (!s) throw new Error("useSession outside SessionProvider");
  return s;
}
