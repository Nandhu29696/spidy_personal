// Add a document: the form shows the name printed on the document, not a list of family names.
import { fireEvent, render, screen, waitFor } from "@testing-library/react-native";
import * as ImagePicker from "expo-image-picker";
import React from "react";

import { I18nProvider } from "../src/i18n";
import { personalTheme, ScanPanel, ThemeProvider } from "../src/ui";
import { ownerOf } from "../src/ui/scan";

jest.mock("expo-image-picker", () => ({ launchImageLibraryAsync: jest.fn(), requestCameraPermissionsAsync: jest.fn() }));

const members = ["Omar Haddad", "Lina Haddad", "Adam Haddad"].map((name, k) => ({ id: `m${k}`, name })) as any[];

async function read(full_name: string) {
  (ImagePicker.launchImageLibraryAsync as jest.Mock).mockResolvedValue({ canceled: false, assets: [{ uri: "x.png", base64: "AA", mimeType: "image/png" }] });
  const client = {
    extractDocument: jest.fn().mockResolvedValue({ status: "ok", run_id: "r", full_name, doc_type: "passport", document_number: "P1", issue_date: "2022-01-01", expiry_date: "2032-01-01", confidence: 0.95, issues: [] }),
    saveDocument: jest.fn().mockResolvedValue({ member: full_name }),
  };
  await render(<I18nProvider><ThemeProvider theme={personalTheme}><ScanPanel client={client as any} members={members} onRun={jest.fn()} onSaved={jest.fn()} /></ThemeProvider></I18nProvider>);
  await fireEvent.press(screen.getByLabelText(/^(Choose photo|Upload a document photo)$/));
  await waitFor(() => expect(screen.getByLabelText("Name on document").props.value).toBe(full_name));
  return client;
}

test("a new name: only that name is shown, and it is saved as a new person", async () => {
  const client = await read("Adam Ahmed");
  for (const m of members) expect(screen.queryByText(m.name)).toBeNull();
  expect(screen.getByText("Adam Ahmed will be added to your family.")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Confirm and save"));
  await waitFor(() => expect(client.saveDocument).toHaveBeenCalledWith(expect.objectContaining({ member_name: "Adam Ahmed", doc_type: "passport" })));
});

test("a family member's own name goes to their records", async () => {
  const client = await read("ADAM HADDAD");
  expect(screen.getByText("Will be saved with Adam Haddad's documents.")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Confirm and save"));
  await waitFor(() => expect(client.saveDocument).toHaveBeenCalledWith(expect.objectContaining({ member_id: "m2" })));
});

test("a shared surname never picks someone", () => {
  expect(ownerOf("Adam Ahmed", members)).toBeNull();
  expect(ownerOf("Haddad", members)).toBeNull();
  expect(ownerOf("", members)).toBeNull();
  expect(ownerOf("HADDAD, Adam", members)?.name).toBe("Adam Haddad");
});
