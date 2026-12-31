// One person's pop-up shows that person's documents and dates, and nobody else's.
import { render, screen, waitFor } from "@testing-library/react-native";
import React from "react";

import { I18nProvider } from "../src/i18n";
import { PersonPopup } from "../src/screens/Person";
import { personalTheme, ThemeProvider } from "../src/ui";

const doc = (id: string, member_id: string, member: string, doc_type: string, label: string) => ({
  id, member_id, member, doc_type, label, number_last4: "1234", issue_date: null, expiry_date: "2027-03-01", days_left: 60, status: "due", source: "synthetic" });
const replies: Record<string, unknown> = {
  members: [{ id: "a", full_name: "Adam Haddad", relationship: "child", sponsor_id: "o", birth_date: "2015-04-02", phone: null, is_emergency_contact: false }],
  documents: [doc("1", "a", "Adam Haddad", "passport", "Passport"), doc("2", "o", "Omar Haddad", "driving_licence", "Driving licence")],
  calendar: { items: [
    { type: "event", id: "e1", title: "Football practice", at: "2027-01-05T17:00", members: ["Adam Haddad"] },
    { type: "event", id: "e2", title: "Board meeting", at: "2027-01-06T09:00", members: ["Omar Haddad"] }] },
};

test("shows only the chosen person's records", async () => {
  const client = { get: (path: string) => Promise.resolve(replies[path.split("/").pop()!]) } as any;
  const desk = { can: () => true, changes: 0, overview: { members: [
    { id: "a", name: "Adam Haddad", relationship: "child", sponsor_id: "o", documents: [], steps: [] },
    { id: "o", name: "Omar Haddad", relationship: "self", documents: [], steps: [] }] } } as any;
  await render(<I18nProvider><ThemeProvider theme={personalTheme}><PersonPopup client={client} hid="h" desk={desk} id="a" onClose={() => {}} /></ThemeProvider></I18nProvider>);
  await waitFor(() => expect(screen.getByText("Football practice")).toBeTruthy());
  expect(screen.getByText("Passport")).toBeTruthy();
  expect(screen.getByText(/visa sponsored by Omar/)).toBeTruthy();
  expect(screen.getByText(/2 Apr 2015/)).toBeTruthy();
  expect(screen.queryByText("Driving licence")).toBeNull();
  expect(screen.queryByText("Board meeting")).toBeNull();
});
