import {
  Briefing, CalendarItem, cityKey, MemberOverview, skyOf, SpidyClient, TodayWeather, tripDates, uaeClock, useDesk, useOnline, useSession,
  withTrip,
  SIMPLE,
} from "../lib";
import { I18n, useI18n } from "../i18n";
import {
  ApprovalCard, Avatar, Button, Card, CommandBar, Icon, Logo, PeopleOrder, readiness, ReadinessRing, Reply, ResultCard, ScanPanel,
  SignInCard, Skeleton, Sources, StarPattern, Status, styles, T, Timeline90, TraceTimeline, useTheme, Wordmark, WorkflowGraph, Working,
} from "../ui";
import * as Clipboard from "expo-clipboard";
import React, { useEffect, useRef, useState } from "react";
import { ActivityIndicator, Linking, Platform, ScrollView, useWindowDimensions, View } from "react-native";

import { AgentsSheet } from "../home/Agents";
import { Caught } from "../home/Caught";
import { FamilyWallet, sortMembers } from "../home/Family";
import { packFor, prepareState } from "../home/Prepare";
import { ReadAloudButton } from "../home/ReadAloud";
import { showPart, Tour, useTour } from "../home/Tour";
import { canListen, listenOnce, speak, speakReply } from "../home/voice";
import { ChatScreen } from "../screens/Chat";
import { Bell, BellProvider, Empty, money, Row, ToastHost, TopBar, useLoad, useWide } from "../screens/kit";
import { MoneyScreen } from "../screens/Money";
import { inviteFromUrl, MoreScreen } from "../screens/More";
import { Noticed } from "../screens/Noticed";
import { AiNote, AiTag } from "../screens/Trust";
import { NotificationsPanel, useInbox } from "../screens/Notifications";
import { PlanScreen } from "../screens/Plan";
import { Desk, Shell, Tab, tabsFor } from "../screens/Shell";
import { TryOwn } from "../screens/TryOwn";
import { VaultScreen } from "../screens/Vault";

// The judge-demo build (ADR 0048): no sign-in, straight into the synthetic family.
const DEMO = process.env.EXPO_PUBLIC_SPIDY_DEMO === "1";

const PERSONAL_DOC_TYPES = [
  "passport", "residence_visa", "emirates_id", "health_insurance", "driving_licence",
  "vehicle_insurance", "vehicle_registration", "tenancy_contract",
];

/** The sample household the server creates; its name is worded on the device. */
const DEMO_FAMILY = "The Haddad family (synthetic demo)";

export default function Home() {
  const session = useSession();
  const t = useTheme();
  const { t: tr } = useI18n();
  if (!session.ready) {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: t.bg }}>
        <ActivityIndicator color={t.accent} />
      </View>
    );
  }
  if (!session.signedIn && DEMO) return <DemoStart />;
  if (!session.signedIn) {
    return <SignInCard title={tr("app.name")} subtitle={tr("signin.subtitle")} footnote={tr("signin.footnote")} notice={session.notice}
      onSignIn={session.signIn} onPasskey={session.signInWithPasskey} />;
  }
  // Opening another household starts the signed-in screens again in it (ADR 0033).
  return <SignedIn key={session.householdKey} />;
}

/** Starts a judge demo at once; on failure says why and offers to try again. */
function DemoStart() {
  const session = useSession();
  const t = useTheme();
  const { t: tr } = useI18n();
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const started = useRef(-1);
  useEffect(() => {
    if (started.current === attempt) return; // one demo per attempt, even if the effect runs twice
    started.current = attempt;
    setError(null);
    session.startDemo().catch((e: unknown) => setError(e instanceof Error && e.message ? e.message : tr("demo.failed")));
  }, [attempt]);
  return (
    <View style={{ flex: 1, alignItems: "center", justifyContent: "center", gap: 16, padding: 24, backgroundColor: t.bg }}>
      <Wordmark />
      {error ? (
        <>
          <T w={700} size={16} style={{ textAlign: "center" }}>{tr("demo.failed")}</T>
          <T size={14} muted style={{ textAlign: "center", maxWidth: 420 }}>{error}</T>
          <Button label={tr("demo.retry")} onPress={() => setAttempt((n) => n + 1)} />
        </>
      ) : (
        <>
          <ActivityIndicator color={t.accent} />
          <T w={700} size={16} accessibilityRole="header" style={{ textAlign: "center" }}>{tr("demo.opening")}</T>
          <T size={14} muted style={{ textAlign: "center", maxWidth: 420 }}>{tr("demo.openingSub")}</T>
        </>
      )}
    </View>
  );
}

