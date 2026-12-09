import { useDesk, useSession } from "../lib";
import { ApprovalCard, Body, Button, Card, CommandBar, ResultCard, ScanPanel, SignInCard, styles, TraceTimeline, useTheme, WorkflowGraph } from "../ui";
import * as Clipboard from "expo-clipboard";
import React, { useEffect, useState } from "react";
import { ActivityIndicator, Linking, Platform, ScrollView, Text, useWindowDimensions, View } from "react-native";

import { FamilyWallet } from "../home/Family";
import { canListen, listenOnce, speak } from "../home/voice";

const SUGGESTIONS = [
  "What does my family need to renew?",
  "Sort out my renewals",
  "Why does Lina's visa have to wait?",
  "Pay my car fine",
];

const PERSONAL_DOC_TYPES: [string, string][] = [
  ["passport", "Passport"], ["residence_visa", "Residence visa"], ["emirates_id", "Emirates ID"],
  ["health_insurance", "Health insurance"], ["driving_licence", "Driving licence"],
  ["vehicle_insurance", "Car insurance"], ["vehicle_registration", "Car registration"], ["tenancy_contract", "Tenancy contract"],
];

export default function Home() {
  const session = useSession();
  const t = useTheme();
  if (!session.ready) {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: t.bg }}>
        <ActivityIndicator color={t.accent} />
      </View>
    );
  }
  if (!session.signedIn) {
    return (
      <SignInCard
        title="SPIDY Personal"
        subtitle="Your family's documents, handled. SPIDY watches every expiry date, plans renewals in the right order and gets them ready. You approve; it never pays or submits for you."
        footnote="This device gets its own signing key on first sign-in. Demo data is synthetic."
        onSignIn={session.signIn}
      />
    );
  }
  return <HomeScreen />;
}

