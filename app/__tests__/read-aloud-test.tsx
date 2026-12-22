// Home's Read aloud switch (home/ReadAloud.tsx) and the tour that follows it (home/Tour.tsx):
// turning it off stops what is being read at once, and keeps the tour silent.
import React from "react";
import { fireEvent, render, screen } from "@testing-library/react-native";

import { ReadAloudButton } from "../src/home/ReadAloud";
import { Tour } from "../src/home/Tour";
import { speak, stopSpeaking } from "../src/home/voice";
import { makeI18n } from "../src/i18n";

jest.mock("../src/home/voice", () => ({ speak: jest.fn(), stopSpeaking: jest.fn() }));

const { t: tr } = makeI18n("en", () => {});

beforeEach(() => jest.clearAllMocks());

describe("Read aloud on Home", () => {
  it("stops whatever is being read when it is turned off", async () => {
    const onChange = jest.fn();
    await render(<ReadAloudButton on onChange={onChange} />);
    await fireEvent.press(screen.getByRole("button", { name: tr("home.readAloudOn") }));
    expect(stopSpeaking).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith(false);
  });

  it("turns back on without cutting anything off", async () => {
    const onChange = jest.fn();
    await render(<ReadAloudButton on={false} onChange={onChange} />);
    await fireEvent.press(screen.getByRole("button", { name: tr("home.readAloudOff") }));
    expect(stopSpeaking).not.toHaveBeenCalled();
    expect(onChange).toHaveBeenCalledWith(true);
  });
});

describe("The tour follows Read aloud", () => {
  const tour = (muted: boolean) => (
    <Tour step={0} setStep={jest.fn()} close={jest.fn()} pending={0} made={0} onAsk={jest.fn()} muted={muted} />
  );

  it("reads its first stop aloud while Read aloud is on", async () => {
    await render(tour(false));
    expect(speak).toHaveBeenCalled();
    expect(screen.getByRole("switch", { name: tr("tour.voiceOff") })).toBeOnTheScreen();
  });

  it("starts silent when Read aloud is off", async () => {
    await render(tour(true));
    expect(speak).not.toHaveBeenCalled();
    expect(screen.getByRole("switch", { name: tr("tour.voiceOn") })).toBeOnTheScreen();
  });

  it("stops talking at once when Read aloud is turned off mid-tour", async () => {
    const view = await render(tour(false));
    expect(speak).toHaveBeenCalled();
    await view.rerender(tour(true));
    expect(stopSpeaking).toHaveBeenCalled();
    expect(screen.getByRole("switch", { name: tr("tour.voiceOn") })).toBeOnTheScreen();
  });

  it("can still be turned on with its own speaker", async () => {
    await render(tour(true));
    await fireEvent.press(screen.getByRole("switch", { name: tr("tour.voiceOn") }));
    expect(speak).toHaveBeenCalled();
  });
});
