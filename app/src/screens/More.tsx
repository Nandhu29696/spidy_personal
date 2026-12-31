// P6 family members (roles, domestic worker, emergency contacts, birthdays),
// household access (invite another account at L4, join with a link; ADR 0024;
// change an account's role or end its access at L4 and open a joined
// household; ADR 0033),
// P2 memory and privacy (consent per purpose, view / add / delete memories,
// forget all at L3, export at L4), and settings. Honest about what is not
// built yet.
import * as Clipboard from "expo-clipboard";
import React, { useEffect, useState } from "react";
import { Linking, Platform, Pressable, View } from "react-native";

import { AgentsCard, AgentsSheet } from "../home/Agents";
import { useI18n } from "../i18n";
import { COMMIT, isPasskeyCancel, passkeysAvailable, SIMPLE } from "../lib";
import type { ConsentState, FamilyMember, HouseholdAccessRow, Invitation, InvitationPreview, Memory, PendingAction, SpidyClient } from "../lib";
import { Avatar, Button, Card, Chip, hoverTitle, Icon, NIGHT_READY, Skeleton, styles, T, Tag, tap, Toggle, useAppearance, useTheme } from "../ui";
import { ConfirmInline, Empty, ErrorLine, Field, Row, Screen, useLoad, useToast, useUndo, useWide } from "./kit";
import { AiUsage } from "./AiUsage";
import { NotificationSettings } from "./NotificationSettings";
import { PersonPopup } from "./Person";
import { PersonalVoice } from "./PersonalVoice";
import { Approvals, Desk } from "./Shell";

const RELATIONSHIPS = ["spouse", "child", "parent", "domestic_worker", "other"];
const PURPOSES = ["memory_long_term", "learning", "cross_border_model_calls", "scan_storage", "calendar_sync", "voice"];
// Purposes whose feature is not built yet: the switch is shown but disabled.
const NOT_BUILT = new Set(["scan_storage", "calendar_sync"]);

