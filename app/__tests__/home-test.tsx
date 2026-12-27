// Home's agent pieces: "SPIDY's agents" (home/Agents.tsx) and "SPIDY caught this"
// (home/Caught.tsx), with the synthetic demo family's shape.
import React from "react";
import { fireEvent, render, screen } from "@testing-library/react-native";

import { AGENT_COUNT, AgentsCard, AgentsSheet } from "../src/home/Agents";
import { Caught } from "../src/home/Caught";
import { I18nProvider, makeI18n } from "../src/i18n";
import type { MemberOverview, PlanStep } from "../src/lib";

const { t: tr } = makeI18n("en", () => {});

describe("SPIDY's agents", () => {
  it("lists the four core agents and ten specialists, each with what it may do", async () => {
    await render(<AgentsSheet wide today="2026-12-22" onTry={jest.fn()} onClose={jest.fn()} />);
    expect(AGENT_COUNT).toEqual({ core: 4, specialists: 10 });
    for (const key of ["listener", "guardian", "memory", "spidy", "planner", "doer", "email", "travel", "weather", "news",
      "notifier", "scout", "watcher", "reader"]) {
      expect(screen.getByTestId(`agent-${key}`)).toBeOnTheScreen();
    }
    expect(screen.getByText(tr("agents.list.guardian.what"))).toBeOnTheScreen();
  });

  it("asks the travel question with real trip dates when Try it is pressed", async () => {
    const onTry = jest.fn();
    await render(<AgentsSheet wide={false} today="2026-12-22" onTry={onTry} onClose={jest.fn()} />);
    const tries = screen.getAllByRole("button", { name: tr("agents.tryIt") });
    expect(tries).toHaveLength(6); // not news or scout: web search has no working key yet
    await fireEvent.press(tries[3]); // planner, doer, email, travel
    expect(onTry).toHaveBeenCalledWith(tr("ask.trip", { from: "11 Jan", to: "21 Jan" }));
  });

  it("closes", async () => {
    const onClose = jest.fn();
    await render(<AgentsSheet wide today="2026-12-22" onTry={jest.fn()} onClose={onClose} />);
    await fireEvent.press(screen.getByRole("button", { name: tr("agents.close") }));
    expect(onClose).toHaveBeenCalled();
  });

  it("opens from the card on More, and reads in Arabic too", async () => {
    const onOpen = jest.fn();
    await render(<I18nProvider initial="ar"><AgentsCard onOpen={onOpen} /></I18nProvider>);
    const ar = makeI18n("ar", () => {});
    await fireEvent.press(screen.getByRole("button", { name: ar.t("agents.open") }));
    expect(onOpen).toHaveBeenCalled();
    expect(screen.getByText(ar.t("agents.cardBody", { core: 4, specialists: 10 }))).toBeOnTheScreen();
  });
});

const step = (order: number, doc_type: string, after: string[] = []): PlanStep => ({
  order, doc_type, action: `Renew ${doc_type}`, start_by: "2027-01-01", reason: "", blocked_by: null, verify_at: [], after,
});
const doc = (doc_type: string, days_left: number, status: string) => ({ doc_type, label: doc_type, expiry_date: "2027-01-01", days_left, status });
const family: MemberOverview[] = [
  {
    id: "omar", name: "Omar Haddad", relationship: "self", severity: "due",
    documents: [doc("health_insurance", 12, "urgent"), doc("residence_visa", 26, "due")],
    steps: [step(1, "health_insurance"), step(2, "residence_visa", ["health_insurance"])],
  },
  {
    id: "adam", name: "Adam Haddad", relationship: "child", sponsor_id: "omar", severity: "expired",
    documents: [doc("passport", -3, "expired"), doc("residence_visa", 40, "due")],
    steps: [step(1, "passport"), step(2, "residence_visa", ["passport", "sponsor:Omar"])],
  },
];

describe("SPIDY caught this", () => {
  it("shows the renewals in order and offers to prepare the first person's", async () => {
    const onPrepare = jest.fn();
    const onWhy = jest.fn();
    await render(<Caught people={family} onPrepare={onPrepare} onWhy={onWhy} />);
    expect(screen.getByText(tr("caught.headline", { n: 4, people: 2 }))).toBeOnTheScreen();
    expect(screen.getByTestId("caught-step-omar-health_insurance")).toBeOnTheScreen();
    expect(screen.getByTestId("caught-step-adam-residence_visa")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: tr("caught.prepare", { name: "Omar" }) }));
    expect(onPrepare).toHaveBeenCalledWith("Omar Haddad");
    await fireEvent.press(screen.getByRole("button", { name: tr("caught.why") }));
    expect(onWhy).toHaveBeenCalledWith("Omar Haddad");
  });

  it("shows nothing when no renewal waits on another", async () => {
    await render(<Caught people={[{ ...family[0], steps: [step(1, "health_insurance")] }]} onPrepare={jest.fn()} onWhy={jest.fn()} />);
    expect(screen.queryByTestId("caught")).not.toBeOnTheScreen();
  });
});
