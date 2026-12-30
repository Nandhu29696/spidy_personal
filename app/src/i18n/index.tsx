// English/Arabic resource bundle (en.json, ar.json) and the helpers every
// screen uses: t() with {placeholders}, plural forms (Arabic has six), dates,
// "expires in" phrases, document labels and the reading direction.
//
// Layout direction is set on the root view (style `direction`), so rows and
// start/end paddings mirror on web and Android without an app restart.
// Digits stay Western (0-9) in both languages, as the design specifies.
import * as SecureStore from "expo-secure-store";
import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { Platform } from "react-native";

import ar from "./ar.json";
import en from "./en.json";

export type Lang = "en" | "ar";
type Bundle = typeof en;
const BUNDLES: Record<Lang, unknown> = { en, ar };
const STORE_KEY = "spidy.personal.lang";

type PluralForms = { zero?: string; one?: string; two?: string; few?: string; many?: string; other: string };

/** CLDR plural category: English has one/other, Arabic zero/one/two/few/many/other. */
export function pluralCategory(lang: Lang, n: number): keyof PluralForms {
  const abs = Math.abs(n);
  if (lang === "en") return abs === 1 ? "one" : "other";
  const m = abs % 100;
  if (abs === 0) return "zero";
  if (abs === 1) return "one";
  if (abs === 2) return "two";
  if (m >= 3 && m <= 10) return "few";
  if (m >= 11 && m <= 99) return "many";
  return "other";
}

function lookup(bundle: unknown, path: string): unknown {
  return path.split(".").reduce<any>((node, part) => (node == null ? undefined : node[part]), bundle);
}

function fill(template: string, vars: Record<string, string | number> = {}): string {
  return template.replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined ? String(vars[k]) : `{${k}}`));
}

export interface I18n {
  lang: Lang;
  rtl: boolean;
  setLang: (lang: Lang) => void;
  toggle: () => void;
  /** Look up a string; falls back to English, then to the key itself. */
  t: (key: string, vars?: Record<string, string | number>) => string;
  /** Plural lookup: the key must hold {one, other, ...} forms; {n} is filled in. */
  tn: (key: string, n: number, vars?: Record<string, string | number>) => string;
  list: (key: string) => string[];
  docLabel: (docType: string, fallback?: string) => string;
  /** "expired 3 days ago", "expires in 12 days", "valid for 2 years". */
  when: (daysLeft: number, short?: boolean) => string;
  /** 2026-12-27 -> "Sun 27 Dec" (en) or "الأحد 27 ديسمبر" (ar), Western digits. */
  date: (iso: string, withWeekday?: boolean) => string;
  /** 2015-01-05 -> "5 Jan 2015": for a date that can be years away, such as a birth date. */
  dateYear: (iso: string) => string;
}

const MONTHS: Record<Lang, string[]> = {
  en: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
  ar: ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"],
};
const WEEKDAYS: Record<Lang, string[]> = {
  en: ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
  ar: ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"],
};

export function makeI18n(lang: Lang, setLang: (l: Lang) => void): I18n {
  const bundle = BUNDLES[lang];
  const raw = (key: string) => lookup(bundle, key) ?? lookup(en, key);
  const t = (key: string, vars?: Record<string, string | number>) => {
    const v = raw(key);
    return typeof v === "string" ? fill(v, vars) : key;
  };
  const tn = (key: string, n: number, vars?: Record<string, string | number>) => {
    const forms = raw(key) as PluralForms | undefined;
    if (!forms || typeof forms !== "object") return key;
    const form = forms[pluralCategory(lang, n)] ?? forms.other;
    return fill(form, { n, ...vars });
  };
  const span = (days: number) => {
    const abs = Math.abs(days);
    if (abs < 60) return tn("unit.days", abs);
    if (abs < 730) return tn("unit.months", Math.round(abs / 30));
    return tn("unit.years", Math.round(abs / 365));
  };
  const date = (iso: string, withWeekday = true) => {
    const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
    if (!y || !m || !d) return iso;
    const day = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
    const core = `${d} ${MONTHS[lang][m - 1]}`;
    return withWeekday ? `${WEEKDAYS[lang][day]} ${core}` : core;
  };
  return {
    lang,
    rtl: lang === "ar",
    setLang,
    toggle: () => setLang(lang === "en" ? "ar" : "en"),
    t,
    tn,
    list: (key) => {
      const v = raw(key);
      return Array.isArray(v) ? (v as string[]) : [];
    },
    docLabel: (docType, fallback) => {
      const v = lookup(bundle, `doc.${docType}`);
      return typeof v === "string" ? v : fallback ?? docType.replace(/_/g, " ");
    },
    when: (days, short) => {
      const p = short ? "when.short." : "when.";
      if (days < 0) return t(`${p}expiredAgo`, { d: span(days) });
      if (days === 0) return t(`${p}today`);
      if (!short && days >= 730) return t("when.validFor", { d: span(days) });
      return t(`${p}in`, { d: span(days) });
    },
    date,
    dateYear: (iso) => `${date(iso, false)} ${iso.slice(0, 4)}`,
  };
}

const I18nContext = createContext<I18n>(makeI18n("en", () => {}));

async function loadLang(): Promise<Lang | null> {
  try {
    const v = Platform.OS === "web" ? globalThis.localStorage?.getItem(STORE_KEY) : await SecureStore.getItemAsync(STORE_KEY);
    return v === "ar" || v === "en" ? v : null;
  } catch {
    return null;
  }
}

async function saveLang(lang: Lang): Promise<void> {
  try {
    if (Platform.OS === "web") globalThis.localStorage?.setItem(STORE_KEY, lang);
    else await SecureStore.setItemAsync(STORE_KEY, lang);
  } catch {
    // Preference only; losing it is harmless.
  }
}

export function I18nProvider({ children, initial = "en" }: { children: React.ReactNode; initial?: Lang }) {
  const [lang, setLangState] = useState<Lang>(initial);
  useEffect(() => {
    loadLang().then((saved) => saved && setLangState(saved));
  }, []);
  useEffect(() => {
    if (Platform.OS === "web" && typeof document !== "undefined") {
      document.documentElement.lang = lang;
      document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    }
  }, [lang]);
  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    saveLang(next);
  }, []);
  const value = useMemo(() => makeI18n(lang, setLang), [lang, setLang]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export const useI18n = () => useContext(I18nContext);

export type { Bundle };
