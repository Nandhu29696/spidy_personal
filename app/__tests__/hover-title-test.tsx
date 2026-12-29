// Hover messages on icon-only buttons (ui/hover.ts). react-native-web drops a `title`
// prop, so the label is set on the page element through a ref, on the web only.
import React from "react";
import { Platform } from "react-native";
import { render } from "@testing-library/react-native";

import { ReadAloudButton } from "../src/home/ReadAloud";
import { Tour } from "../src/home/Tour";
import { makeI18n } from "../src/i18n";
import { IconButton } from "../src/ui";
import { hoverTitle } from "../src/ui/hover";

jest.mock("../src/ui/hover", () => {
  const real = jest.requireActual("../src/ui/hover");
  return { hoverTitle: jest.fn(real.hoverTitle) };
});
jest.mock("../src/home/voice", () => ({ speak: jest.fn(), stopSpeaking: jest.fn() }));

const { t: tr } = makeI18n("en", () => {});
const labels = () => (hoverTitle as jest.Mock).mock.calls.map((c) => c[0]);

beforeEach(() => jest.clearAllMocks());
afterEach(() => jest.restoreAllMocks());

describe("hoverTitle", () => {
  const node = () => ({ setAttribute: jest.fn() });

  it("sets the label as the element's title on the web", () => {
    jest.replaceProperty(Platform, "OS", "web");
    const el = node();
    hoverTitle("Notifications")(el);
    expect(el.setAttribute).toHaveBeenCalledWith("title", "Notifications");
  });

  it("does nothing in the phone app, where there is no hover", () => {
    jest.replaceProperty(Platform, "OS", "android");
    const el = node();
    hoverTitle("Notifications")(el);
    expect(el.setAttribute).not.toHaveBeenCalled();
  });

  it("ignores an empty label and an unmounted element", () => {
    jest.replaceProperty(Platform, "OS", "web");
    const el = node();
    hoverTitle(undefined)(el);
    hoverTitle("")(el);
    expect(el.setAttribute).not.toHaveBeenCalled();
    expect(() => hoverTitle("Close")(null)).not.toThrow();
  });
});

describe("icon buttons show their name on hover", () => {
  it("every IconButton uses its label", async () => {
    await render(<IconButton icon="logout" label="Sign out" onPress={jest.fn()} />);
    expect(labels()).toContain("Sign out");
  });

  it("Read aloud shows its current state", async () => {
    const { rerender } = await render(<ReadAloudButton on onChange={jest.fn()} />);
    expect(labels()).toContain(tr("home.readAloudOn"));
    await rerender(<ReadAloudButton on={false} onChange={jest.fn()} />);
    expect(labels()).toContain(tr("home.readAloudOff"));
  });

  it("the tour's speaker and close buttons", async () => {
    await render(<Tour step={0} setStep={jest.fn()} close={jest.fn()} pending={0} made={0} onAsk={jest.fn()} onTab={jest.fn()} muted />);
    expect(labels()).toEqual(expect.arrayContaining([tr("tour.voiceOn"), tr("tour.skip")]));
  });
});
