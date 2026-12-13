/**
 * A one-minute tour for someone opening the judge demo cold (ADR 0048): what
 * SPIDY caught, approving before it acts, and asking a question. A panel at
 * the bottom of Home that scrolls each part into view on the web. It opens
 * once per device in the demo build and again from the demo banner. It only
 * points; every action is still the person's own tap.
 */
import React, { useEffect, useState } from "react";
import { Platform, Pressable, View } from "react-native";

import { useI18n } from "../i18n";
import type { SpidyClient } from "../lib";
import { Button, Icon, styles, T, useTheme } from "../ui";

const STEPS = 3;

function bringIntoView(testId: string, block: "start" | "center" = "start") {
  if (Platform.OS !== "web" || typeof document === "undefined") return;
  document.querySelector(`[data-testid="${testId}"]`)?.scrollIntoView({ behavior: "smooth", block });
}

/** Opens by itself once per device; `openSignal` changing opens it again. */
export function useTour(client: SpidyClient, enabled: boolean) {
  const [step, setStep] = useState<number | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    client.noteSeen("tour").then((seen) => { if (alive && !seen) setStep(0); });
    return () => { alive = false; };
  }, [client, enabled]);
  const close = () => {
    setStep(null);
    void client.markNoteSeen("tour");
  };
  return { step, setStep, open: () => setStep(0), close };
}

export function Tour({ step, setStep, close, pending, made, onAsk }: {
  step: number | null; setStep: (n: number) => void; close: () => void;
  /** Approvals waiting, and renewal packs made: step 2 follows them. */
  pending: number; made: number; onAsk: (question: string) => void;
}) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const [madeAtStart, setMadeAtStart] = useState(made);

  useEffect(() => {
    if (step === 1) bringIntoView("caught");
    if (step === 2) { setMadeAtStart(made); bringIntoView("caught-actions", "center"); }
    if (step === 3) bringIntoView("ask");
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (step === 2 && pending > 0) bringIntoView("approvals", "center");
  }, [step, pending]);

  if (step === null) return null;
  const doneHere = step === 2 && made > madeAtStart;
  const body =
    step === 0 ? tr("tour.welcomeBody")
      : step === 1 ? tr("tour.s1Body")
      : step === 2 ? (doneHere ? tr("tour.s2Done") : pending > 0 ? tr("tour.s2Pending") : tr("tour.s2Body"))
      : tr("tour.s3Body");
  const title = step === 0 ? tr("tour.welcomeTitle") : tr(`tour.s${step}Title`);

  return (
    <View testID="tour" pointerEvents="box-none" style={{ position: "absolute", left: 0, right: 0, bottom: 16, alignItems: "center", paddingHorizontal: 12 }}>
      <View accessibilityRole="none" style={{ width: "100%", maxWidth: 560, backgroundColor: t.raised, borderRadius: 20, borderWidth: 1,
        borderColor: t.accent, padding: 16, gap: 10, shadowColor: "#000", shadowOpacity: 0.45, shadowRadius: 18, shadowOffset: { width: 0, height: 6 } }}>
        <View style={[styles.row, { gap: 8 }]}>
          <Icon name="tour" size={18} color={t.accent} />
          <T w={700} size={12} color={t.accent} label style={{ flex: 1 }}>
            {step === 0 ? tr("tour.label") : tr("tour.step", { n: step, of: STEPS })}
          </T>
          <Pressable onPress={close} accessibilityRole="button" accessibilityLabel={tr("tour.skip")} hitSlop={8}>
            <Icon name="close" size={18} color={t.muted} />
          </Pressable>
        </View>
        <T w={800} size={17} accessibilityRole="header">{title}</T>
        <T size={14} style={{ lineHeight: 21 }} accessibilityLiveRegion="polite">{body}</T>
        {step === 3 ? (
          <Button small kind="ghost" icon="chat-bubble-outline" label={tr("tour.question")} onPress={() => onAsk(tr("tour.question"))} />
        ) : null}
        {step === 3 ? <T size={12} muted>{tr("tour.footer")}</T> : null}
        <View style={[styles.row, { gap: 8, justifyContent: "flex-end" }]}>
          {step === 0 ? <Button small kind="quiet" label={tr("tour.skip")} onPress={close} /> : null}
          {step < STEPS
            ? <Button small label={step === 0 ? tr("tour.start") : tr("tour.next")} onPress={() => setStep(step + 1)} />
            : <Button small label={tr("tour.finish")} onPress={close} />}
        </View>
      </View>
    </View>
  );
}