function Members({ client, hid, desk, form }: { client: SpidyClient; hid: string; desk: Desk; form: boolean }) {
  const t = useTheme();
  const { t: tr, dateYear, rtl } = useI18n();
  const toast = useToast();
  const members = useLoad(() => client.get<FamilyMember[]>(`/households/${hid}/members`), [client, hid, desk.changes]);
  const [name, setName] = useState("");
  const [relationship, setRelationship] = useState("child");
  const [sponsor, setSponsor] = useState<string | null>(null);
  const [birth, setBirth] = useState("");
  const [phone, setPhone] = useState("");
  const [emergency, setEmergency] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const people = members.data ?? [];

  // L4 (ADR 0032): this only asks; the owner approves above with a passkey.
  const remove = async (m: FamilyMember) => {
    setError(null);
    try {
      await client.send("DELETE", `/households/${hid}/members/${m.id}`);
      await desk.loadActions();
      toast({ text: tr("members.removeAsked", { name: m.full_name }) });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    }
  };

  const add = async () => {
    setBusy(true);
    setError(null);
    try {
      await client.send("POST", `/households/${hid}/members`, {
        full_name: name.trim(), relationship, sponsor_id: sponsor, birth_date: birth || null, phone: phone || null,
        is_emergency_contact: emergency,
      });
      toast({ text: tr("members.added", { name: name.trim() }) });
      setName(""); setBirth(""); setPhone(""); setEmergency(false); setConfirming(false);
      members.reload();
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View testID="members">
    <Card title={tr("members.title")}>
      <ErrorLine text={members.error} />
      {open ? <PersonPopup client={client} hid={hid} desk={desk} id={open} onClose={() => setOpen(null)} /> : null}
      <View>
        {people.map((m) => (
          <View key={m.id} style={[styles.row, { gap: 12, borderTopWidth: 1, borderTopColor: t.line }]}>
          <View style={{ flex: 1 }}>
          <Row first onPress={() => setOpen(m.id)} testId={tr("person.open", { name: m.full_name.split(" ")[0] })}
            lead={<Avatar name={m.full_name} />} title={m.full_name}
            sub={[tr(`members.rel.${m.relationship ?? "other"}`), m.birth_date ? tr("members.born", { date: dateYear(m.birth_date) }) : null,
                  m.phone].filter(Boolean).join(" · ")}
            trail={m.is_emergency_contact ? <Tag label={tr("members.emergency")} color={t.text} icon="emergency" /> : undefined} />
          </View>
                {m.relationship !== "self" ? (
                  <Pressable ref={hoverTitle(tr("members.remove", { name: m.full_name }))} onPress={() => remove(m)} accessibilityRole="button" hitSlop={6} style={tap(19)}
                    accessibilityLabel={tr("members.remove", { name: m.full_name })}>
                    <Icon name="person-remove" size={19} color={t.muted} />
                  </Pressable>
                ) : null}
                {/* The same press as the row; read out once, by the row. */}
                <Pressable onPress={() => setOpen(m.id)} accessible={false} {...({ tabIndex: -1, "aria-hidden": true } as object)} style={tap(20)}>
                  <Icon name={rtl ? "chevron-left" : "chevron-right"} size={20} color={t.muted} />
                </Pressable>
          </View>
        ))}
      </View>
      {form ? <>
      <T w={700} size={12} muted label style={{ marginTop: 8 }}>{tr("members.add")}</T>
      <View style={styles.wrap}>
        <Field label={tr("members.name")} value={name} onChange={setName} placeholder={tr("members.nameHint")} />
        <Field label={tr("members.birth")} value={birth} onChange={setBirth} ltr placeholder="YYYY-MM-DD" />
        <Field label={tr("members.phone")} value={phone} onChange={setPhone} ltr keyboard="phone-pad" placeholder="+971 …" />
      </View>
      <View style={styles.wrap}>
        {RELATIONSHIPS.map((r) => <Chip key={r} label={tr(`members.rel.${r}`)} selected={relationship === r} onPress={() => setRelationship(r)} />)}
      </View>
      <T size={12} muted>{tr("members.sponsorQ")}</T>
      <View style={styles.wrap}>
        <Chip label={tr("members.noSponsor")} selected={!sponsor} onPress={() => setSponsor(null)} />
        {people.map((m) => <Chip key={m.id} label={m.full_name.split(" ")[0]} selected={sponsor === m.id} onPress={() => setSponsor(m.id)} />)}
      </View>
      <View style={[styles.row, { gap: 8 }]}>
        <Toggle value={emergency} onValueChange={setEmergency} accessibilityLabel={tr("members.emergencyQ")} />
        <T size={14} style={{ flex: 1 }}>{tr("members.emergencyQ")}</T>
      </View>
      {confirming ? (
        <ConfirmInline busy={busy} onConfirm={add} onCancel={() => setConfirming(false)} text={tr("members.confirm", { name: name.trim() })} />
      ) : (
        <Button icon="person-add" label={tr("members.addButton")} disabled={!name.trim()} onPress={() => setConfirming(true)} />
      )}
      <T size={12} muted>{tr("members.note")}</T>
      </> : null}
      <ErrorLine text={error} />
    </Card>
    </View>
  );
}

/** The invitation in the web address (`?invite=`), if the app was opened from a link. */
export function inviteFromUrl(): string {
  if (Platform.OS !== "web" || typeof window === "undefined") return "";
  return new URLSearchParams(window.location.search).get("invite") ?? "";
}

/** A pasted link or a bare code, as the token. */
function tokenOf(text: string): string {
  const m = text.match(/[?&]invite=([A-Za-z0-9_-]+)/);
  return (m ? m[1] : text.trim()).replace(/[^A-Za-z0-9_-]/g, "");
}

function inviteLink(token: string): string {
  return Platform.OS === "web" && typeof window !== "undefined" ? `${window.location.origin}/?invite=${token}` : token;
}

/** Owner: invite another account (L4, approved with a passkey) and manage the links (ADR 0024). */
function HouseholdAccess({ client, hid, desk }: { client: SpidyClient; hid: string; desk: Desk }) {
  const t = useTheme();
  const { t: tr, date } = useI18n();
  const toast = useToast();
  const invitations = useLoad(() => client.get<Invitation[]>(`/households/${hid}/invitations`), [client, hid, desk.changes]);
  const members = useLoad(() => client.get<FamilyMember[]>(`/households/${hid}/members`), [client, hid, desk.changes]);
  const [role, setRole] = useState<"adult" | "viewer">("adult");
  const [memberId, setMemberId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const people = (members.data ?? []).filter((m) => m.relationship !== "self");
  const rows = invitations.data ?? [];

  const invite = async () => {
    setBusy(true);
    setError(null);
    try {
      await client.send("POST", `/households/${hid}/invitations`, { role, member_id: memberId });
      await desk.loadActions();
      toast({ text: tr("access.approveAbove") });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };
  const copy = async (token: string) => {
    await Clipboard.setStringAsync(inviteLink(token));
    toast({ text: tr("access.copied") });
  };
  const cancel = async (inv: Invitation) => {
    setError(null);
    try {
      await client.send("DELETE", `/households/${hid}/invitations/${inv.id}`);
      invitations.reload();
      toast({ text: tr("access.cancelled") });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    }
  };
  const statusColor = { pending: t.text, accepted: t.ok, revoked: t.muted, expired: t.expired };

  return (
    <Card title={tr("access.title")}>
      <T size={13} muted>{tr("access.note")}</T>
      <T w={700} size={12} muted label>{tr("access.roleQ")}</T>
      <View style={styles.wrap}>
        {(["adult", "viewer"] as const).map((r) => <Chip key={r} label={tr(`access.role.${r}`)} selected={role === r} onPress={() => setRole(r)} />)}
      </View>
      <T size={12} muted>{tr(`access.roleHint.${role}`)}</T>
      <T w={700} size={12} muted label>{tr("access.whoQ")}</T>
      <View style={styles.wrap}>
        <Chip label={tr("access.nobody")} selected={!memberId} onPress={() => setMemberId(null)} />
        {people.map((m) => <Chip key={m.id} label={m.full_name} selected={memberId === m.id} onPress={() => setMemberId(m.id)} />)}
      </View>
      <Button icon="person-add" label={tr("access.invite")} busy={busy} onPress={invite} />
      <ErrorLine text={error ?? invitations.error} />
      <T w={700} size={12} muted label style={{ marginTop: 4 }}>{tr("access.list")}</T>
      {!invitations.loading && !rows.length ? <T size={13} muted>{tr("access.none")}</T> : null}
      <View>
        {rows.map((inv, k) => (
          <View key={inv.id} style={{ gap: 8, paddingVertical: 8, borderTopWidth: k ? 1 : 0, borderTopColor: t.line }}>
            <View style={[styles.row, { gap: 8 }]}>
              <Icon name={inv.role === "adult" ? "person" : "visibility"} size={19} color={t.muted} />
              <View style={{ flex: 1 }}>
                <T w={700} size={14}>{inv.member ?? tr(`access.role.${inv.role}`)}</T>
                <T size={12} muted>
                  {[tr(`access.role.${inv.role}`),
                    inv.status === "pending" ? tr("access.until", { date: date(inv.expires_at, false) }) : null,
                    inv.accepted_at ? tr("access.acceptedOn", { date: date(inv.accepted_at, false) }) : null]
                    .filter(Boolean).join(" · ")}
                </T>
              </View>
              <Tag label={tr(`access.status.${inv.status}`)} color={statusColor[inv.status]} />
            </View>
            {inv.token ? (
              <>
                <T size={12} muted mono selectable numberOfLines={1} style={{ writingDirection: "ltr" }}>{inviteLink(inv.token)}</T>
                <View style={styles.wrap}>
                  <Button small kind="ghost" icon="content-copy" label={tr("access.copy")} onPress={() => copy(inv.token!)} />
                  <Button small kind="ghost" icon="link-off" label={tr("access.cancel")} onPress={() => cancel(inv)} />
                </View>
              </>
            ) : null}
          </View>
        ))}
      </View>
      <T size={12} muted>{tr("access.limits")}</T>
    </Card>
  );
}

/** Owner: the accounts that can open the household; change a role or end access, both L4 (ADR 0033). */
function PeopleWithAccess({ client, hid, desk }: { client: SpidyClient; hid: string; desk: Desk }) {
  const t = useTheme();
  const { t: tr, date } = useI18n();
  const toast = useToast();
  const rows = useLoad(() => client.get<HouseholdAccessRow[]>(`/households/${hid}/memberships`), [client, hid, desk.changes]);
  const [error, setError] = useState<string | null>(null);
  const ask = async (row: HouseholdAccessRow, role: "adult" | "viewer" | null) => {
    setError(null);
    try {
      const path = `/households/${hid}/memberships/${row.id}`;
      await (role ? client.send("PATCH", path, { role }) : client.send("DELETE", path));
      await desk.loadActions();
      toast({ text: tr("access.changeAsked") });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    }
  };
  const list = rows.data ?? [];
  return (
    <Card title={tr("access.peopleTitle")}>
      <T size={13} muted>{tr("access.peopleNote")}</T>
      <ErrorLine text={rows.error ?? error} />
      <View>
        {list.map((r, k) => {
          const name = r.you ? tr("access.you") : r.member ?? tr(`access.role.${r.role === "viewer" ? "viewer" : "adult"}`);
          const other = r.role === "viewer" ? "adult" : "viewer";
          return (
            <View key={r.id} style={{ gap: 8, paddingVertical: 8, borderTopWidth: k ? 1 : 0, borderTopColor: t.line }}>
              <View style={[styles.row, { gap: 8 }]}>
                <Icon name={r.role === "owner" ? "verified-user" : r.role === "viewer" ? "visibility" : "person"} size={19} color={t.muted} />
                <View style={{ flex: 1 }}>
                  <T w={700} size={14}>{name}</T>
                  <T size={12} muted>{[tr(`access.role.${r.role}`), r.joined_at && !r.you ? tr("access.joinedOn", { date: date(r.joined_at, false) }) : null].filter(Boolean).join(" · ")}</T>
                </View>
              </View>
              {r.changeable ? (
                <View style={styles.wrap}>
                  <Button small kind="ghost" icon="swap-horiz" label={tr(`access.make.${other}`)} onPress={() => ask(r, other)} />
                  <Button small kind="danger" icon="person-off" label={tr("access.end")} onPress={() => ask(r, null)} />
                </View>
              ) : null}
            </View>
          );
        })}
      </View>
    </Card>
  );
}

/** Every household this account can open; one tap opens another (W70; ADR 0033). */
function YourHouseholds({ client, desk }: { client: SpidyClient; desk: Desk }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const list = desk.households;
  if (list.length < 2) return null;
  return (
    <Card title={tr("household.listTitle")}>
      <T size={13} muted>{tr("household.listNote")}</T>
      <View>
        {list.map((h, k) => {
          const open = desk.household?.id === h.id;
          return (
            <Row key={h.id} first={k === 0} lead={<Icon name={h.primary ? "home" : "diversity-3"} size={20} color={open ? t.accent : t.muted} />}
              title={h.name} sub={[tr(`access.role.${h.role === "owner" ? "owner" : h.role === "viewer" ? "viewer" : "adult"}`), h.primary ? tr("household.yours") : null].filter(Boolean).join(" · ")}
              trail={open ? <Tag label={tr("household.openNow")} color={t.accent} />
                : <Button small kind="ghost" icon="login" label={tr("household.open")} onPress={() => client.openHousehold(h.id)} />} />
          );
        })}
      </View>
    </Card>
  );
}

/** Anyone signed in: open an invitation link, see what it grants, and join (ADR 0024). */
function JoinHousehold({ client }: { client: SpidyClient }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const toast = useToast();
  const [code, setCode] = useState(inviteFromUrl);
  const [preview, setPreview] = useState<InvitationPreview | null>(null);
  const [joined, setJoined] = useState<InvitationPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const check = async (text = code) => {
    const token = tokenOf(text);
    if (!token) return;
    setError(null);
    setPreview(null);
    try {
      setPreview(await client.get<InvitationPreview>(`/invitations/${token}`));
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    }
  };
  useEffect(() => {
    if (code) check(code);  // opened from a link: show what it is straight away
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const join = async () => {
    if (!preview) return;
    setBusy(true);
    setError(null);
    try {
      await client.send("POST", `/invitations/${tokenOf(code)}/accept`);
      client.forgetHousehold();
      setJoined(preview);
      setPreview(null);
      setCode("");
      if (Platform.OS === "web" && typeof window !== "undefined" && inviteFromUrl()) {
        window.history.replaceState(null, "", window.location.pathname);
      }
      toast({ text: tr("join.joined", { household: preview.household ?? "" }) });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };
  const ask = preview
    ? tr(preview.member ? "join.confirmAs" : "join.confirm", {
      household: preview.household ?? "", role: tr(`join.role.${preview.role}`), member: preview.member ?? "",
    })
    : "";

  return (
    <Card title={tr("join.title")}>
      <T size={13} muted>{tr("join.note")}</T>
      <Field label={tr("join.field")} value={code} onChange={(v) => { setCode(v); setPreview(null); }} ltr onSubmit={() => check()} />
      {preview ? (
        <>
          {preview.synthetic ? <Tag label={tr("join.synthetic")} color={t.muted} /> : null}
          <ConfirmInline busy={busy} text={ask} onConfirm={join} onCancel={() => setPreview(null)} />
        </>
      ) : (
        <Button small kind="ghost" icon="search" label={tr("join.check")} disabled={!tokenOf(code)} onPress={() => check()} />
      )}
      {joined ? (
        <View style={{ gap: 8 }}>
          <T size={13} color={t.ok}>{tr("join.joined", { household: joined.household ?? "" })}</T>
          <Button small icon="login" label={tr("join.open", { household: joined.household ?? "" })} onPress={() => client.openHousehold(joined.household_id)} />
        </View>
      ) : null}
      <ErrorLine text={error} />
    </Card>
  );
}

/** GET /me/delivery/email (ADR 0054). */
interface EmailDelivery {
  available: boolean;
  mock: boolean;
  address: string | null;
  masked: string | null;
  verified: boolean;
  code_pending: boolean;
  /** Email alerts (ADR 0067): new reminders and approvals waiting, to this verified address. */
  alerts: boolean;
  alerts_per_day: number;
}

/** The person's own address for approved checklists: add it, verify it with a
 * code, or remove it. Hidden when email is off on this server. */
function EmailDeliveryCard({ client }: { client: SpidyClient }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const toast = useToast();
  const state = useLoad(() => client.get<EmailDelivery>("/me/delivery/email"), [client]);
  const [address, setAddress] = useState("");
  const [code, setCode] = useState("");
  /** Mock email sends nothing: the server shows its code here instead (never with a real mailbox). */
  const [mockCode, setMockCode] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const s = state.data;
  if (!s?.available) return null;
  const act = async (call: () => Promise<unknown>, done: string) => {
    setBusy(true);
    setError(null);
    try {
      await call();
      state.reload();
      toast({ text: done });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };
  const typed = address.trim() || s.address || "";
  return (
    <Card title={tr("delivery.title")}
      right={s.verified ? <Tag label={tr("delivery.verified")} color={t.ok} /> : null}>
      <T size={13} muted>{tr("delivery.note")}</T>
      {s.mock ? <T size={12} color={t.muted}>{tr("delivery.mockNote")}</T> : null}
      {s.verified ? (
        <View style={[styles.row, { gap: 12, alignItems: "center", flexWrap: "wrap" }]}>
          <T size={14} style={{ flexGrow: 1, flexShrink: 1, flexBasis: 180 }}>{tr("delivery.sendingTo", { address: s.address ?? "" })}</T>
          <Button small kind="ghost" icon="delete-outline" label={tr("delivery.remove")} busy={busy}
            onPress={() => void act(() => client.send("DELETE", "/me/delivery/email"), tr("delivery.removed"))} />
        </View>
      ) : null}
      {s.verified ? (
        <View style={[styles.row, { gap: 8, alignItems: "center" }]}>
          <View style={{ flex: 1, gap: 2 }}>
            <T size={14} w={600}>{tr("delivery.alertsTitle")}</T>
            <T size={13} muted>{tr("delivery.alertsNote", { n: String(s.alerts_per_day) })}</T>
          </View>
          <Toggle value={s.alerts} disabled={busy} accessibilityLabel={tr("delivery.alertsTitle")}
            onValueChange={(on) => {
              setBusy(true);
              setError(null);
              client.send<EmailDelivery & { sample?: string }>("PUT", "/me/delivery/email/alerts", { on })
                .then((out) => {
                  state.reload();
                  toast({ text: !on ? tr("delivery.alertsTurnedOff")
                    : out.sample === "limited" ? tr("delivery.alertsLimited")
                    : s.mock ? tr("delivery.alertsTurnedOnMock") : tr("delivery.alertsTurnedOn") });
                })
                .catch((e: any) => setError(e?.message ?? tr("plan.failed")))
                .finally(() => setBusy(false));
            }} />
        </View>
      ) : (
        <>
          <Field label={tr("delivery.addressLabel")} value={address || s.address || ""} onChange={setAddress}
            placeholder="name@example.com" ltr testId="delivery-address" />
          <Button small kind={s.code_pending ? "ghost" : "primary"} icon="send" label={s.code_pending ? tr("delivery.resend") : tr("delivery.sendCode")}
            busy={busy} disabled={!typed}
            onPress={() => void act(async () => {
              const sent = await client.send<EmailDelivery & { mock_code?: string }>("PUT", "/me/delivery/email", { address: typed });
              setMockCode(sent.mock_code ?? null);
            }, s.mock ? tr("delivery.mockCodeShown") : tr("delivery.codeSent"))} />
          {s.code_pending && mockCode ? (
            <T size={13} color={t.muted} testID="delivery-mock-code">{tr("delivery.mockCode", { code: mockCode })}</T>
          ) : null}
          {s.code_pending ? (
            <>
              <Field label={tr("delivery.codeLabel")} value={code} onChange={setCode} keyboard="numbers-and-punctuation"
                ltr testId="delivery-code"
                onSubmit={() => void act(() => client.send("POST", "/me/delivery/email/verify", { code: code.trim() }),
                  tr("delivery.done"))} />
              <Button small icon="verified" label={tr("delivery.verify")} busy={busy} disabled={code.trim().length < 6}
                onPress={() => void act(async () => {
                  await client.send("POST", "/me/delivery/email/verify", { code: code.trim() });
                  setCode("");
                  setMockCode(null);
                }, tr("delivery.done"))} />
            </>
          ) : null}
        </>
      )}
      <ErrorLine text={error} />
    </Card>
  );
}

/** GET /me/calendar (ADR 0054, step 2). */
interface CalendarState {
  available: boolean;
  status: "not_connected" | "pending" | "connected" | "needs_reconnect";
  connected: boolean;
  account: string | null;
}

/** The person's own Google Calendar for approved renewal dates: connect in the
 * browser, check, or disconnect. Hidden when Calendar is off on this server. */
function GoogleCalendarCard({ client }: { client: SpidyClient }) {
  const t = useTheme();
  const { t: tr } = useI18n();
  const toast = useToast();
  const state = useLoad(() => client.get<CalendarState>("/me/calendar"), [client]);
  const [busy, setBusy] = useState(false);
  const [opened, setOpened] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const s = state.data;
  if (!s?.available) return null;
  const connect = async () => {
    setBusy(true);
    setError(null);
    try {
      const { url } = await client.send<{ url: string }>("POST", "/me/calendar/google/start");
      await Linking.openURL(url);
      setOpened(true);
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };
  const disconnect = async () => {
    setBusy(true);
    setError(null);
    try {
      await client.send("DELETE", "/me/calendar");
      state.reload();
      toast({ text: tr("calendar.disconnected") });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title={tr("calendar.title")}
      right={s.connected ? <Tag label={tr("calendar.connected")} color={t.ok} /> : null}>
      <T size={13} muted>{tr("calendar.note")}</T>
      {s.status === "needs_reconnect" ? <T size={13} color={t.muted}>{tr("calendar.reconnectNote")}</T> : null}
      {s.connected ? (
        <View style={[styles.row, { gap: 12, alignItems: "center" }]}>
          <T size={14} style={{ flex: 1 }}>{tr("calendar.addingTo", { account: s.account ?? "Google" })}</T>
          <Button small kind="ghost" icon="link-off" label={tr("calendar.disconnect")} busy={busy} onPress={() => void disconnect()} />
        </View>
      ) : (
        <View style={[styles.row, { gap: 8, flexWrap: "wrap" }]}>
          <Button small icon="event" label={s.status === "needs_reconnect" ? tr("calendar.reconnect") : tr("calendar.connect")}
            busy={busy} onPress={() => void connect()} />
          {opened ? <Button small kind="ghost" icon="refresh" label={tr("calendar.check")} onPress={() => state.reload()} /> : null}
        </View>
      )}
      <ErrorLine text={error} />
    </Card>
  );
}

function Privacy({ client, hid, desk, all }: { client: SpidyClient; hid: string; desk: Desk; all: boolean }) {
  const t = useTheme();
  const { t: tr, date } = useI18n();
  const toast = useToast();
  const consents = useLoad(() => client.get<ConsentState[]>("/me/consents"), [client]);
  const memories = useLoad(async () => (desk.can("memory.own") ? client.get<{ enabled: boolean; items: Memory[] }>(`/households/${hid}/memories`) : null),
    [client, hid, desk.changes]);
  const undo = useUndo(client, hid, memories.reload);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const exported = useExport(client, desk, setError);
  const enabled = !!memories.data?.enabled;

  const setConsent = async (purpose: string, granted: boolean) => {
    try {
      await client.send("PUT", `/me/consents/${purpose}`, { granted });
      consents.reload();
      memories.reload();
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    }
  };
  const remember = async () => {
    setError(null);
    try {
      const made = await client.send<Memory>("POST", `/households/${hid}/memories`, { content: text.trim() });
      setText("");
      memories.reload();
      undo(tr("privacy.saved"), { collection: "memories", id: made.id, action: "created" });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    }
  };
  const forget = async (m: Memory) => {
    await client.send("DELETE", `/households/${hid}/memories/${m.id}`);
    memories.reload();
    undo(tr("privacy.forgotOne"), { collection: "memories", id: m.id, action: "deleted" });
  };
  const propose = async (path: string) => {
    setError(null);
    try {
      await client.send("POST", path);
      await desk.loadActions();
      toast({ text: tr("privacy.approveAbove") });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    }
  };

  return (
    <View style={{ gap: 16 }}>
      <Card title={tr("privacy.consents")}>
        <T size={13} muted>{tr("privacy.consentsNote")}</T>
        {PURPOSES.filter((p) => all || !NOT_BUILT.has(p)).map((p) => {
          const c = (consents.data ?? []).find((x) => x.purpose === p);
          const off = NOT_BUILT.has(p);
          return (
            <View key={p} style={[styles.row, { gap: 22, paddingVertical: 13, marginBottom: -12, borderTopWidth: 1, borderTopColor: t.line }]}>
              <View style={{ flex: 1 }}>
                <T w={600} size={15}>{tr(`privacy.purpose.${p}.title`)}</T>
                <T size={13} muted>{tr(`privacy.purpose.${p}.body`)}</T>
                {off ? <T size={12} color={t.muted}>{tr("privacy.notBuilt")}</T> : null}
              </View>
              <Toggle value={!!c?.granted} disabled={off} onValueChange={(v) => setConsent(p, v)} accessibilityLabel={tr(`privacy.purpose.${p}.title`)} />
            </View>
          );
        })}
      </Card>
      {all ? <>
      <EmailDeliveryCard client={client} />
      <GoogleCalendarCard client={client} />
      {!desk.can("memory.own") ? null : <Card title={tr("privacy.memoryTitle")} right={<Tag label={enabled ? tr("privacy.on") : tr("privacy.off")} color={enabled ? t.ok : t.muted} />}>
        <T size={13} muted>{enabled ? tr("privacy.memoryOn") : tr("privacy.memoryOff")}</T>
        {!memories.loading && !(memories.data?.items ?? []).length ? <Empty icon="psychology" text={tr("privacy.noMemories")} /> : null}
        <View>
          {(memories.data?.items ?? []).map((m, k) => (
            <Row key={m.id} first={k === 0} lead={<Icon name="bookmark" size={19} color={t.muted} />} title={m.content}
              sub={`${tr(`privacy.kind.${m.kind}`)} · ${tr(`privacy.source.${m.source}`)} · ${
                m.last_used_at ? tr("privacy.lastUsed", { date: date(m.last_used_at.slice(0, 10), false) }) : tr("privacy.notUsed")}`}
              trail={
                <Pressable ref={hoverTitle(tr("privacy.forget"))} onPress={() => forget(m)} accessibilityRole="button" accessibilityLabel={tr("privacy.forget")} hitSlop={6} style={tap(19)}>
                  <Icon name="close" size={19} color={t.muted} />
                </Pressable>
              } />
          ))}
        </View>
        {enabled ? (
          <>
            <Field label={tr("privacy.rememberLabel")} value={text} onChange={setText} placeholder={tr("privacy.rememberHint")} onSubmit={remember} />
            <Button small icon="bookmark-add" label={tr("privacy.remember")} disabled={!text.trim()} onPress={remember} />
          </>
        ) : null}
        {desk.can("actions.approve") ? (
          <View style={[styles.wrap, { marginTop: 4 }]}>
            <Button small kind="danger" icon="delete-forever" label={tr("privacy.forgetAll")} onPress={() => propose(`/households/${hid}/memories/forget-all`)} />
          </View>
        ) : null}
      </Card>}
      <Card title={tr("privacy.yourData")}>
        <T size={13} muted>{tr("privacy.exportNote")}</T>
        <View style={styles.wrap}>
          <Button small kind="ghost" icon="download" label={tr("privacy.export")} onPress={() => propose("/me/export")} />
          {exported.ready ? <Button small icon="file-download" label={tr("privacy.download")} onPress={exported.download} /> : null}
        </View>
      </Card>
      </> : null}
      <ErrorLine text={error} />
    </View>
  );
}

/** The export approved in the last 15 minutes, if any, and its download (ADR 0017). */
function useExport(client: SpidyClient, desk: Desk, onError: (text: string) => void) {
  const { t: tr } = useI18n();
  const toast = useToast();
  const exports = useLoad(() => client.actions("executed"), [client, desk.changes]);
  const ready = (exports.data ?? []).find((a) => a.tool_id === "data_export") as PendingAction | undefined;
  const download = async () => {
    if (!ready) return;
    try {
      const text = await client.downloadExport(ready.id);
      if (Platform.OS === "web") {
        const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
        Object.assign(document.createElement("a"), { href: url, download: "spidy-export.json" }).click();
        URL.revokeObjectURL(url);
      }
      toast({ text: tr("privacy.downloaded") });
    } catch (e: any) {
      onError(e?.message ?? tr("privacy.exportGone"));
    }
  };
  return { ready, download };
}

/** Delete the account (L4, ADR 0032): export first, then ask; approved above with a
 * passkey. Shown with or without a household. */
function DeleteAccount({ client, desk }: { client: SpidyClient; desk: Desk }) {
  const { t: tr } = useI18n();
  const toast = useToast();
  const [error, setError] = useState<string | null>(null);
  const exported = useExport(client, desk, setError);
  const propose = async (path: string) => {
    setError(null);
    try {
      await client.send("POST", path);
      await desk.loadActions();
      toast({ text: tr("privacy.approveAbove") });
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    }
  };
  return (
    <Card title={tr("privacy.deleteTitle")}>
      <T size={13} muted>{tr("privacy.deleteNote")}</T>
      <View style={styles.wrap}>
        {exported.ready ? <Button small icon="file-download" label={tr("privacy.download")} onPress={exported.download} />
          : <Button small kind="ghost" icon="download" label={tr("privacy.exportFirst")} onPress={() => propose("/me/export")} />}
        <Button small kind="danger" icon="delete-forever" label={tr("privacy.deleteButton")} onPress={() => propose("/me/delete")} />
      </View>
      <ErrorLine text={error} />
    </Card>
  );
}

/** Passkeys on this account (ADR 0016, 0017): sign in without a password, and
 * the check that L4 approvals such as data export need. */
function Passkeys({ client }: { client: SpidyClient }) {
  const t = useTheme();
  const { t: tr, date } = useI18n();
  const toast = useToast();
  const keys = useLoad(() => client.passkeys(), [client]);
  const [name, setName] = useState(tr("passkey.defaultName"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const can = passkeysAvailable();
  const add = async () => {
    setBusy(true);
    setError(null);
    try {
      await client.addPasskey(name.trim() || tr("passkey.defaultName"));
      toast({ text: tr("passkey.added") });
      keys.reload();
    } catch (e: any) {
      setError(isPasskeyCancel(e) ? tr("passkey.cancelled") : e?.code === "passkey_exists" ? tr("passkey.exists") : e?.message ?? tr("plan.failed"));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (id: string) => {
    setError(null);
    try {
      await client.removePasskey(id);
      toast({ text: tr("passkey.removed") });
      keys.reload();
    } catch (e: any) {
      setError(e?.message ?? tr("plan.failed"));
    }
  };
  const list = keys.data ?? [];
  return (
    <Card title={tr("passkey.title")}>
      <T size={13} muted>{tr("passkey.note")}</T>
      <ErrorLine text={keys.error} />
      {!keys.loading && !list.length ? <Empty icon="key-off" text={tr("passkey.none")} /> : null}
      <View>
        {list.map((k, i) => (
          <Row key={k.id} first={i === 0} lead={<Icon name="key" size={19} color={t.muted} />} title={k.name ?? tr("passkey.defaultName")}
            sub={[k.created_at ? tr("passkey.addedOn", { date: date(k.created_at.slice(0, 10)) }) : null,
                  k.last_used_at ? tr("passkey.usedOn", { date: date(k.last_used_at.slice(0, 10)) }) : tr("passkey.neverUsed")].filter(Boolean).join(" · ")}
            trail={
              <Pressable ref={hoverTitle(tr("passkey.remove", { name: k.name ?? "" }))} onPress={() => remove(k.id)} accessibilityRole="button" accessibilityLabel={tr("passkey.remove", { name: k.name ?? "" })} hitSlop={6} style={tap(19)}>
                <Icon name="close" size={19} color={t.muted} />
              </Pressable>
            } />
        ))}
      </View>
      {can ? (
        <>
          <Field label={tr("passkey.nameLabel")} value={name} onChange={setName} />
          <Button small icon="add" label={tr("passkey.add")} busy={busy} onPress={add} />
        </>
      ) : (
        <View style={[styles.row, { alignItems: "flex-start" }]}>
          <Icon name="hourglass-empty" size={16} color={t.muted} />
          <T size={13} muted style={{ flex: 1 }}>{tr("passkey.needBrowser")}</T>
        </View>
      )}
      <ErrorLine text={error} />
    </Card>
  );
}

/** Day or Night, the same choice as the header's icon. */
function AppearanceRow() {
  const t = useTheme();
  const { t: tr } = useI18n();
  const { mode, setMode } = useAppearance();
  if (!NIGHT_READY) return null;
  return (
    <View testID="appearance" style={[styles.row, { flexWrap: "wrap", justifyContent: "space-between", paddingBottom: 14, borderBottomWidth: 1, borderBottomColor: t.line }]}>
      <T w={600} size={14}>{tr("theme.title")}</T>
      <View accessibilityRole="radiogroup" accessibilityLabel={tr("theme.title")}
        style={{ flexDirection: "row", gap: 2, borderWidth: 1, borderColor: t.lineStrong, borderRadius: t.radiusControl, paddingHorizontal: 2, backgroundColor: t.panel }}>
        {(["day", "night"] as const).map((m) => (
          <Pressable key={m} onPress={() => setMode(m)} accessibilityRole="radio" accessibilityLabel={tr(`theme.${m}`)} aria-checked={mode === m}
            style={{ minHeight: 44, minWidth: 44, justifyContent: "center" }}>
            <View style={[styles.row, { gap: 6, height: 38, paddingHorizontal: 11, borderRadius: 6, backgroundColor: mode === m ? t.accentTint : "transparent" }]}>
              <Icon name={m === "day" ? "light-mode" : "dark-mode"} size={18} color={mode === m ? t.accent : t.muted} />
              <T w={600} size={13} color={mode === m ? t.accent : t.muted}>{tr(`theme.${m}`)}</T>
            </View>
          </Pressable>
        ))}
      </View>
    </View>
  );
}

export function MoreScreen({ client, desk, deviceNote, onSignOut, onTryAgent }: {
  client: SpidyClient; desk: Desk; deviceNote?: string; onSignOut: () => void;
  /** Asks an agent's example question on Home (SPIDY's agents, "Try it"). */
  onTryAgent?: (question: string) => void;
}) {
  const t = useTheme();
  const i18n = useI18n();
  const { t: tr } = i18n;
  const { wide } = useWide();
  const hid = desk.overview?.household?.id;
  const [signOutError, setSignOutError] = useState<string | null>(null);
  const [agentsOpen, setAgentsOpen] = useState(false);
  // The demo opens on the main cards; "Show all settings" brings the rest. An invitation link needs its card at once.
  const [all, setAll] = useState(!SIMPLE || !!inviteFromUrl());
  const agents = <AgentsCard onOpen={() => setAgentsOpen(true)} />;
  // The owner's cards (§10.7): members.read, household.invite, roles.manage.
  const members = hid && desk.can("members.read") ? <Members client={client} hid={hid} desk={desk} form={all} /> : null;
  const access = hid ? (
    <>
      {desk.can("household.invite") ? <HouseholdAccess client={client} hid={hid} desk={desk} /> : null}
      {desk.can("roles.manage") ? <PeopleWithAccess client={client} hid={hid} desk={desk} /> : null}
    </>
  ) : null;
  const settings = (
    <>
    <Card title={tr("more.settings")}>
      <AppearanceRow />
      <View style={styles.wrap}>
        <Button small kind="ghost" icon="translate" label={tr("lang.other")} onPress={i18n.toggle} />
        <Button small kind="ghost" icon="logout" label={tr("home.signOut")} onPress={onSignOut} />
        <Button small kind="ghost" icon="devices" label={tr("home.signOutEverywhere")} onPress={async () => {
          setSignOutError(null);
          try {
            await client.logoutAll(tr("account.signedOutEverywhere"));
          } catch (e: any) {
            setSignOutError(e?.message ?? tr("plan.failed"));
          }
        }} />
        {SIMPLE && hid ? <Button small kind="ghost" icon={all ? "expand-less" : "expand-more"} label={tr(all ? "more.lessSettings" : "more.allSettings")} onPress={() => setAll(!all)} /> : null}
      </View>
      <ErrorLine text={signOutError} />
    </Card>
    </>
  );
  const roadmap = (
    <Card title={tr("more.roadmap")}>
      <T size={13} muted>{tr("more.roadmapNote")}</T>
      {["voice", "calendarSync", "push", "scans", "beta"].map((k) => (
        <View key={k} style={[styles.row, { alignItems: "flex-start", marginTop: -4 }]}>
          <T size={14} style={{ width: 10 }}>•</T>
          <T size={14} style={{ flex: 1 }}>{tr(`more.planned.${k}`)}</T>
        </View>
      ))}
    </Card>
  );
  return (
    <Screen title={tr("more.title")} subtitle={tr("more.subtitle")}>
      <Approvals desk={desk} deviceNote={deviceNote} />
      {agentsOpen ? (
        <AgentsSheet wide={wide} today={desk.overview?.today} onClose={() => setAgentsOpen(false)}
          onTry={(q) => { setAgentsOpen(false); onTryAgent?.(q); }} />
      ) : null}
      {/* Wait for the household before choosing a layout: switching layouts would
          remount the cards, and an invitation being joined would be lost. */}
      {!desk.loaded ? <Skeleton shape="cards" count={3} /> : !hid ? (
        <>
          <Empty icon="family-restroom" text={tr("family.empty")} />
          {agents}
          <JoinHousehold client={client} />
          <NotificationSettings client={client} />
          <PersonalVoice client={client} desk={desk} />
          {settings}
          {roadmap}
          <Passkeys client={client} />
          <DeleteAccount client={client} desk={desk} />
        </>
      ) : !all ? (
        wide ? (
          <>
          {agents}
          <View style={{ flexDirection: "row", gap: 16, alignItems: "flex-start" }}>
            <View style={{ flex: 1, gap: 16 }}>{members}{settings}{roadmap}</View>
            <View style={{ flex: 1, gap: 16 }}><Privacy client={client} hid={hid} desk={desk} all={false} /></View>
          </View>
          </>
        ) : (
          <>
            {agents}
            {members}
            <Privacy client={client} hid={hid} desk={desk} all={false} />
            {settings}
            {roadmap}
          </>
        )
      ) : wide ? (
        <>
        {agents}
        <View style={{ flexDirection: "row", gap: 16, alignItems: "flex-start" }}>
          <View style={{ flex: 1, gap: 16 }}>
            <YourHouseholds client={client} desk={desk} />
            {members}
            <NotificationSettings client={client} />
            <PersonalVoice client={client} desk={desk} />
            {settings}
            {roadmap}
            <Passkeys client={client} />
          </View>
          <View style={{ flex: 1, gap: 16 }}>
            {access}
            <JoinHousehold client={client} />
            <Privacy client={client} hid={hid} desk={desk} all />
            <AiUsage client={client} changes={desk.changes} />
            <DeleteAccount client={client} desk={desk} />
          </View>
        </View>
        </>
      ) : (
        <>
          {agents}
          <YourHouseholds client={client} desk={desk} />
          {members}
          {access}
          <JoinHousehold client={client} />
          <Privacy client={client} hid={hid} desk={desk} all />
          <AiUsage client={client} changes={desk.changes} />
          <NotificationSettings client={client} />
          <PersonalVoice client={client} desk={desk} />
          {settings}
          {roadmap}
          <Passkeys client={client} />
          <DeleteAccount client={client} desk={desk} />
        </>
      )}
      <T testID="build" mono size={11} muted style={{ textAlign: "center" }}>{tr("more.build", { id: COMMIT })}</T>
    </Screen>
  );
}
