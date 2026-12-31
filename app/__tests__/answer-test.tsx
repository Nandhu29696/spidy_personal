import { fireEvent, render, screen } from "@testing-library/react-native";
import React from "react";

import { Answer } from "../src/home/Answer";
import { I18nProvider, makeI18n } from "../src/i18n";
import { opening } from "../src/lib/reply";

const en = makeI18n("en", () => {});
const ar = makeI18n("ar", () => {});
const tr = en.t;

const pack = (over: object = {}) => ({
  id: "a1", tool_id: "prepare_renewal_pack", status: "pending", expires_at: new Date(Date.now() + 600_000).toISOString(),
  spoken_summary: "I've prepared a renewal pack for Omar Haddad: health insurance. Nothing is sent or paid. Approve it on this device?",
  args: { member: "Omar Haddad" }, ...over,
}) as any;
const show = (text: string, action = pack()) => {
  const onSee = jest.fn();
  return render(<Answer text={text} approvals={[pack()]} actions={[action]} onSee={onSee} />).then(() => onSee);
};

describe("The answer on Home when an approval is waiting", () => {
  it("keeps the first paragraph, says nothing has been done yet, and leads to the approval", async () => {
    const onSee = await show("I've prepared Omar's renewals. You can approve them here.\n\nThe visa comes after the insurance.");
    expect(screen.getByText("I've prepared Omar's renewals. You can approve them here.")).toBeOnTheScreen();
    expect(screen.queryByText(/after the insurance/)).toBeNull();
    expect(screen.queryByText(/a renewal pack for Omar Haddad/)).toBeNull();
    expect(screen.getByText("Nothing has been done yet.")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: tr("caught.review") }));
    expect(onSee).toHaveBeenCalledTimes(1);
  });

  it("opens with a sentence of its own when the model wrote only a list", async () => {
    await show("1. Health insurance: expires 12 January 2027\n2. Residence visa: expires 26 January 2027");
    expect(screen.getByText(tr("caught.ready", { name: "Omar" }))).toBeOnTheScreen();
    expect(screen.queryByText(/12 January/)).toBeNull();
  });

  it.each([["executed", "approved"], ["cancelled", "declined"]])("no longer says so once it is %s", async (status, state) => {
    await show("I've prepared Omar's renewals.", pack({ status }));
    expect(screen.queryByText(tr("caught.notYet"))).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(tr(`chat.approvalState.${state}`))).toBeOnTheScreen();
  });

  it("says it in Arabic on an Arabic screen, though Home asks in English", async () => {
    await render(<I18nProvider initial="ar"><Answer text="I've prepared Omar's renewals." approvals={[pack()]} actions={[pack()]} onSee={jest.fn()} /></I18nProvider>);
    expect(screen.getByText(ar.t("caught.ready", { name: "Omar" }))).toBeOnTheScreen();
    expect(screen.getByText(ar.t("caught.notYet"))).toBeOnTheScreen();
    expect(screen.queryByText(/prepared/)).toBeNull();
  });

  it("keeps the whole text of any other answer", async () => {
    const draft = { tool_id: "draft_message" };
    await render(<Answer text={"Here is the draft.\n\nIt goes to the school."} approvals={[pack(draft)]} actions={[pack(draft)]} onSee={jest.fn()} />);
    expect(screen.getByText("It goes to the school.")).toBeOnTheScreen();
  });

  it("finds the opening paragraph in Arabic, and none before a list", () => {
    expect(opening("جهّزتُ تجديدات Omar.\n\n1. التأمين الصحي")).toBe("جهّزتُ تجديدات Omar.");
    expect(opening("Here they are:\n1. Health insurance")).toBeNull();
    expect(opening("• Passport")).toBeNull();
  });
});

describe("Counts", () => {
  it("say 1 event and 3 events, never event(s)", () => {
    expect([1, 3].map((n) => en.tn("approval.calendar", n))).toEqual(["Calendar file with 1 event", "Calendar file with 3 events"]);
    expect([1, 3].map((n) => en.tn("result.reminders", n))).toEqual(["1 reminder created", "3 reminders created"]);
    expect(ar.tn("approval.calendar", 1)).toContain("حدث واحد");
    const texts = JSON.stringify([require("../src/i18n/en.json"), require("../src/i18n/ar.json")]);
    expect(texts).not.toMatch(/\((s|es|ies)\)/);
  });
});
