// The forms on Plan and Money open in a pop-up; it closes with the X.
import { fireEvent, render, screen } from "@testing-library/react-native";
import React from "react";

import { I18nProvider } from "../src/i18n";
import { Popup } from "../src/screens/kit";
import { T, personalTheme, ThemeProvider } from "../src/ui";

test("the pop-up shows its title and form, and the X closes it", async () => {
  const close = jest.fn();
  await render(<I18nProvider><ThemeProvider theme={personalTheme}><Popup title="Add something" onClose={close}><T>What?</T></Popup></ThemeProvider></I18nProvider>);
  expect(screen.getByText("Add something")).toBeTruthy();
  expect(screen.getByText("What?")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Close"));
  expect(close).toHaveBeenCalledTimes(1);
});
