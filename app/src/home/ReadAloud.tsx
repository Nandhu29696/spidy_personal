/**
 * Home's Read aloud switch: while it is on, SPIDY's answers in Ask SPIDY on Home are
 * spoken. Turning it off also stops anything already being read (an answer, Read my
 * brief, or the tour), and Home passes it to the tour so the tour starts muted too.
 */
import React from "react";
import { useWindowDimensions } from "react-native";

import { useI18n } from "../i18n";
import { IconButton } from "../ui";
import { stopSpeaking } from "./voice";

export function ReadAloudButton({ on, onChange }: { on: boolean; onChange: (on: boolean) => void }) {
  const { t: tr } = useI18n();
  const wide = useWindowDimensions().width >= 1000;
  const toggle = () => {
    if (on) stopSpeaking();
    onChange(!on);
  };
  return <IconButton small={wide} icon={on ? "volume-up" : "volume-off"} label={on ? tr("home.readAloudOn") : tr("home.readAloudOff")}
    active={on} onPress={toggle} />;
}
