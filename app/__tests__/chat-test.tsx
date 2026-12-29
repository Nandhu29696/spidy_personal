// The Chat screen's layout: the steps panel, the message box and the always-visible AI note.
import React from "react";
import { Dimensions } from "react-native";
import { act, fireEvent, render, screen } from "@testing-library/react-native";

import { makeI18n } from "../src/i18n";
import { ChatScreen } from "../src/screens/Chat";
import { CommandBar } from "../src/ui";

jest.mock("../src/home/voice", () => ({ canListen: () => false, listenOnce: jest.fn(), speak: jest.fn(), speakReply: jest.fn(), stopSpeaking: jest.fn() }));
jest.mock("../src/lib", () => ({
  ...jest.requireActual("../src/lib"),
  useOnline: () => true,
  useSession: () => ({ client: {}, signOut: jest.fn() }),
}));

const { t: tr, list } = makeI18n("en", () => {});

const desk = (over: object = {}): any => ({
  overview: null, briefing: null, pending: [], steps: [], runState: "idle", meta: null, transport: null, messages: [], thread: null,
  conversations: [{ id: "c1", title: "Trip to London", messages: 2, last_message_at: "2026-12-28T08:00:00Z", channel: "text" }],
  chatsFailed: false, threadLoading: false, startChat: jest.fn(async () => {}), openThread: jest.fn(async () => {}), newThread: jest.fn(),
  removeThread: jest.fn(), editAndRun: jest.fn(), stopRun: jest.fn(), run: jest.fn(), decide: jest.fn(), errorFor: () => undefined, ...over,
});
const size = (width: number) => act(() => Dimensions.set({ window: { width, height: 900, scale: 1, fontScale: 1 } }));
const button = (key: string) => screen.queryByRole("button", { name: tr(key) });

describe("Chat", () => {
  it("keeps the steps closed until asked for, and always shows the AI note", async () => {
    await size(1440);
    await render(<ChatScreen desk={desk()} />);
    expect(screen.queryByTestId("chat-steps")).toBeNull();
    expect(screen.getByText(tr("chat.note"))).toBeOnTheScreen();
    await fireEvent.press(button("chat.showSteps")!);
    expect(screen.getByTestId("chat-steps")).toBeOnTheScreen();
    await fireEvent.press(button("chat.hideSteps")!);
    expect(screen.queryByTestId("chat-steps")).toBeNull();
  });

  it("opens the steps by itself while SPIDY works, and keeps them beside the answer on a wide screen", async () => {
    await size(1440);
    const view = await render(<ChatScreen desk={desk()} />);
    await view.rerender(<ChatScreen desk={desk({ runState: "running" })} />);
    expect(screen.getByTestId("chat-steps")).toBeOnTheScreen();
    await view.rerender(<ChatScreen desk={desk({ runState: "done" })} />);
    expect(screen.getByTestId("chat-steps")).toBeOnTheScreen();
  });

  it("closes the steps again on a phone, so the answer is what shows", async () => {
    await size(390);
    const view = await render(<ChatScreen desk={desk({ runState: "running" })} />);
    expect(screen.getByTestId("chat-steps")).toBeOnTheScreen();
    await view.rerender(<ChatScreen desk={desk({ runState: "done" })} />);
    expect(screen.queryByTestId("chat-steps")).toBeNull();
  });

  it("holds the chats, the language and signing out in the phone's menu", async () => {
    await size(390);
    await render(<ChatScreen desk={desk()} />);
    expect(button("home.signOut")).toBeNull();
    await fireEvent.press(button("chat.menu")!);
    expect(button("home.signOut")).toBeOnTheScreen();
    expect(button("lang.other")).toBeOnTheScreen();
    expect(screen.getByText("Trip to London")).toBeOnTheScreen();
  });

  it("asks a ready question when it is pressed", async () => {
    await size(1440);
    const d = desk();
    await render(<ChatScreen desk={d} />);
    const idea = list("chat.suggestions")[0];
    await fireEvent.press(screen.getByText(idea));
    expect(d.run).toHaveBeenCalledWith(idea);
  });
});

describe("The message box", () => {
  it("shows Run on Home, and Talk live with Send in Chat", async () => {
    const onPress = jest.fn();
    const view = await render(<CommandBar onSubmit={jest.fn()} />);
    expect(button("ask.run")).toBeOnTheScreen();
    await view.rerender(<CommandBar onSubmit={jest.fn()} talk={{ label: tr("live.talk"), onPress }} send={{ label: tr("chat.send") }} />);
    expect(button("ask.run")).toBeNull();
    expect(button("chat.send")).toBeOnTheScreen();
    await fireEvent.press(button("live.talk")!);
    expect(onPress).toHaveBeenCalled();
  });
});
