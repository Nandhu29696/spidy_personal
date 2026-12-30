// The approval card and sheet (ui/actions.tsx, ui/sheet.tsx): what a person sees
// before SPIDY acts, and that one tap can only ever send one decision.
import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react-native";

import { makeI18n } from "../src/i18n";
import { setOnline, type PendingAction } from "../src/lib";
import { ApprovalCard, mailtoOf, whoOf } from "../src/ui/actions";
import { ApprovalSheet } from "../src/ui/sheet";

const { t: tr } = makeI18n("en", () => {});
const inAnHour = () => new Date(Date.now() + 3600_000).toISOString();

const pack = (over: Partial<PendingAction> = {}): PendingAction => ({
  id: "act1", tool_id: "prepare_renewal_pack", level: 3, status: "pending", expires_at: inAnHour(),
  spoken_summary: "Prepare Omar's renewal pack.", payload_hash: "ab12cd34ef56ab12cd34ef56ab12cd34ef56ab12cd34ef56ab12cd34ef56ab12",
  args: { member: "Omar Haddad", reminders: [{ title: "Renew health insurance", due_at: "2027-01-03" }] },
  ...over,
});
const draft = (): PendingAction => ({
  id: "act2", tool_id: "email_draft", level: 2, status: "pending", expires_at: inAnHour(),
  spoken_summary: "A draft to Adam's school.", args: { to_name: "School office", subject: "Absence", body: "Hello" },
});

afterEach(() => setOnline(true));

describe("ApprovalCard", () => {
  it("shows who it is for, what approving does and how it is approved, with the fingerprint folded away", async () => {
    await render(<ApprovalCard action={pack()} onApprove={jest.fn()} onDecline={jest.fn()} />);
    expect(screen.getByText(tr("approval.packFor", { name: "Omar Haddad" }))).toBeOnTheScreen();
    expect(screen.getByText(tr("approval.after.prepare_renewal_pack"))).toBeOnTheScreen();
    expect(screen.getByText(tr("approval.level.3"))).toBeOnTheScreen();
    expect(screen.queryByText(pack().payload_hash!)).toBeNull();
    await fireEvent.press(screen.getByRole("button", { name: tr("approval.technical") }));
    expect(screen.getByText(pack().payload_hash!)).toBeOnTheScreen();
    expect(screen.getByRole("button", { name: tr("approval.approve") })).toBeEnabled();
  });

  it("mentions a draft message only when the pack has one", async () => {
    const view = await render(<ApprovalCard action={pack()} onApprove={jest.fn()} onDecline={jest.fn()} />);
    expect(screen.queryByText(/draft message/)).toBeNull();
    const args = { ...pack().args, draft_message: { to: "Lina Haddad", text: "Hi Lina" } };
    await view.rerender(<ApprovalCard action={pack({ args })} onApprove={jest.fn()} onDecline={jest.fn()} />);
    expect(screen.getByText(/the draft message is not sent/)).toBeOnTheScreen();
  });

  it("sends one approval however often it is tapped while the first is running", async () => {
    let finish!: () => void;
    const onApprove = jest.fn(() => new Promise<void>((done) => { finish = done; }));
    await render(<ApprovalCard action={pack()} onApprove={onApprove} onDecline={jest.fn()} />);
    const approve = screen.getByRole("button", { name: tr("approval.approve") });
    await fireEvent.press(approve);
    await fireEvent.press(approve);
    await fireEvent.press(screen.getByRole("button", { name: tr("approval.decline") }));
    await waitFor(() => expect(onApprove).toHaveBeenCalledTimes(1));
    await act(async () => finish());
    await fireEvent.press(approve);
    await waitFor(() => expect(onApprove).toHaveBeenCalledTimes(2));
  });

  it("asks for a passkey at level 4", async () => {
    await render(<ApprovalCard action={pack({ level: 4, tool_id: "account_delete", args: {} })} onApprove={jest.fn()} onDecline={jest.fn()} />);
    expect(screen.getByRole("button", { name: tr("approval.approvePasskey") })).toBeOnTheScreen();
    expect(screen.getByText(tr("approval.passkeyCheck"))).toBeOnTheScreen();
    expect(screen.getByText(tr("approval.level.4"))).toBeOnTheScreen();
  });

  it("shows an email draft as one tap that SPIDY never sends", async () => {
    const onApprove = jest.fn();
    await render(<ApprovalCard action={draft()} onApprove={onApprove} onDecline={jest.fn()} />);
    expect(screen.getByText(tr("approval.oneTapWhyDraft"))).toBeOnTheScreen();
    expect(screen.getByText(tr("approval.level.draft"))).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: tr("approval.confirm") }));
    await waitFor(() => expect(onApprove).toHaveBeenCalledTimes(1));
  });

  it("cannot approve while offline, and says why", async () => {
    setOnline(false);
    await render(<ApprovalCard action={pack()} onApprove={jest.fn()} onDecline={jest.fn()} />);
    expect(screen.getByRole("button", { name: tr("approval.approve") })).toBeDisabled();
    expect(screen.getByRole("button", { name: tr("approval.decline") })).toBeDisabled();
    expect(screen.getByText(tr("approval.needsConnection"))).toBeOnTheScreen();
  });
});

