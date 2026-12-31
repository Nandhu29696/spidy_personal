// "Test it yourself": a judge's own made-up person and document, saved the way the rest of the app saves them.
import { fireEvent, render, screen, waitFor } from "@testing-library/react-native";
import React from "react";

import { I18nProvider } from "../src/i18n";
import { dayAfter, TryOwn } from "../src/screens/TryOwn";
import { dayTheme, ThemeProvider } from "../src/ui";

const TYPES = ["passport", "residence_visa"];

async function open() {
  const client = {
    send: jest.fn().mockResolvedValue({ id: "new", full_name: "Sara Test" }),
    saveDocument: jest.fn().mockResolvedValue({}),
  };
  const desk = {
    overview: { today: "2026-12-31", members: [
      { id: "omar", name: "Omar Haddad", documents: [{ doc_type: "passport" }] },
      { id: "new", name: "Sara Test", documents: [] },
    ] },
    refreshAll: jest.fn(),
  };
  await render(<I18nProvider><ThemeProvider theme={dayTheme}><TryOwn client={client as any} hid="h" desk={desk as any} docTypes={TYPES} onClose={jest.fn()} onAsk={jest.fn()} /></ThemeProvider></I18nProvider>);
  return { client, desk };
}

test("counts days on the calendar, over a year's end too", () => {
  expect(dayAfter("2026-12-31", 10)).toBe("2027-01-10");
  expect(dayAfter("2028-02-28", 1)).toBe("2028-02-29");
});

test("a person is confirmed before saving, with the sponsor", async () => {
  const { client, desk } = await open();
  await fireEvent.changeText(screen.getByLabelText("Full name"), "Sara Test");
  await fireEvent.press(screen.getByText("Omar"));
  await fireEvent.press(screen.getByText("Add person"));
  expect(client.send).not.toHaveBeenCalled();
  await fireEvent.press(screen.getByText("Confirm"));
  await waitFor(() => expect(client.send).toHaveBeenCalledWith("POST", "/households/h/members", expect.objectContaining({ full_name: "Sara Test", relationship: "child", sponsor_id: "omar" })));
  await waitFor(() => expect(screen.getByText("Whose document?")).toBeTruthy());
  expect(desk.refreshAll).toHaveBeenCalled();
});

test("a document is saved with the chosen date, and one already on record is not offered again", async () => {
  const { client, desk } = await open();
  await fireEvent.press(screen.getByText("2. A document"));
  await fireEvent.press(screen.getByText("Omar"));
  expect(screen.queryByText("Passport")).toBeNull();
  await fireEvent.press(screen.getByText("Residence visa"));
  await fireEvent.press(screen.getByText("Save document"));
  expect(client.saveDocument).not.toHaveBeenCalled(); // no date yet
  await fireEvent.press(screen.getByText("In 10 days"));
  await fireEvent.press(screen.getByText("Save document"));
  await waitFor(() => expect(client.saveDocument).toHaveBeenCalledWith({ member_id: "omar", doc_type: "residence_visa", expiry_date: "2027-01-10", source: "manual" }));
  await waitFor(() => expect(screen.getByText("See the new order")).toBeTruthy());
  expect(desk.refreshAll).toHaveBeenCalled();
});