/** Signed in: one shared desk (runs, approvals, records) behind the rail or bottom bar. */
function SignedIn() {
  const { client, signOut } = useSession();
  const { t: tr } = useI18n();
  const desk = useDesk(client);
  // Opened from an invitation link (ADR 0024): start where it can be accepted.
  const [tab, setTab] = useState<Tab>(() => (inviteFromUrl() ? "more" : "home"));
  const deviceNote = client.keyIsHardwareBacked ? undefined : tr("approval.softKey");
  const props = { client, desk, deviceNote };
  // Screen 16: full screen on phones (the tab underneath stays mounted, so
  // nothing typed is lost); a panel over the end side on wide screens.
  const inbox = useInbox(client, desk.overview?.household?.id, desk.changes);
  const [inboxOpen, setInboxOpen] = useState(false);
  const { wide } = useWide();
  const [readAloud, setReadAloud] = useState(true);
  // The judge demo's tour of every screen: once per device, and again from Home's banner.
  const tour = useTour(client, DEMO && desk.loaded && (desk.overview?.members ?? []).length > 0);
  const askFromTour = useRef<((question: string) => void) | null>(null);
  const tabs = tabsFor(desk);
  const shown: Tab = tabs.includes(tab) ? tab : "home";
  const go = (next: Tab) => {
    setTab(next);
    setInboxOpen(false);
  };
  const panel = inboxOpen ? (
    <NotificationsPanel desk={desk} inbox={inbox} deviceNote={deviceNote} onClose={() => setInboxOpen(false)} go={go} />
  ) : null;
  return (
    <PeopleOrder.Provider value={sortMembers(desk.overview?.members ?? []).map((p) => p.name)}>
    <BellProvider value={{ unread: inbox.unread, pending: desk.pending.length, open: () => setInboxOpen(true) }}>
      <ToastHost>
        <View style={{ flex: 1 }}>
          <Shell tab={shown} setTab={go} pendingCount={desk.pending.length} tabs={tabs}>
            <View style={{ flex: 1, display: inboxOpen && !wide ? "none" : "flex" }}>
              {shown === "home" ? <HomeScreen desk={desk} go={setTab} tour={tour} readAloud={readAloud} setReadAloud={setReadAloud} askFromTour={askFromTour} /> : null}
              {shown === "chat" ? <ChatScreen desk={desk} deviceNote={deviceNote} /> : null}
              {shown === "docs" ? <VaultScreen {...props} /> : null}
              {shown === "plan" ? <PlanScreen {...props} /> : null}
              {shown === "money" ? <MoneyScreen {...props} /> : null}
              {shown === "more" ? <MoreScreen {...props} onSignOut={signOut} onTryAgent={(q) => { setTab("home"); desk.run(q); }} /> : null}
              <Tour step={tour.step} setStep={tour.setStep} close={tour.close} pending={desk.pending.length} made={desk.done.length}
                onAsk={(q) => askFromTour.current?.(q)} onTab={go} muted={!readAloud} />
            </View>
            {!wide ? panel : null}
          </Shell>
          {wide ? panel : null}
        </View>
      </ToastHost>
    </BellProvider>
    </PeopleOrder.Provider>
  );
}

const UP_ICON: Record<string, any> = { event: "event", bill: "receipt-long", subscription: "autorenew", birthday: "cake", renewal: "badge", school: "school", chore: "cleaning-services", task: "task-alt" };

