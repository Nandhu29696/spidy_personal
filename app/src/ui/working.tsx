// While SPIDY works: a line that keeps counting, so a slow answer never looks stuck.
import React, { useEffect, useState } from "react";
import { View } from "react-native";

import { useI18n } from "../i18n";
import { T } from "./text";

export function Working() {
  const { t: tr } = useI18n();
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);
  // A screen reader hears it once, not every second.
  return (
    <View testID="working" accessible accessibilityLabel={tr("chat.thinking")}>
      <T size={13} muted>{seconds ? tr("chat.thinkingFor", { n: seconds }) : tr("chat.thinking")}</T>
    </View>
  );
}
