// The questions under the Ask box: arrows show only when they don't all fit.
import { fireEvent, render, screen } from "@testing-library/react-native";
import React from "react";

import { I18nProvider } from "../src/i18n";
import { CommandBar } from "../src/ui";

test("arrows appear when the questions are wider than the row, and a question can still be tapped", async () => {
  const onSubmit = jest.fn();
  await render(<I18nProvider><CommandBar onSubmit={onSubmit} suggestions={["First question?", "Second, longer question?"]} /></I18nProvider>);
  expect(screen.queryByLabelText("Next question")).toBeNull();
  const row = screen.getByTestId("ideas");
  await fireEvent(row, "layout", { nativeEvent: { layout: { x: 0, y: 0, width: 200, height: 40 } } });
  await fireEvent(row, "contentSizeChange", 500, 40);
  expect(screen.getByLabelText("Next question")).toBeEnabled();
  expect(screen.getByLabelText("Previous question")).toBeDisabled();
  await fireEvent.scroll(row, { nativeEvent: { contentOffset: { x: 300, y: 0 }, contentSize: { width: 500, height: 40 }, layoutMeasurement: { width: 200, height: 40 } } });
  expect(screen.getByLabelText("Next question")).toBeDisabled();
  expect(screen.getByLabelText("Previous question")).toBeEnabled();
  await fireEvent.press(screen.getByText("Second, longer question?"));
  expect(onSubmit).toHaveBeenCalledWith("Second, longer question?");
});
