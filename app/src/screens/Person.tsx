// One family member on their own: who they are, their documents, what to renew
// next and what is coming up. Read only; opened from More and from Documents.
import React from "react";
import { View } from "react-native";

import { DOC_ICON } from "../home/Family";
import { useI18n } from "../i18n";
import type { CalendarItem, FamilyMember, SpidyClient, VaultDocument } from "../lib";
import { Avatar, Icon, Skeleton, Status, styles, T, useTheme } from "../ui";
import { ErrorLine, Popup, Row, useLoad } from "./kit";
import type { Desk } from "./Shell";

export function PersonPopup({ client, hid, desk, id, onClose }: {
  client: SpidyClient; hid: string; desk: Desk; id: string; onClose: () => void;
}) {
  const t = useTheme();
  const { t: tr, lang, docLabel, when, date, dateYear } = useI18n();
  // Expiry dates can be years away, so they show the year.
  const full = (day: string) => `${date(day)} ${day.slice(0, 4)}`;
  const canRead = desk.can("members.read");
  const members = useLoad(async () => (canRead ? client.get<FamilyMember[]>(`/households/${hid}/members`) : []), [client, hid, canRead, desk.changes]);
  const docs = useLoad(() => client.get<VaultDocument[]>(`/households/${hid}/documents`), [client, hid, desk.changes]);
  const calendar = useLoad(() => client.get<{ items: CalendarItem[] }>(`/households/${hid}/calendar`), [client, hid, desk.changes]);

  const people = desk.overview?.members ?? [];
  const person = people.find((p) => p.id === id);
  const more = members.data?.find((m) => m.id === id);
  const name = person?.name ?? more?.full_name ?? "";
  const sponsorId = person?.sponsor_id ?? more?.sponsor_id;
  const sponsor = sponsorId ? people.find((p) => p.id === sponsorId)?.name : undefined;
  const mine = (docs.data ?? []).filter((d) => d.member_id === id);
  const steps = person?.steps ?? [];
  // Expiry dates are already in the documents above.
  const soon = (calendar.data?.items ?? []).filter((i) => i.type !== "renewal" && i.members.includes(name)).slice(0, 5);
  const about = [
    tr(`members.rel.${person?.relationship ?? more?.relationship ?? "other"}`),
    more?.birth_date ? tr("members.born", { date: dateYear(more.birth_date) }) : null,
    sponsor ? tr("family.sponsoredBy", { name: sponsor.split(" ")[0] }) : null,
  ].filter(Boolean).join(" · ");
  const heading = (text: string) => <T w={700} size={12} muted label style={{ marginTop: 8 }}>{text}</T>;

  return (
    <Popup title={name} icon="person" onClose={onClose}>
      <View style={[styles.row, { gap: 12 }]}>
        <Avatar name={name} size={44} />
        <View style={{ flex: 1, gap: 2 }}>
          <T size={14}>{about}</T>
          {more?.phone ? <T size={13} muted style={{ writingDirection: "ltr" }}>{more.phone}</T> : null}
        </View>
      </View>

      {heading(tr("person.documents", { n: mine.length }))}
      <ErrorLine text={docs.error ?? members.error ?? calendar.error} />
      {docs.loading && !docs.data ? <Skeleton shape="rows" count={3} /> : null}
      {docs.data && !mine.length ? <T size={14} muted>{tr("person.noDocuments")}</T> : null}
      <View>
        {mine.map((d, k) => (
          <Row key={d.id} first={k === 0} lead={<Icon name={DOC_ICON[d.doc_type] ?? "description"} size={20} color={t.muted} />}
            title={docLabel(d.doc_type, d.label)}
            sub={[d.number_last4 ? `•••• ${d.number_last4}` : null, `${tr("vault.expiry")} ${full(d.expiry_date)}`].filter(Boolean).join(" · ")}
            trail={<Status status={d.status === "urgent" ? "expired" : d.status} label={when(d.days_left, true)} />} />
        ))}
      </View>

      {steps.length ? (
        <>
          {heading(tr("person.renewals"))}
          <View>
            {steps.map((s, k) => (
              <Row key={s.doc_type} first={k === 0} lead={<T w={800} size={15} color={t.muted}>{k + 1}</T>}
                title={lang === "en" ? s.action : tr("family.renew", { doc: docLabel(s.doc_type) })}
                sub={tr("family.startBy", { date: date(s.start_by) })} />
            ))}
          </View>
        </>
      ) : null}

      {soon.length ? (
        <>
          {heading(tr("person.comingUp"))}
          <View>
            {soon.map((i, k) => (
              <Row key={i.id} first={k === 0} lead={<Icon name={i.type === "birthday" ? "cake" : "event"} size={20} color={t.muted} />}
                title={i.title} sub={`${date(i.at.slice(0, 10), true)}${i.at.length > 10 ? ` · ${i.at.slice(11, 16)}` : ""}`} />
            ))}
          </View>
        </>
      ) : null}
    </Popup>
  );
}
