// Documents, Plan, Money and More show a waiting approval as one line; the line opens the full approval.
import { fireEvent, render, screen } from "@testing-library/react-native";
import React from "react";

import { I18nProvider } from "../src/i18n";
import { Approvals } from "../src/screens/Shell";
import { dayTheme, ThemeProvider } from "../src/ui";

const pack = (id: string) => ({
  id, tool_id: "prepare_renewal_pack", level: 3, status: "pending", spoken_summary: "I've prepared a renewal pack.",
  payload_hash: "a".repeat(64), nonce: "n", expires_at: new Date(Date.now() + 600000).toISOString(),
  args: { member: "Omar Haddad" }, preview: { member: "Omar Haddad" },
}) as any;
const desk = (pending: any[]) => ({ pending, busyAction: null, errorFor: () => undefined, decide: jest.fn(async () => "approved") }) as any;
const view = (d: any) => <I18nProvider><ThemeProvider theme={dayTheme}><Approvals desk={d} /></ThemeProvider></I18nProvider>;

test("nothing waiting: nothing is shown", async () => {
  await render(view(desk([])));
  expect(screen.queryByTestId("approval-line")).toBeNull();
});

test("one that was already waiting is a line, and nothing can be approved without opening it", async () => {
  const d = desk([pack("1")]);
  await render(view(d));
  expect(screen.getAllByTestId("approval-line")).toHaveLength(1);
  expect(screen.queryByText("Approve with this device")).toBeNull();
  await fireEvent.press(screen.getByText("See the approval"));
  await fireEvent.press(screen.getByText("Approve with this device"));
  expect(d.decide).toHaveBeenCalledTimes(1);
  expect(d.decide.mock.calls[0].slice(0, 2)).toEqual([expect.objectContaining({ id: "1" }), true]);
});

test("one asked for on this screen opens by itself, and closing it leaves the line", async () => {
  const { rerender } = await render(view(desk([])));
  await rerender(view(desk([pack("2")])));
  expect(screen.getByText("Approve with this device")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Close"));
  expect(screen.queryByText("Approve with this device")).toBeNull();
  expect(screen.getAllByTestId("approval-line")).toHaveLength(1);
});
