# 0006. Endpoint naming: households, `/h/` shorthand and `/me`

- **Status:** Accepted (Phase 0, 10 Dec 2026). Resolves DIS-05.
- **Phase:** 0

## Context

The blueprint writes new endpoints three ways:

- §14.1 and §14.10 write `/api/v1/households/{household_id}/...`.
- §19 writes `/h/{hid}/...`. Its preamble (§19, line 6109) says this is shorthand "to save space" and that §14 is the contract.
- Some routes use `/me/...`, for example `/me/preferences` and `/me/consents`.

The built routes are `/api/v1/compliance/...`, `/api/v1/agent/message`, `/api/v1/actions/...` and `/api/v1/devices`. Until Phase 0, the overview answered with Business keys (`company`, `employees`, `employee`).

## Decision

1. **Household-scoped resources** live under `/api/v1/households/{household_id}/...`, exactly as §14 writes them.
2. **`/h/{hid}` is documentation shorthand only.** It is never a real route, and code and tests never use it.
3. **Resources that belong to the signed-in person**, not to a household, live under `/api/v1/me/...`: profile, preferences, consents, export and delete.
4. **The built routes keep their paths** in Phase 0, so the deployed web app and the phone keep working. Phase 1 adds household-scoped aliases when `tenant_id` and Row-Level Security arrive (§14.10, line 4440). The old paths are retired only after the app has moved to the new ones.
5. **Response keys speak household language now (Phase 0):**

   | Response | Old key | New key |
   |---|---|---|
   | Overview | `company` | `household` |
   | Overview | `employees` | `members` |
   | Each member | `employee` | `name` |
   | Briefing alerts | `employee`, `employee_id` | `member`, `member_id` |
   | Seed | `company_id` | `household_id` |
   | Document save, request and response | `employee_id`, `employee_name` | `member_id`, `member_name` |
   | Renewal pack payload and the tools' `member` argument | `employee` | `member` |

   Table and class names (`companies`, `employees`, `Employee`) are renamed in the Phase 1 schema migration (DIS-01).

## Consequences

- The app and the tests were migrated in the same change. `tests/test_personal_wording.py` fails if a Business key or word comes back in a family-facing string or response.
- Renewal-pack approvals still waiting when this ships carry the old `employee` key. They expire within 10 minutes (TTL 600 s), so no migration is needed.
