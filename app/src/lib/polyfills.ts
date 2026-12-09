// Hermes has no WebCrypto; @noble needs crypto.getRandomValues for nonces and keys.
import { getRandomValues } from "expo-crypto";

const g = globalThis as any;
if (!g.crypto) g.crypto = {};
if (!g.crypto.getRandomValues) g.crypto.getRandomValues = getRandomValues;