/** Phase 2 on Home: the next 7 days from the family calendar. */
function UpNext({ client, hid, changes, onOpen }: { client: SpidyClient; hid: string; changes: number; onOpen: () => void }) {
  const t = useTheme();
  const { t: tr, date } = useI18n();
  const to = uaeClock(new Date(Date.now() + 7 * 86400000)).slice(0, 10);
  const cal = useLoad(() => client.get<{ items: CalendarItem[] }>(`/households/${hid}/calendar?to=${to}`), [client, hid, changes]);
  const items = (cal.data?.items ?? []).slice(0, 6);
  return (
    <Card title={tr("home.upNext")} icon="calendar-month" right={<Button small kind="quiet" label={tr("home.openPlan")} onPress={onOpen} />}>
      {cal.loading && !cal.data ? <Skeleton shape="rows" count={3} /> : null}
      {!cal.loading && !items.length ? <Empty icon="event-available" text={tr("plan.noEvents")} /> : null}
      <View>
        {items.map((i, k) => (
          <Row key={i.id} first={k === 0} lead={<Icon name={UP_ICON[i.type] ?? "event"} size={20} color={i.type === "renewal" ? t.due : t.muted} />}
            title={i.title} sub={`${date(i.at.slice(0, 10), true)}${i.at.length > 10 ? ` · ${i.at.slice(11, 16)}` : ""}`}
            trail={i.amount ? <T w={700} size={13}>{money(i.amount)}</T> : undefined} />
        ))}
      </View>
    </Card>
  );
}

function greeting(i: I18n): string {
  const h = Number(uaeClock().slice(11, 13));
  return i.t(h < 12 ? "home.morning" : h < 18 ? "home.afternoon" : "home.evening");
}

/** An icon for each kind of sky in the brief's weather line. */
const SKY_ICON: Record<string, React.ComponentProps<typeof Icon>["name"]> = {
  clear: "wb-sunny", partly: "wb-cloudy", cloudy: "cloud", fog: "cloud", drizzle: "grain", rain: "umbrella",
  showers: "umbrella", snow: "ac-unit", thunder: "thunderstorm", unknown: "wb-cloudy",
};

/** The brief in the UI language. English uses the server's sentence word for
 * word; Arabic is composed from the same alerts and counts. */
function briefSentence(i: I18n, briefing: Briefing | null, members: MemberOverview[], hasHousehold: boolean): string | null {
  if (!briefing) return null;
  if (i.lang === "en") return briefing.sentence;
  if (!hasHousehold) return i.t("brief.noHousehold");
  const alerts = briefing.alerts ?? [];
  const upcoming = members.flatMap((m) => m.documents).filter((d) => d.status === "due").length;
  if (!alerts.length) return upcoming ? i.t("brief.nothingUrgent", { n: upcoming }) : i.t("brief.allClear");
  const first = alerts[0];
  let s = `${i.tn("brief.attention", alerts.length)} ${i.t("brief.mostUrgent", {
    name: first.member, doc: i.docLabel(first.doc_type ?? "", first.document), when: i.when(first.days_left),
  })}`;
  if (upcoming) s += ` ${i.t("brief.more", { n: upcoming })}`;
  return s;
}

