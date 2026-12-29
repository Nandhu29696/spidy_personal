// Standard states (blueprint §19.3; FIGMA_SPEC C20 Skeleton, C23 OfflineBanner; ADR 0035).
import React, { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, Animated, View, ViewStyle } from "react-native";

import { useI18n } from "../i18n";
import { useOnline } from "../lib/network";
import { styles } from "./basics";
import { Icon } from "./icon";
import { T } from "./text";
import { useTheme } from "./theme";

/** True when the system asks for less motion. */
function useReduceMotion(): boolean {
  const [reduce, setReduce] = useState(false);
  useEffect(() => {
    let alive = true;
    AccessibilityInfo.isReduceMotionEnabled?.().then((v) => alive && setReduce(!!v)).catch(() => {});
    const sub = AccessibilityInfo.addEventListener?.("reduceMotionChanged", (v: boolean) => setReduce(!!v));
    return () => {
      alive = false;
      sub?.remove?.();
    };
  }, []);
  return reduce;
}

export type SkeletonShape = "rows" | "cards" | "lines" | "bubbles" | "tiles";

/**
 * A skeleton of the final layout (C20). It appears only after `delay` ms, so a
 * quick load changes nothing on screen. The blocks are hidden from screen
 * readers; the container says "Loading" once. The pulse stops when the system
 * asks for less motion.
 */
export function Skeleton({ shape = "rows", count = 3, delay = 300 }: { shape?: SkeletonShape; count?: number; delay?: number }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const reduce = useReduceMotion();
  const [shown, setShown] = useState(delay <= 0);
  const pulse = useRef(new Animated.Value(1)).current;

  useEffect(() => {
    if (shown) return;
    const timer = setTimeout(() => setShown(true), delay);
    return () => clearTimeout(timer);
  }, [delay, shown]);

  useEffect(() => {
    if (!shown || reduce) {
      pulse.setValue(1);
      return;
    }
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(pulse, { toValue: 0.55, duration: 700, useNativeDriver: false }),
      Animated.timing(pulse, { toValue: 1, duration: 700, useNativeDriver: false }),
    ]));
    loop.start();
    return () => loop.stop();
  }, [shown, reduce, pulse]);

  if (!shown) return null;
  const block = (style: ViewStyle, key?: React.Key) => (
    <View key={key} style={[{ backgroundColor: t.panel2, borderRadius: 10 }, style]} />
  );
  const items = Array.from({ length: count }, (_, i) => i);
  let body: React.ReactNode;
  if (shape === "rows") {
    body = items.map((i) => (
      <View key={i} style={[styles.row, { gap: 12, paddingVertical: 11, borderTopWidth: i ? 1 : 0, borderTopColor: t.line }]}>
        {block({ width: 36, height: 36, borderRadius: 18 })}
        <View style={{ flex: 1, gap: 8 }}>
          {block({ height: 14, width: `${70 - (i % 3) * 12}%` })}
          {block({ height: 11, width: `${45 - (i % 2) * 10}%` })}
        </View>
      </View>
    ));
  } else if (shape === "cards") {
    body = items.map((i) => (
      <View key={i} style={{ backgroundColor: t.panel, borderColor: t.line, borderWidth: 1, borderRadius: t.radius, padding: 16, gap: 10 }}>
        {block({ height: 16, width: "40%" })}
        {block({ height: 12, width: "85%" })}
        {block({ height: 12, width: "65%" })}
      </View>
    ));
  } else if (shape === "bubbles") {
    body = items.map((i) => (
      <View key={i} style={{ alignItems: i % 2 ? "flex-start" : "flex-end" }}>
        {block({ height: i % 2 ? 58 : 40, width: i % 2 ? "70%" : "45%", borderRadius: t.radiusInner })}
      </View>
    ));
  } else if (shape === "tiles") {
    body = (
      <View style={[styles.wrap, { gap: 12 }]}>
        {items.map((i) => block({ height: 92, flexBasis: "30%", flexGrow: 1, borderRadius: t.radiusInner }, i))}
      </View>
    );
  } else {
    body = items.map((i) => block({ height: 12, width: `${90 - (i % 3) * 15}%` }, i));
  }
  return (
    <View accessible accessibilityRole="progressbar" accessibilityLabel={tr("state.loading")}>
      <Animated.View importantForAccessibility="no-hide-descendants" accessibilityElementsHidden {...({ "aria-hidden": true } as any)}
        style={{ gap: shape === "rows" ? 0 : 12, opacity: pulse }}>
        {body}
      </Animated.View>
    </View>
  );
}

/**
 * The offline banner (C23): a full-width bar under the app bar while SPIDY
 * cannot be reached, then "Back online" for 3 seconds. A polite live region.
 */
export function OfflineBanner() {
  const t = useTheme();
  const { t: tr } = useI18n();
  const online = useOnline();
  const [back, setBack] = useState(false);
  const wasOffline = useRef(!online);

  useEffect(() => {
    if (!online) {
      wasOffline.current = true;
      setBack(false);
      return;
    }
    if (!wasOffline.current) return;
    wasOffline.current = false;
    setBack(true);
    const timer = setTimeout(() => setBack(false), 3000);
    return () => clearTimeout(timer);
  }, [online]);

  if (online && !back) return null;
  return (
    <View accessibilityLiveRegion="polite"
      style={[styles.row, { gap: 10, paddingHorizontal: 16, paddingVertical: 10, backgroundColor: online ? t.okTint : t.expiredTint,
        borderBottomWidth: 1, borderBottomColor: online ? t.ok : t.expired }]}>
      <Icon name={online ? "wifi" : "wifi-off"} size={18} color={online ? t.ok : t.expired} />
      <T size={13} w={600} style={{ flex: 1 }}>{online ? tr("state.backOnline") : tr("state.offline")}</T>
    </View>
  );
}
