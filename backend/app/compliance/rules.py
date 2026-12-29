"""Planning rules for the three demo document types.

IMPORTANT — what these numbers are: SPIDY's *planning policy* (how early to
start, which document gates which), not official government rules. Each rule
says where to verify it. Nothing here claims official access or integration
with any UAE authority; `verified=False` means no one on the team has checked
the current official requirement for this build yet.
"""

import dataclasses

# Identity documents (what the Reader extracts from photos).
DOC_TYPES = ("passport", "residence_visa", "emirates_id")

# Household documents: the identity set plus everyday-life renewals.
PERSONAL_DOC_TYPES = (
    *DOC_TYPES,
    "health_insurance",
    "driving_licence",
    "vehicle_insurance",
    "vehicle_registration",
    "tenancy_contract",
)

DOC_LABELS = {
    "passport": "passport",
    "residence_visa": "residence visa",
    "emirates_id": "Emirates ID",
    "health_insurance": "health insurance",
    "driving_licence": "driving licence",
    "vehicle_insurance": "car insurance",
    "vehicle_registration": "car registration",
    "tenancy_contract": "tenancy contract",
}

OFFICIAL_PORTALS = {
    "icp": "https://icp.gov.ae",
    "gdrfa_dubai": "https://gdrfad.gov.ae",
    "uae_gov": "https://u.ae",
    "rta": "https://www.rta.ae",
    "dha": "https://www.dha.gov.ae",
    "dubai_land": "https://dubailand.gov.ae",
}


@dataclasses.dataclass(frozen=True)
class DocRule:
    doc_type: str
    # Start the renewal this many days before expiry (SPIDY policy).
    lead_days: int
    # Within this many days of expiry (or after it) the item is "urgent".
    urgent_days: int
    note: str
    verify_at: tuple[str, ...]
    verified: bool = False


RULES: dict[str, DocRule] = {
    "passport": DocRule(
        doc_type="passport",
        lead_days=180,
        urgent_days=60,
        note=(
            "Passports are renewed through the holder's own embassy, which can take weeks. "
            "Visa processes commonly expect several months of passport validity, so SPIDY "
            "starts early. Check the current requirement before relying on this."
        ),
        verify_at=(OFFICIAL_PORTALS["icp"], OFFICIAL_PORTALS["gdrfa_dubai"]),
    ),
    "residence_visa": DocRule(
        doc_type="residence_visa",
        lead_days=30,
        urgent_days=14,
        note=(
            "Residence renewals usually need a valid passport, medical fitness and Emirates ID "
            "steps. Overstaying can lead to fines; check the official portal for current terms."
        ),
        verify_at=(OFFICIAL_PORTALS["gdrfa_dubai"], OFFICIAL_PORTALS["icp"]),
    ),
    "emirates_id": DocRule(
        doc_type="emirates_id",
        lead_days=30,
        urgent_days=14,
        note=(
            "For residents the Emirates ID is renewed alongside the residence visa, so SPIDY "
            "plans it after the visa step. Check ICP for the current process."
        ),
        verify_at=(OFFICIAL_PORTALS["icp"],),
    ),
}

# Personal-edition documents. Same status: SPIDY planning policy, unverified.
RULES.update({
    "health_insurance": DocRule(
        doc_type="health_insurance",
        lead_days=30,
        urgent_days=10,
        note=(
            "Residence renewals in several emirates expect valid health insurance, so SPIDY renews "
            "the policy before the visa step. Check the current requirement for your emirate."
        ),
        verify_at=(OFFICIAL_PORTALS["dha"], OFFICIAL_PORTALS["uae_gov"]),
    ),
    "driving_licence": DocRule(
        doc_type="driving_licence",
        lead_days=30,
        urgent_days=7,
        note="Licence renewal steps (eye test, fees) vary by emirate; check the licensing authority.",
        verify_at=(OFFICIAL_PORTALS["rta"],),
    ),
    "vehicle_insurance": DocRule(
        doc_type="vehicle_insurance",
        lead_days=21,
        urgent_days=7,
        note=(
            "Vehicle registration renewal normally needs valid insurance, so SPIDY renews the "
            "insurance first. Check the licensing authority for current terms."
        ),
        verify_at=(OFFICIAL_PORTALS["rta"],),
    ),
    "vehicle_registration": DocRule(
        doc_type="vehicle_registration",
        lead_days=30,
        urgent_days=7,
        note="Registration renewal may need an inspection and settled fines; check the licensing authority.",
        verify_at=(OFFICIAL_PORTALS["rta"],),
    ),
    "tenancy_contract": DocRule(
        doc_type="tenancy_contract",
        lead_days=90,
        urgent_days=30,
        note=(
            "Landlords and tenants usually agree renewals or notice well before the end date; check "
            "your contract and the land department's rules for notice periods."
        ),
        verify_at=(OFFICIAL_PORTALS["dubai_land"],),
    ),
})

# Within one person: which document must be in order before another can be
# renewed (SPIDY planning policy).
GATES = {
    "residence_visa": ("passport", "health_insurance"),
    "emirates_id": ("residence_visa",),
    "vehicle_registration": ("vehicle_insurance",),
}

# Minimum passport validity SPIDY wants before planning a visa renewal
# (planning policy, see the passport note above).
MIN_PASSPORT_DAYS_FOR_VISA = 180

# A step that waits for another is planned to start this many days after it
# (SPIDY planning policy), so the dates follow the order. Processing times vary:
# the owner starts it sooner or later, once the step before it is done.
STEP_GAP_DAYS = 5

# Order in which renewals happen when several are due together: the passport
# gates the visa, and the Emirates ID follows the visa.
RENEWAL_ORDER = ("passport", "residence_visa", "emirates_id")

# Personal edition: gate documents come before the documents they gate.
PERSONAL_RENEWAL_ORDER = (
    "passport", "health_insurance", "residence_visa", "emirates_id",
    "vehicle_insurance", "vehicle_registration", "driving_licence", "tenancy_contract",
)