function HomeScreen({ desk, go, tour, readAloud, setReadAloud, askFromTour }: {
  desk: Desk; go: (tab: Tab) => void; tour: ReturnType<typeof useTour>;
  readAloud: boolean; setReadAloud: (on: boolean) => void;
  /** The tour's question is asked here, in Ask SPIDY. */
  askFromTour: React.RefObject<((question: string) => void) | null>;
}) {
  const { client, signOut } = useSession();
  const t = useTheme();
  const i18n = useI18n();
  const { t: tr, rtl } = i18n;
  const { width, height } = useWindowDimensions();
  const wide = width >= 1000;
  // A computer window: three columns and one top row, so the short Home fits without scrolling. A low window is tighter still.
  const columns = SIMPLE && width >= 1280;
  const tight = columns && height < 900;
  const [listening, setListening] = useState(false);
  const [showGraph, setShowGraph] = useState(false);
  const [heroSize, setHeroSize] = useState({ w: 0, h: 0 });
  // SPIDY's agents (home/Agents.tsx). "Try it" asks the question here and scrolls to Ask SPIDY;
  // opened from More, Home starts with the question already running and scrolls once it is drawn.
  const [agentsOpen, setAgentsOpen] = useState(false);
  const [tryOwn, setTryOwn] = useState(false);
  // Approvals show under the card the request came from: Ask SPIDY, or else "SPIDY caught this".
  const [fromAsk, setFromAsk] = useState(desk.runState === "running");
  const askSpidy = (text: string) => { setFromAsk(true); desk.run(text); };
  // Preparing renewals: the button shows it at once, then the approval card (or, if there is none, the answer) scrolls into view.
  const [preparing, setPreparing] = useState<string | null>(null);
  const awaiting = useRef<string | null>(null);
  const stateOf = (person: MemberOverview) => prepareState(person, preparing, desk.pending, desk.done);
  const prepare = async (name: string) => {
    if (packFor(desk.pending, name)) return scrollToApprovals();
    if (desk.runState === "running") return;
    setFromAsk(false);
    setPreparing(name);
    awaiting.current = name;
    await desk.run(`Sort out ${name.split(" ")[0]}'s renewals for me`);
    setPreparing(null);
  };
  useEffect(() => {
    const name = awaiting.current;
    if (!name || preparing) return;
    if (packFor(desk.pending, name)) {
      awaiting.current = null;
      scrollToApprovals();
    } else if (desk.runState === "done" || desk.runState === "failed") {
      awaiting.current = null;
      scrollToAsk();
    }
  }, [preparing, desk.pending.length, desk.runState]); // eslint-disable-line react-hooks/exhaustive-deps
  const scroller = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const askRef = useRef<React.ComponentRef<typeof View>>(null);
  const askY = useRef(0);
  const approvalsY = useRef(0);
  const columnY = useRef(0);
  const scrollOnMount = useRef(desk.runState === "running");
  // An answer from before Home was opened again is on the screen, but is not read out a second time.
  const oldReply = useRef(desk.runState === "running" ? "" : desk.reply);

  useEffect(() => {
    if (!readAloud || !desk.reply || desk.reply === oldReply.current) return;
    const last = desk.messages[desk.messages.length - 1];  // SPIDY's stored reply: the natural voice can read it
    if (last?.role === "spidy" && last.id && last.text === desk.reply) speakReply(client, last.id, last.text);
    else speak(desk.reply);
  }, [desk.reply]); // eslint-disable-line react-hooks/exhaustive-deps
  // On the tour, an answer to a question asked here comes into view by itself.
  useEffect(() => {
    if (tour.step === null || !desk.reply || !fromAsk || desk.reply === oldReply.current) return undefined;
    const timer = setTimeout(() => showPart("answer"), 400);
    return () => clearTimeout(timer);
  }, [desk.reply]); // eslint-disable-line react-hooks/exhaustive-deps

  const online = useOnline();
  const people = desk.overview?.members ?? [];
  const me = people.find((p) => p.relationship === "self");
  const home = desk.overview?.household;
  const docs = people.flatMap((p) => p.documents.map((d) => ({ ...d, person: p.name })));
  const ready = readiness(docs);
  const soonest = docs.filter((d) => d.status !== "ok").sort((a, b) => a.days_left - b.days_left).slice(0, 3);
  const sentence = briefSentence(i18n, desk.briefing, people, !!home);
  const firstAlert = desk.briefing?.alerts?.[0];

  const mic = canListen()
    ? () => {
        setListening(true);
        listenOnce(askSpidy, () => setListening(false), i18n.lang);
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
      desk.setReply(tr("result.copied"));
    }
  };

  const today = desk.overview?.today ?? desk.briefing?.today;
  const trip = tripDates(today);
  const tripIdea = tr("ask.trip", { from: i18n.date(trip.from, false), to: i18n.date(trip.to, false) });
  // Today's weather in the brief (Weather agent). Its own request: the brief never waits for it, and
  // when Open-Meteo can't be reached the line is simply left out.
  const wx = useLoad<TodayWeather | null>(() => (home ? client.get<TodayWeather>("/compliance/briefing/weather")
    : Promise.resolve(null)), [client, home?.id]);
  const sky = wx.data?.available && typeof wx.data.high_c === "number" && typeof wx.data.low_c === "number" ? wx.data : null;
  const skyWords = sky ? (() => {
    const named = tr(`weather.city.${cityKey(sky.city)}`);
    const vars = {
      city: named.startsWith("weather.") ? sky.city ?? "" : named, sky: tr(`weather.sky.${skyOf(sky.weather_code)}`),
      high: Math.round(sky.high_c as number), low: Math.round(sky.low_c as number), n: Math.round(sky.rain_chance_pct ?? 0),
    };
    return {
      icon: SKY_ICON[skyOf(sky.weather_code)] ?? "wb-cloudy",
      line: [tr("weather.today", vars), tr("weather.range", vars), vars.sky, tr("weather.rain", vars)].join(" · "),
      spoken: tr("weather.spoken", vars),
    };
  })() : null;
  /** Phone widths: the demo note stacks its buttons under the text. */
  const phone = width < 480;

  const header = (
    <View style={{ gap: 16 }}>
      <TopBar extra={
        <ReadAloudButton on={readAloud} onChange={setReadAloud} />
      } />
      <View style={columns ? [styles.row, { gap: 24 }] : { gap: 16 }}>
      <View style={{ gap: 2 }}>
        <T w={800} size={tight ? 28 : wide ? 32 : 28} accessibilityRole="header">
          {me ? tr("home.greetName", { greeting: greeting(i18n), name: me.name.split(" ")[0] }) : greeting(i18n)}
        </T>
        <T size={14} muted>{[today ? i18n.date(today) : "", home ? (home.name === DEMO_FAMILY ? tr("home.demoFamily") : home.name) : ""].filter(Boolean).join(" · ")}</T>
      </View>
      {home?.synthetic ? (
        // On phones the note runs full width (three lines) with Tour and Start over side by side under it;
        // wider, the buttons sit beside the note when there is room.
        <View style={[phone ? { gap: 8 } : [styles.row, columns ? { flex: 1 } : { flexWrap: "wrap" }], { backgroundColor: t.panel, borderColor: t.line,
          borderWidth: 1, borderRadius: t.radiusInner, paddingHorizontal: 16, paddingVertical: phone ? 12 : 8 }]}>
          <View style={[styles.row, { flex: phone ? undefined : 1, minWidth: phone ? undefined : 220, alignItems: "flex-start" }]}>
            <Icon name="science" size={17} color={t.muted} />
            <T size={width < 360 ? 12 : 13} style={{ flex: 1 }}>{tr(DEMO ? "demo.banner" : "home.synthetic")}</T>
          </View>
          {DEMO ? (
            <View style={[phone ? styles.wrap : styles.row, { gap: 8 }]}>
              <View style={phone ? { width: "100%" } : undefined}>
                <Button small block={phone} kind="ghost" icon="tune" label={tr("tryOwn.open")} onPress={() => setTryOwn(true)} />
              </View>
              <View style={phone ? { flex: 1 } : undefined}>
                <Button small block={phone} kind="quiet" icon="tour" label={tr("tour.open")} onPress={tour.open} />
              </View>
              <View style={phone ? { flex: 1 } : undefined}>
                <Button small block={phone} kind="quiet" label={tr("demo.startOver")} onPress={() => void signOut()} />
              </View>
            </View>
          ) : null}
        </View>
      ) : null}
      </View>
      {rtl ? (
        <View style={[styles.row, { ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, paddingHorizontal: 16, paddingVertical: 8 }]}>
          <Icon name="translate" size={17} color={t.muted} />
          <T size={13} style={{ flex: 1 }}>{tr("lang.arabicNote")}</T>
        </View>
      ) : null}
    </View>
  );

  const brief = (
    <View testID="brief" onLayout={(e) => setHeroSize({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
      style={{ ...t.card, backgroundColor: t.hero, borderRadius: t.radius, borderWidth: 1, borderColor: t.heroLine, padding: phone || columns ? 16 : 24, gap: columns ? 8 : 16, overflow: "hidden" }}>
      {heroSize.w ? <StarPattern width={heroSize.w} height={heroSize.h} color={t.heroMuted} /> : null}
      <View style={[styles.row, { gap: 8 }]}>
        <T w={800} size={12} color={t.heroMuted} label>{tr("brief.eyebrow")}</T>
        <AiTag small color={t.heroMuted} />
      </View>
      <T w={700} size={columns ? 18 : 21} color={t.onHero} accessibilityLiveRegion="polite">{sentence ?? tr("brief.checking")}</T>
      {skyWords ? (
        <View testID="brief-weather" style={{ gap: columns ? 0 : 2 }}>
          <View style={[styles.row, { gap: 8 }]}>
            <Icon name={skyWords.icon} size={18} color={t.heroMuted} />
            <T size={14} color={t.heroMuted} style={{ flexShrink: 1 }}>{skyWords.line}</T>
          </View>
          {/* Open-Meteo's data is CC BY 4.0: the credit stays next to it. */}
          <T size={11} color={t.heroMuted} accessibilityRole="link"
            onPress={() => void Linking.openURL(sky?.source_url ?? "https://open-meteo.com")}>{tr("weather.credit")}</T>
        </View>
      ) : null}
      <View style={styles.wrap}>
        {sentence ? <Button small kind="heroMain" icon="play-arrow" label={tr("brief.read")}
          onPress={() => speak(skyWords ? `${sentence} ${skyWords.spoken}` : sentence)} /> : null}
        {firstAlert ? (
          <Button small kind="hero" label={tr("brief.why")}
            onPress={() => desk.run(`What should ${firstAlert.member.split(" ")[0]} renew first, and why?`)} />
        ) : null}
        {!home ? <Button small kind="hero" icon="family-restroom" label={tr("brief.loadDemo")} onPress={desk.seed} /> : null}
      </View>
    </View>
  );

  const approvals = desk.pending.length ? (
    <View testID="approvals" onLayout={(e) => { approvalsY.current = e.nativeEvent.layout.y; }} style={{ gap: 12 }}>
      {desk.pending.map((a) => (
        <ApprovalCard key={a.id} action={a} busy={desk.busyAction === a.id} error={desk.errorFor(a.id)} onApprove={() => desk.decide(a, true)} onDecline={() => desk.decide(a, false)}
          deviceNote={client.keyIsHardwareBacked ? undefined : tr("approval.softKey")} />
      ))}
    </View>
  ) : null;

  const readinessCard = docs.length ? (
    <View testID="documents">
    <Card title={tr("readiness.title")} icon="health-and-safety">
      <View style={[styles.row, { gap: 16 }]}>
        <ReadinessRing r={ready} />
        <View style={{ flex: 1, gap: 8 }}>
          <Status status="expired" label={`${ready.expired}  ${tr("readiness.expired")}`} size={14} />
          <Status status="due" label={`${ready.due}  ${tr("readiness.due")}`} size={14} />
          <Status status="ok" label={`${ready.ok}  ${tr("readiness.ok")}`} size={14} />
        </View>
      </View>
      {/* On the short Home, "SPIDY caught this" already lists what is due, with its dates. */}
      {SIMPLE && people.length ? null : <View>
        <T w={700} size={12} muted label style={{ marginTop: 8 }}>{tr("readiness.next90")}</T>
        <Timeline90 days={docs} />
        {soonest.map((d, k) => (
          <View key={`${d.person}-${d.doc_type}`} style={[styles.row, { gap: 8, paddingVertical: 8, borderTopWidth: k ? 1 : 0, borderTopColor: t.line }]}>
            <Avatar name={d.person} size={28} />
            <T size={14} style={{ flex: 1 }}>{`${d.person.split(" ")[0]} · ${i18n.docLabel(d.doc_type, d.label)}`}</T>
            <Status status={d.status} label={i18n.when(d.days_left, true)} />
          </View>
        ))}
      </View>}
    </Card>
    </View>
  ) : null;

  // On the web a View is a DOM node, and its position is read when scrolling: onLayout there only
  // fires when a card's size changes, not when cards above it grow. Native apps use onLayout.
  const scrollToAsk = () => setTimeout(() => {
    const node = askRef.current as any;
    if (Platform.OS === "web" && typeof node?.scrollIntoView === "function") node.scrollIntoView({ behavior: "smooth", block: "start" });
    else scroller.current?.scrollTo({ y: Math.max(0, (wide ? columnY.current : 0) + askY.current - 12), animated: true });
  }, 300);
  const scrollToApprovals = () => {
    setTimeout(() => {
      if (Platform.OS === "web") showPart("approvals");
      else scroller.current?.scrollTo({ y: Math.max(0, (wide ? columnY.current : 0) + approvalsY.current - 12), animated: true });
    }, 300);
  };
  useEffect(() => {
    if (scrollOnMount.current) {
      scrollOnMount.current = false;
      scrollToAsk();
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const tryAgent = (question: string) => {
    setAgentsOpen(false);
    askSpidy(question);
    scrollToAsk();
  };

  askFromTour.current = (question) => { askSpidy(question); scrollToAsk(); };

  // The answer appears in Ask SPIDY, which is above the cards that offer this question.
  const why = (name: string) => {
    desk.run(`What should ${name.split(" ")[0]} renew first, and why?`);
    scrollToAsk();
  };

  // The links under the answer on screen: the same ones Chat shows for it.
  const last = desk.messages[desk.messages.length - 1];
  const answerSources = last?.role === "spidy" ? last.sources : undefined;

  const ask = (
    <View testID="ask" ref={askRef} onLayout={(e) => { askY.current = e.nativeEvent.layout.y; }}>
    <Card>
      <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
        <Logo size={36} />
        <T w={800} size={17} style={{ flex: 1 }} accessibilityRole="header">{tr("ask.title")}</T>
        <Button small kind="quiet" icon="groups" label={tr("agents.open")} onPress={() => setAgentsOpen(true)} />
      </View>
      <AiNote client={client} />
      <CommandBar onSubmit={askSpidy} busy={desk.runState === "running"} suggestions={withTrip(i18n.list("ask.suggestions"), tripIdea)} onMic={mic} listening={listening}
        disabledNote={online ? undefined : tr("chat.needsConnection")} />
      {desk.reply ? (
        <View testID="answer" style={{ ...t.inner, backgroundColor: t.panel2, borderRadius: t.radiusInner, borderTopStartRadius: 6, padding: 16, gap: 8, borderWidth: 1, borderColor: t.line }}>
          <View style={[styles.row, { gap: 8 }]}>
            <T w={800} size={12} muted label>SPIDY</T>
            <AiTag small />
          </View>
          <View accessibilityLiveRegion="polite"><Reply text={desk.reply} size={16} /></View>
          {answerSources?.length ? <Sources sources={answerSources} /> : null}
        </View>
      ) : desk.runState === "running" ? <Working /> : null}
      {desk.steps.length ? (
        <View style={{ gap: 8 }}>
          <View style={[styles.row, { flexWrap: "wrap" }]}>
            <T w={700} size={12} muted label style={{ flex: 1 }}>{tr("ask.how")}</T>
            <Button small kind="quiet" icon="hub" label={showGraph ? tr("ask.hideAgents") : tr("ask.showAgents")} onPress={() => setShowGraph(!showGraph)} />
          </View>
          {desk.meta ? <T mono size={11} muted>{desk.meta}</T> : null}
          {showGraph ? <WorkflowGraph steps={desk.steps} finished={desk.runState !== "running" && desk.runState !== "waiting"} /> : null}
          <TraceTimeline steps={desk.steps} />
        </View>
      ) : null}
    </Card>
    </View>
  );

  const family = (
    <Card title={tr("family.title")} icon="family-restroom">
      {!desk.loaded ? <Skeleton shape="tiles" count={3} /> : (
        <FamilyWallet
          people={people}
          onPlan={why}
          onPrepare={prepare}
          stateOf={stateOf}
          busy={desk.runState === "running"}
        />
      )}
    </Card>
  );

  // SPIDY caught this: renewals across the family that wait for each other.
  const caught = desk.loaded && people.length ? (
    <Caught people={people} onPrepare={prepare} onWhy={why} stateOf={stateOf} busy={desk.runState === "running"} tight={tight} />
  ) : null;

  const done = desk.done.length ? (
    <Card title={tr("result.section")} icon="task-alt">
      {desk.done.map((a) => (
        <ResultCard key={a.id} action={a} onCalendar={() => openCalendar(a.id)} onCopy={(text) => Clipboard.setStringAsync(text)}
          onWhatsApp={(text) => Linking.openURL(`https://wa.me/?text=${encodeURIComponent(text)}`)}
          onMail={(url) => Linking.openURL(url)} />
      ))}
    </Card>
  ) : null;

  const add = (
    <Card title={tr("scan.title")} icon="document-scanner">
      <T size={14} muted>{tr("scan.body")}</T>
      <ScanPanel client={client} members={people} docTypes={PERSONAL_DOC_TYPES}
        onRun={(id) => { desk.showRun(id); desk.setRunState("done"); }} onSaved={desk.refreshAll} />
    </Card>
  );

  // SPIDY learns (ADR 0049): suggestions from patterns in this person's own records.
  const noticed = home && desk.can("tasks.write") ? (
    <View testID="noticed"><Noticed client={client} hid={home.id} changes={desk.changes} onChanged={desk.refreshAll} /></View>
  ) : null;
  const upNext = home && desk.can("calendar.read") ? <UpNext client={client} hid={home.id} changes={desk.changes} onOpen={() => go("plan")} /> : null;
  // In a household shared with this account (ADR 0033): what the role can do,
  // and a way back to the account's own household.
  const shared = desk.household && !desk.can("household.all_records") ? desk.household : null;
  const joinedCard = shared ? (
    <Card title={tr("household.sharedTitle")} icon="diversity-3">
      <T size={15} style={{ lineHeight: 23 }}>{tr("household.sharedBody", { household: shared.name, role: tr(`household.roleAs.${shared.role === "viewer" ? "viewer" : "adult"}`) })}</T>
      <T size={13} muted>{tr(`household.canDo.${shared.role === "viewer" ? "viewer" : "adult"}`)}</T>
      <View style={styles.wrap}>
        <Button small icon="checklist" label={tr("household.openPlan")} onPress={() => go("plan")} />
        {desk.households.length > 1 ? <Button small kind="ghost" icon="swap-horiz" label={tr("household.switch")} onPress={() => go("more")} /> : null}
      </View>
    </Card>
  ) : null;

  const trust = (
    <View testID="trust" style={[styles.row, { alignItems: "flex-start", paddingHorizontal: 8 }]}>
      <Icon name="shield" size={17} color={t.muted} />
      <T size={13} muted style={{ flex: 1 }}>{tr("home.trust")}</T>
    </View>
  );

  // The short Home (SIMPLE): the week is on Plan, and each person's papers and "Add a document" are on Documents.
  const short = SIMPLE && people.length > 0;
  const three = short && columns;

  return (
    <View style={{ flex: 1 }}>
    <ScrollView ref={scroller} showsVerticalScrollIndicator={!three} style={{ flex: 1, backgroundColor: t.bg }}
      contentContainerStyle={{ padding: wide ? 32 : 16, paddingTop: 16, paddingBottom: wide && !tight ? 32 : 16,
        gap: 16, maxWidth: three ? 1840 : 1240, width: "100%", alignSelf: "center" }}>
      {header}
      {shared ? (
        <View style={{ gap: 16, maxWidth: 720 }}>
          {joinedCard}
          {approvals}
          {upNext}
          {trust}
        </View>
      ) : wide ? (
        <View onLayout={(e) => { columnY.current = e.nativeEvent.layout.y; }} style={{ flexDirection: "row", gap: 16, alignItems: "flex-start" }}>
          <View style={{ flex: short ? 1 : 1.1, gap: 16 }}>
            {brief}
            {ask}
            {fromAsk ? approvals : null}
            {three ? null : short ? readinessCard : caught}
            {short || fromAsk ? null : approvals}
            {three ? null : short ? trust : noticed}
            {short ? null : done}
          </View>
          <View style={{ flex: three ? 1.15 : 1, gap: 16 }}>
            {short ? (
              <>
                {caught}
                {fromAsk ? null : approvals}
                {done}
                {three ? null : noticed}
              </>
            ) : (
              <>
                {readinessCard}
                {upNext}
                {family}
                {add}
                {trust}
              </>
            )}
          </View>
          {three ? <View style={{ flex: 1, gap: 16 }}>{readinessCard}{noticed}{trust}</View> : null}
        </View>
      ) : (
        <>
          {brief}
          {ask}
          {fromAsk ? approvals : null}
          {caught}
          {fromAsk ? null : approvals}
          {noticed}
          {readinessCard}
          {short ? null : upNext}
          {short ? null : family}
          {done}
          {short ? null : add}
          {trust}
        </>
      )}
    </ScrollView>
    {tryOwn && home ? (
      <TryOwn client={client} hid={home.id} desk={desk} docTypes={PERSONAL_DOC_TYPES} onClose={() => setTryOwn(false)}
        onAsk={(question) => { setTryOwn(false); askSpidy(question); scrollToAsk(); }} />
    ) : null}
    {agentsOpen ? <AgentsSheet wide={width >= 700} today={today} onTry={tryAgent} onClose={() => setAgentsOpen(false)} /> : null}
    </View>
  );
}
