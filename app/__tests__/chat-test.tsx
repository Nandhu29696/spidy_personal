// The Chat screen's layout: the steps panel, the message box and the always-visible AI note.
import React from "react";
import { Dimensions } from "react-native";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react-native";

import { makeI18n } from "../src/i18n";
import { AttachError, splitFiles, withFiles } from "../src/lib/attach";
import { ChatScreen } from "../src/screens/Chat";
import { ToastHost } from "../src/screens/kit";
import { CommandBar } from "../src/ui";

const mockClient = { chatOptions: jest.fn(async () => ({ pictures: false })) };
const mockPick = jest.fn();
jest.mock("../src/lib/attach", () => ({ ...jest.requireActual("../src/lib/attach"), canAttachDocuments: true, pick: (...a: unknown[]) => mockPick(...a) }));
jest.mock("../src/home/voice", () => ({ canListen: () => false, listenOnce: jest.fn(), speak: jest.fn(), speakReply: jest.fn(), stopSpeaking: jest.fn() }));
jest.mock("../src/lib", () => ({
  ...jest.requireActual("../src/lib"),
  useOnline: () => true,
  useSession: () => ({ client: mockClient, signOut: jest.fn() }),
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

  it("keeps the steps on a phone too, after the answer has come", async () => {
    await size(390);
    const view = await render(<ChatScreen desk={desk({ runState: "running" })} />);
    expect(screen.getByTestId("chat-steps")).toBeOnTheScreen();
    await view.rerender(<ChatScreen desk={desk({ runState: "done" })} />);
    expect(screen.getByTestId("chat-steps")).toBeOnTheScreen();
  });

  it("holds the chats in the phone's menu, and the theme, language and signing out at the top like every page", async () => {
    await size(390);
    await render(<ChatScreen desk={desk()} />);
    expect(screen.queryByText("Trip to London")).toBeNull();
    expect(button("theme.to.night")).toBeOnTheScreen();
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
    expect(d.run).toHaveBeenCalledWith(idea, []);
  });
});

describe("Files and pictures in Chat", () => {
  const letter = { name: "letter.pdf", base64: "JVBERi0=", bytes: 6, image: false };
  const removeLetter = () => screen.queryByRole("button", { name: tr("chat.attach.remove", { name: "letter.pdf" }) });

  it("sends an attached file with one question, and empties the box", async () => {
    await size(1440);
    mockPick.mockResolvedValueOnce([letter]);
    const d = desk({ run: jest.fn(async () => true) });
    await render(<ChatScreen desk={d} />);
    await fireEvent.press(button("chat.attach.open")!);
    expect(screen.getByText(tr("chat.attach.note"))).toBeOnTheScreen();
    await fireEvent.press(button("chat.attach.document")!);
    await fireEvent.press(button("chat.send")!); // an empty box asks what the file says
    expect(d.run).toHaveBeenCalledWith(tr("chat.attach.ask"), [letter]);
    expect(removeLetter()).toBeNull();
    await fireEvent.press(button("chat.send")!); // nothing left to send
    expect(d.run).toHaveBeenCalledTimes(1);
  });

  it("gives the file back when no answer came, and lets it be removed", async () => {
    mockPick.mockResolvedValueOnce([letter]);
    await render(<ChatScreen desk={desk({ run: jest.fn(async () => false) })} />);
    await fireEvent.press(button("chat.attach.open")!);
    await fireEvent.press(button("chat.attach.document")!);
    await fireEvent.press(button("chat.send")!);
    await waitFor(() => expect(removeLetter()).toBeOnTheScreen());
    await fireEvent.press(removeLetter()!);
    expect(removeLetter()).toBeNull();
  });

  it("says why a file can't be used", async () => {
    mockPick.mockRejectedValueOnce(new AttachError("tooLarge", "big.pdf"));
    await render(<ToastHost><ChatScreen desk={desk()} /></ToastHost>);
    await fireEvent.press(button("chat.attach.open")!);
    await fireEvent.press(button("chat.attach.document")!);
    expect(await screen.findByText(tr("chat.attach.tooLarge", { name: "big.pdf" }))).toBeOnTheScreen();
  });

  it("offers a picture only when the server can draw one", async () => {
    const view = await render(<ChatScreen desk={desk()} />);
    await fireEvent.press(button("chat.attach.open")!);
    expect(button("chat.picture.create")).toBeNull();
    await view.unmount();
    mockClient.chatOptions.mockResolvedValueOnce({ pictures: true });
    await render(<ChatScreen desk={desk({ messages: [{ role: "spidy", text: "Here it is.", pictures: [{ mime_type: "image/png", base64: "aGk=" }] }] })} />);
    expect(screen.getByLabelText(tr("chat.picture.alt"))).toBeOnTheScreen();
    await fireEvent.press(button("chat.attach.open")!);
    await fireEvent.press(button("chat.picture.create")!);
    expect(screen.getByDisplayValue(tr("chat.picture.draft"))).toBeOnTheScreen();
  });

  it("keeps file names apart from the question", () => {
    expect(splitFiles(withFiles("What is due?", [letter]))).toEqual({ text: "What is due?", files: ["letter.pdf"] });
    expect(splitFiles("Line one\nLine two")).toEqual({ text: "Line one\nLine two", files: [] });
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

describe("An approval in the chat", () => {
  const soon = () => new Date(Date.now() + 600_000).toISOString();
  const asked = (over: object = {}) => ({ id: "a1", tool_id: "prepare_renewal_pack", status: "pending", expires_at: soon(),
    spoken_summary: "I've prepared a renewal pack for Omar. Nothing is sent or paid. Approve it on this device?", ...over });
  const messages = [{ role: "spidy", text: "Your pack is ready.", approvals: [asked()] }];

  it.each([
    ["waiting", {}], ["declined", { status: "cancelled" }], ["approved", { status: "executed" }],
    ["expired", { expires_at: new Date(Date.now() - 1000).toISOString() }], ["failed", { status: "failed" }],
  ])("is shown as %s", async (state, over) => {
    await size(1440);
    await render(<ChatScreen desk={desk({ messages, actions: [asked(over)] })} />);
    expect(screen.getByText(tr(`chat.approvalState.${state}`))).toBeOnTheScreen();
    // The question, and "Waiting", only while it waits.
    expect(screen.queryAllByText(/Approve it on this device/)).toHaveLength(state === "waiting" ? 1 : 0);
    expect(screen.queryAllByText(tr("chat.approvalState.waiting"))).toHaveLength(state === "waiting" ? 1 : 0);
  });

  it("uses the state stored with the chat when the approval is no longer in the list", async () => {
    await render(<ChatScreen desk={desk({ messages: [{ role: "spidy", text: "", approvals: [asked({ status: "cancelled" })] }], actions: [] })} />);
    expect(screen.getByText(tr("chat.approvalState.declined"))).toBeOnTheScreen();
  });
});