function greeting(): string {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function HomeScreen() {
  const { client, signOut } = useSession();
  const t = useTheme();
  const desk = useDesk(client);
  const { width } = useWindowDimensions();
  const wide = width >= 1000;
  const [readAloud, setReadAloud] = useState(true);
  const [listening, setListening] = useState(false);
  const [showGraph, setShowGraph] = useState(false);

  useEffect(() => {
    if (readAloud && desk.reply) speak(desk.reply);
  }, [desk.reply]); // eslint-disable-line react-hooks/exhaustive-deps

  const people = desk.overview?.employees ?? [];
  const me = people.find((p) => p.relationship === "self");
  const home = desk.overview?.company;

  const mic = canListen()
    ? () => {
        setListening(true);
        listenOnce((text) => desk.run(text), () => setListening(false));
      }
    : undefined;

  const openCalendar = async (id: string) => {
    const text = await client.calendarText(id);
    if (Platform.OS === "web") {
      const url = URL.createObjectURL(new Blob([text], { type: "text/calendar" }));
      Object.assign(document.createElement("a"), { href: url, download: `spidy-family-${id.slice(0, 8)}.ics` }).click();
      URL.revokeObjectURL(url);
    } else {
      await Clipboard.setStringAsync(text);
      desk.setReply("Calendar file copied.");
    }
  };

  const header = (
    <View style={[styles.row, { flexWrap: "wrap", gap: 10 }]}>
      <View style={{ flex: 1, minWidth: 220 }}>
        <Text style={{ color: t.accent, fontWeight: "900", letterSpacing: 2, fontSize: 12 }}>SPIDY PERSONAL</Text>
        <Text style={{ color: t.text, fontSize: 28, fontWeight: "900" }}>{greeting()}{me ? `, ${me.employee.split(" ")[0]}` : ""}</Text>
        {home ? <Text style={{ color: t.muted, fontSize: 14 }}>{home.name}</Text> : null}
      </View>
      <Button small kind="ghost" label={readAloud ? "🔊 Read aloud: on" : "🔈 Read aloud: off"} onPress={() => setReadAloud(!readAloud)} />
      <Button small kind="ghost" label="Sign out" onPress={signOut} />
    </View>
  );

  const brief = (
    <View style={{ backgroundColor: t.accent, borderRadius: t.radius, padding: 20, gap: 12 }}>
      <Text style={{ color: "#FFFFFFCC", fontSize: 12, fontWeight: "900", letterSpacing: 1.5 }}>TODAY</Text>
      <Text style={{ color: "#fff", fontSize: 22, fontWeight: "800", lineHeight: 30 }}>{desk.briefing?.sentence ?? "Checking your family's documents…"}</Text>
      <View style={styles.wrap}>
        {desk.briefing?.sentence ? <Button small kind="ghost" label="🔊 Read my brief" onPress={() => speak(desk.briefing!.sentence)} /> : null}
        {!home ? <Button small kind="ghost" label="Load the demo family" onPress={desk.seed} /> : null}
      </View>
    </View>
  );

  const ask = (
    <Card title="Ask SPIDY">
      <CommandBar onSubmit={desk.run} busy={desk.runState === "running"} suggestions={SUGGESTIONS} placeholder="e.g. Sort out my renewals" onMic={mic} listening={listening} />
      {desk.reply ? (
        <View style={{ backgroundColor: t.panel2, borderRadius: 14, padding: 14, gap: 6 }}>
          <Text style={{ color: t.accent, fontSize: 12, fontWeight: "900", letterSpacing: 1 }}>SPIDY</Text>
          <Text style={{ color: t.text, fontSize: 17, lineHeight: 25 }}>{desk.reply}</Text>
        </View>
      ) : null}
      {desk.steps.length ? (
        <View style={{ gap: 8 }}>
          <View style={styles.row}>
            <Text style={{ color: t.muted, fontSize: 13, fontWeight: "800", flex: 1 }}>HOW SPIDY WORKED IT OUT {desk.meta ? `· ${desk.meta}` : ""}</Text>
            <Button small kind="ghost" label={showGraph ? "Hide agents" : "Show agents"} onPress={() => setShowGraph(!showGraph)} />
          </View>
          {showGraph ? <WorkflowGraph steps={desk.steps} finished={desk.runState !== "running" && desk.runState !== "waiting"} /> : null}
          <TraceTimeline steps={desk.steps} />
        </View>
      ) : null}
    </Card>
  );

  const approvals = desk.pending.length ? (
    <Card title="Needs your OK">
      {desk.pending.map((a) => (
        <ApprovalCard key={a.id} action={a} busy={desk.busyAction === a.id} onApprove={() => desk.decide(a, true)} onDecline={() => desk.decide(a, false)}
          deviceNote={client.keyIsHardwareBacked ? undefined : "(Interim software key on this phone.)"} />
      ))}
    </Card>
  ) : null;

  const family = (
    <Card title="Family documents">
      <FamilyWallet
        people={people}
        onPlan={(name) => desk.run(`What should ${name.split(" ")[0]} renew first, and why?`)}
        onPrepare={(name) => desk.run(`Sort out ${name.split(" ")[0]}'s renewals for me`)}
      />
    </Card>
  );

  const done = desk.done.length ? (
    <Card title="Done">
      {desk.done.map((a) => (
        <ResultCard key={a.id} action={a} onCalendar={() => openCalendar(a.id)} onCopy={(text) => Clipboard.setStringAsync(text)}
          onWhatsApp={(text) => Linking.openURL(`https://wa.me/?text=${encodeURIComponent(text)}`)} />
      ))}
    </Card>
  ) : null;

  const add = (
    <Card title="Add a document">
      <Body muted size={14}>Take a photo of a passport, visa or Emirates ID. SPIDY reads it, you check it, then it's saved. The photo isn't stored.</Body>
      <ScanPanel client={client} employees={people} docTypes={PERSONAL_DOC_TYPES} personLabel="Family member"
        onRun={(id) => { desk.showRun(id); desk.setRunState("done"); }} onSaved={desk.refreshAll} />
    </Card>
  );

  const trust = (
    <Body muted size={13}>
      {home?.synthetic ? "Synthetic demo family. " : ""}SPIDY never pays, submits or sends anything on its own. Rules are SPIDY's planning policy, each with a link to the official source to check.
    </Body>
  );

  return (
    <ScrollView style={{ flex: 1, backgroundColor: t.bg }} contentContainerStyle={{ padding: wide ? 28 : 16, gap: 16, maxWidth: 1200, width: "100%", alignSelf: "center" }}>
      {header}
      {wide ? (
        <View style={{ flexDirection: "row", gap: 16, alignItems: "flex-start" }}>
          <View style={{ flex: 1, gap: 16 }}>
            {brief}
            {approvals}
            {ask}
            {done}
          </View>
          <View style={{ flex: 1, gap: 16 }}>
            {family}
            {add}
            {trust}
          </View>
        </View>
      ) : (
        <>
          {brief}
          {approvals}
          {ask}
          {family}
          {done}
          {add}
          {trust}
        </>
      )}
    </ScrollView>
  );
}
