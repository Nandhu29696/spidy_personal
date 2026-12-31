// The forms on Plan and Money open in a pop-up; it closes with the X.
import { fireEvent, render, screen } from "@testing-library/react-native";
import React from "react";

import { I18nProvider } from "../src/i18n";
import { plainError, Popup } from "../src/screens/kit";
import { T, personalTheme, ThemeProvider } from "../src/ui";

test("the pop-up shows its title and form, and the X closes it", async () => {
  const close = jest.fn();
  await render(<I18nProvider><ThemeProvider theme={personalTheme}><Popup title="Add something" onClose={close}><T>What?</T></Popup></ThemeProvider></I18nProvider>);
  expect(screen.getByText("Add something")).toBeTruthy();
  expect(screen.getByText("What?")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Close"));
  expect(close).toHaveBeenCalledTimes(1);
});

test("technical errors are turned into plain words, others stay as they are", () => {
  expect(plainError("Failed to fetch")).toBe("state.noConnection");
  expect(plainError("due_at: Input should be a valid datetime or date, invalid character in year")).toBe("state.checkDate");
  expect(plainError("title: String should have at least 1 character")).toBe("state.checkFields");
  expect(plainError("Only the household owner can do this.")).toBeNull();
});
