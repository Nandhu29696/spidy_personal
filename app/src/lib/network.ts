// Whether the app can reach SPIDY (FIGMA_SPEC C23, OfflineBanner; ADR 0035).
// Two signals feed it: the browser's online and offline events (web), and the
// client's own requests: a request that fails before any response marks the
// app offline, and any response marks it online again. Android has no event
// here, so there the requests alone decide (the desk polls every 5 seconds).
import { useEffect, useState } from "react";

type Listener = (online: boolean) => void;

let online = typeof navigator !== "undefined" && typeof navigator.onLine === "boolean" ? navigator.onLine : true;
const listeners = new Set<Listener>();

export function isOnline(): boolean {
  return online;
}

export function setOnline(next: boolean): void {
  if (next === online) return;
  online = next;
  listeners.forEach((l) => l(next));
}

export function onConnectivity(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
  window.addEventListener("online", () => setOnline(true));
  window.addEventListener("offline", () => setOnline(false));
}

/** True while the app can reach SPIDY, as far as it knows. */
export function useOnline(): boolean {
  const [value, setValue] = useState(online);
  useEffect(() => {
    setValue(online);
    return onConnectivity(setValue);
  }, []);
  return value;
}
