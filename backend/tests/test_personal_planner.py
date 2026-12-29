"""Personal edition planner: everyday documents, gates inside one person,
and a dependant's visa held behind the sponsor's visa."""

from datetime import date, timedelta

from app.compliance.planner import DocInput, SponsorInfo, plan_for_person

TODAY = date(2026, 12, 9)


def d(doc_type: str, days: int) -> DocInput:
    return DocInput(doc_type, TODAY + timedelta(days=days))


def order(plan):
    return [s.doc_type for s in plan.steps]


def test_health_insurance_is_renewed_before_the_visa():
    plan = plan_for_person("Omar", [d("passport", 900), d("residence_visa", 20), d("emirates_id", 20), d("health_insurance", 25)], TODAY)
    assert order(plan) == ["health_insurance", "residence_visa", "emirates_id"]
    visa = next(s for s in plan.steps if s.doc_type == "residence_visa")
    assert visa.blocked_by == "health_insurance"


def test_car_insurance_gates_registration():
    plan = plan_for_person("Omar", [d("passport", 900), d("residence_visa", 600), d("vehicle_registration", 12), d("vehicle_insurance", 20)], TODAY)
    assert order(plan) == ["vehicle_insurance", "vehicle_registration"]


def test_dependant_visa_waits_for_sponsor():
    omar = plan_for_person("Omar", [d("passport", 900), d("residence_visa", 25), d("emirates_id", 25)], TODAY, is_sponsor=True)
    sponsor_visa = next(x for x in omar.documents if x.doc_type == "residence_visa")
    sara = plan_for_person(
        "Sara", [d("passport", 900), d("residence_visa", 28), d("emirates_id", 28)], TODAY, sponsor=SponsorInfo("Omar", sponsor_visa)
    )
    visa = next(s for s in sara.steps if s.doc_type == "residence_visa")
    assert visa.blocked_by == "sponsor:Omar"
    assert "Omar's residence visa is renewed first" in visa.reason
    assert "depend on this one" in next(s for s in omar.steps if s.doc_type == "residence_visa").reason


def test_dependant_not_blocked_when_sponsor_visa_is_fine():
    ok_visa = plan_for_person("Omar", [d("residence_visa", 700)], TODAY).documents[0]
    sara = plan_for_person("Sara", [d("passport", 900), d("residence_visa", 20)], TODAY, sponsor=SponsorInfo("Omar", ok_visa))
    assert next(s for s in sara.steps if s.doc_type == "residence_visa").blocked_by is None


def test_everything_ok_gives_no_steps():
    plan = plan_for_person("Maria", [d("passport", 900), d("residence_visa", 400), d("emirates_id", 400), d("driving_licence", 300)], TODAY)
    assert plan.steps == [] and plan.severity == "ok"


def test_expired_child_passport_is_expired_severity():
    plan = plan_for_person("Adam", [d("passport", -3)], TODAY)
    assert plan.severity == "expired" and order(plan) == ["passport"]


def test_a_step_lists_everything_it_waits_for():
    """Adam's visa waits for his own expired passport and for his sponsor's
    visa; `blocked_by` keeps one, `after` keeps both (the family chain)."""
    omar = plan_for_person("Omar", [d("passport", 900), d("residence_visa", 26), d("emirates_id", 26)], TODAY, is_sponsor=True)
    sponsor_visa = next(x for x in omar.documents if x.doc_type == "residence_visa")
    adam = plan_for_person(
        "Adam", [d("passport", -3), d("residence_visa", 30), d("emirates_id", 30)], TODAY, sponsor=SponsorInfo("Omar", sponsor_visa)
    )
    visa = next(s for s in adam.steps if s.doc_type == "residence_visa")
    assert visa.after == ["passport", "sponsor:Omar"]
    assert visa.blocked_by == "sponsor:Omar"
    assert "Needs the passport step first." in visa.reason and "Omar's residence visa is renewed first" in visa.reason
    assert next(s for s in adam.steps if s.doc_type == "emirates_id").after == ["residence_visa"]
    assert next(s for s in adam.steps if s.doc_type == "passport").after == []


def test_the_calendar_file_keeps_the_day_in_every_time_zone():
    """Renewal steps are all-day entries: a date with no clock or zone, so a phone in London or Delhi shows
    the same day as Plan (29 Dec 2026)."""
    from app.compliance.ics import build_calendar

    text = build_calendar([(date(2027, 1, 2), "SPIDY: Renew passport", "Check the portal")])
    assert "DTSTART;VALUE=DATE:20270102\r\n" in text and "DTEND;VALUE=DATE:20270103\r\n" in text
    assert "DTSTART:" not in text and "TZID" not in text


def _starts(plan) -> dict[str, int]:
    return {s.doc_type: (date.fromisoformat(s.start_by) - TODAY).days for s in plan.steps}


def test_start_dates_follow_the_order_across_the_demo_family():
    """Every reminder in both packs was dated today, although the visa waits for the passport and the
    sponsor's visa (29 Dec 2026)."""
    omar = plan_for_person("Omar", [d("passport", 1460), d("health_insurance", 12), d("residence_visa", 26),
                                    d("emirates_id", 26)], TODAY, is_sponsor=True)
    assert _starts(omar) == {"health_insurance": 0, "residence_visa": 5, "emirates_id": 10}
    visa = next(x for x in omar.documents if x.doc_type == "residence_visa")
    adam = plan_for_person("Adam", [d("passport", -3), d("residence_visa", 30), d("emirates_id", 30)], TODAY,
                           sponsor=SponsorInfo("Omar", visa, TODAY + timedelta(days=5)))
    assert _starts(adam) == {"passport": 0, "residence_visa": 10, "emirates_id": 15}


def test_a_waiting_step_is_not_planned_past_its_expiry_and_never_before_its_gate():
    plan = plan_for_person("Omar", [d("passport", 900), d("health_insurance", 2), d("residence_visa", 3),
                                    d("emirates_id", -4)], TODAY)
    assert _starts(plan) == {"health_insurance": 0, "residence_visa": 3, "emirates_id": 3}


def test_a_childs_message_goes_to_a_parent_and_an_adults_to_them():
    from app.compliance.service import build_renewal_pack, is_minor, parent_to_write_to
    from app.db.models.compliance import FamilyMember

    def person(name: str, relationship: str, born: date | None = None) -> FamilyMember:
        return FamilyMember(full_name=name, relationship=relationship, birth_date=born)

    omar, lina, adam = person("Omar Haddad", "self"), person("Lina Haddad", "spouse"), person("Adam Haddad", "child")
    assert parent_to_write_to([omar, adam, lina]) is lina and parent_to_write_to([omar, adam]) is omar
    assert is_minor(adam, TODAY) and not is_minor(lina, TODAY)
    assert is_minor(person("Sam", "child", date(2008, 12, 10)), TODAY)  # 18 tomorrow
    assert not is_minor(person("Sam", "child", date(2008, 12, 9)), TODAY)
    plan = plan_for_person("Lina Haddad", [d("passport", 20)], TODAY)
    draft = build_renewal_pack(lina, plan, "Home")["draft_message"]
    assert draft["to"] == "Lina Haddad" and draft["text"].startswith("Hi Lina, your passport renewal can start now.")
