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
  signOut: () => Promise<void>;
}

const SessionContext = createContext<Session | null>(null);

/** `baseUrl`: backend origin. The app passes it (EXPO_PUBLIC_SPIDY_API_URL is
 * inlined only in app code), e.g. http://127.0.0.1:8000 over adb reverse. */
export function SessionProvider({ baseUrl, namespace, deviceName, children }: { baseUrl: string; namespace: string; deviceName: string; children: React.ReactNode }) {
  const [ready, setReady] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const client = useMemo(() => {
    const { key, store } = platformIdentity(namespace);
    return new SpidyClient({ baseUrl, key, store, deviceName, onSignedOut: () => setSignedIn(false) });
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
      setSignedIn(true);
    },
    signInWithPasskey: async () => {
      await client.signInWithPasskey();
      setSignedIn(true);
    },
    signOut: () => client.signOut(),
  };
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const s = useContext(SessionContext);
  if (!s) throw new Error("useSession outside SessionProvider");
  return s;
}
