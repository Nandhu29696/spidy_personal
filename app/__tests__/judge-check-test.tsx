// The small fixes of the judge check (30 Dec 2026): dates with a year, web links on Home as in Chat, the weather's
// credit, a line that keeps counting, named text boxes, and no speech before the first click.
import React from "react";
import { act, render, screen } from "@testing-library/react-native";
import { Platform } from "react-native";
import * as Speech from "expo-speech";

import { speak } from "../src/home/voice";
import { I18nProvider, makeI18n } from "../src/i18n";
import { CommandBar, Sources, stepTitle, Working } from "../src/ui";

const en = makeI18n("en", () => {});
const ar = makeI18n("ar", () => {});
const WEATHER = { title: "Weather data by Open-Meteo.com (CC BY 4.0)", url: "https://open-meteo.com" };
const PAGE = { title: "GOV.UK", url: "https://www.gov.uk/check-uk-visa" };

describe("The judge check's small fixes", () => {
  it("writes a birth date with its year and no weekday, in both languages", () => {
    expect(en.t("members.born", { date: en.dateYear("2015-01-05") })).toBe("born 5 Jan 2015");
    expect(ar.dateYear("2015-01-05")).toBe("5 يناير 2015");
  });

  it("shows only Open-Meteo's credit under a weather answer", async () => {
    await render(<Sources sources={[WEATHER]} />);
    expect(screen.getByText(WEATHER.title)).toBeOnTheScreen();
    expect(screen.queryByText(en.t("chat.sourcesNote"))).toBeNull();
    expect(screen.queryByText(en.t("chat.sources"))).toBeNull();
  });

  it("keeps the note about rules when a web page was used", async () => {
    await render(<Sources sources={[PAGE, WEATHER]} />);
    expect(screen.getByRole("link", { name: en.t("chat.openSource", { site: "GOV.UK" }) })).toBeOnTheScreen();
    expect(screen.getByText(en.t("chat.sourcesNote"))).toBeOnTheScreen();
  });

  it("keeps the rules note for answers about rules: news gets none", async () => {
    await render(<Sources sources={[{ ...PAGE, rules: false }]} />);
    expect(screen.getByText(en.t("chat.sources"))).toBeOnTheScreen();
    expect(screen.queryByText(en.t("chat.sourcesNote"))).toBeNull();
  });

  it("names what the Guardian removed", () => {
    const step = (detail: object) => ({ agent: "guardian", kind: "grounding", title: "", detail }) as any;
    expect(stepTitle(step({ pack_claim_removed: true }), en.tn, en.t)).toBe(en.t("grounding.pack"));
    expect(stepTitle(step({ claims: 4, removed: true, ungrounded: [{}] }), en.tn, en.t))
      .toBe("Checked 4 facts in the answer: removed 1 not found in the web sources");
  });

  it("keeps counting while SPIDY works", async () => {
    jest.useFakeTimers();
    try {
      await render(<Working />);
      expect(screen.getByText(en.t("chat.thinking"))).toBeOnTheScreen();
      await act(async () => { jest.advanceTimersByTime(3000); });
      expect(screen.getByText(en.t("chat.thinkingFor", { n: 3 }))).toBeOnTheScreen();
    } finally {
      jest.useRealTimers();
    }
  });

  it("gives the question box an id", async () => {
    await render(<I18nProvider><CommandBar onSubmit={jest.fn()} placeholder="Ask" /></I18nProvider>);
    expect(screen.getByPlaceholderText("Ask").props.id ?? screen.getByPlaceholderText("Ask").props.nativeID).toBeTruthy();
  });

  it("says in the steps that a guessed nationality was removed", () => {
    const step: any = { agent: "guardian", kind: "grounding", title: "x", detail: { claims: 3, ungrounded: [{}], nationality_removed: true } };
    expect(stepTitle(step, en.tn, en.t)).toContain("removed a nationality");
    expect(stepTitle(step, ar.tn, ar.t)).toContain("جنسية");
  });

  it("does not try to speak before the first click", () => {
    const os = Platform.OS, nav = Object.getOwnPropertyDescriptor(globalThis, "navigator");
    const said = jest.spyOn(Speech, "speak").mockImplementation(() => {});
    const done = jest.fn();
    try {
      (Platform as any).OS = "web";
      Object.defineProperty(globalThis, "navigator", { value: { userActivation: { hasBeenActive: false } }, configurable: true });
      speak("Hello.", done);
      expect(done).toHaveBeenCalled();
      expect(said).not.toHaveBeenCalled();
    } finally {
      (Platform as any).OS = os;
      if (nav) Object.defineProperty(globalThis, "navigator", nav);
    }
  });
});