describe("ApprovalSheet", () => {
  const open = (action: PendingAction, decide: jest.Mock, error?: string) =>
    render(<ApprovalSheet action={action} wide decide={decide} error={error} onClose={jest.fn()} />);

  it("says the pack is ready once approved", async () => {
    const decide = jest.fn(async () => "approved" as const);
    await open(pack(), decide);
    await fireEvent.press(screen.getByRole("button", { name: tr("approval.approve") }));
    expect(await screen.findByText(tr("sheet.donePack"))).toBeOnTheScreen();
    expect(screen.getByText(tr("sheet.titleDone"))).toBeOnTheScreen();
    expect(screen.queryByText(tr("sheet.title"))).toBeNull();
    expect(decide).toHaveBeenCalledWith(true, expect.any(Function));
    expect(screen.queryByRole("button", { name: tr("approval.approve") })).not.toBeOnTheScreen();
  });

  it("says so when declined", async () => {
    await open(pack(), jest.fn(async () => "declined" as const));
    await fireEvent.press(screen.getByRole("button", { name: tr("approval.decline") }));
    expect(await screen.findByText(tr("sheet.declined"))).toBeOnTheScreen();
  });

  it("shows the failure and lets the person try again", async () => {
    await open(pack(), jest.fn(async () => "failed" as const), "The signature was refused");
    await fireEvent.press(screen.getByRole("button", { name: tr("approval.approve") }));
    expect(await screen.findByText(tr("sheet.failed"))).toBeOnTheScreen();
    expect(screen.getByText("The signature was refused")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: tr("sheet.tryAgain") }));
    expect(await screen.findByRole("button", { name: tr("approval.approve") })).toBeOnTheScreen();
  });

  it("offers no approval once it has expired", async () => {
    await open(pack({ expires_at: new Date(Date.now() - 1000).toISOString() }), jest.fn());
    expect(screen.getByText(tr("sheet.expired"))).toBeOnTheScreen();
    expect(screen.queryByRole("button", { name: tr("approval.approve") })).not.toBeOnTheScreen();
  });
});

describe("approval helpers", () => {
  it("names who an action affects", () => {
    expect(whoOf(pack(), tr)).toBe("Omar Haddad");
    expect(whoOf(pack({ tool_id: "account_delete", args: {} }), tr)).toBe(tr("sheet.whoYou"));
    expect(whoOf(pack({ tool_id: "household_invite", args: {} }), tr)).toBe(tr("sheet.whoInvited"));
    expect(whoOf(draft(), tr)).toBeNull();
    expect(whoOf(pack({ tool_id: "task_create", args: { members: ["Omar", "Lina"] } }), tr)).toBe("Omar, Lina");
  });

  it("builds a mail-app link the person sends themselves", () => {
    expect(mailtoOf({ to_address: "office@school.test", subject: "Absence & leave", body: "Hello there" }))
      .toBe("mailto:office%40school.test?subject=Absence%20%26%20leave&body=Hello%20there");
    expect(mailtoOf({})).toBe("mailto:?subject=&body=");
  });
});
