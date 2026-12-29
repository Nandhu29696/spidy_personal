// The tour visits every screen, ends on Home, and has its words in both languages.
import ar from "../src/i18n/ar.json";
import en from "../src/i18n/en.json";
import { STOPS } from "../src/home/Tour";

test("the tour opens every screen once and finishes on Home", () => {
  expect(STOPS.filter((s) => s.tab).map((s) => s.tab)).toEqual(["chat", "docs", "plan", "money", "more"]);
  expect(STOPS[STOPS.length - 1].tab).toBeUndefined();
});

test.each([["en", en], ["ar", ar]] as [string, any][])("every stop has a title, what, how and try in %s", (_lang, words) => {
  for (const stop of STOPS) {
    for (const part of ["title", "what", "how", "try"]) expect(words.tour[stop.key]?.[part]).toBeTruthy();
  }
});
