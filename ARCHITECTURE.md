# SPIDY Personal: architecture

SPIDY Personal is an AI agent for an expat family in the UAE. It keeps every family member's documents in one place and works out which renewal has to happen first. For example: health insurance before the visa, the sponsor's visa before the family's visas, car insurance before car registration. It then prepares a renewal pack of dated reminders and a calendar file. Nothing happens until the person approves the pack on their own device. It is entered in the **Personal AI Agent** category.

Status markers used below: **Built** means it is in this repo and covered by tests. **Planned** means it is not built yet.

## 1. Purpose and category

- **User:** the visa sponsor in a household, usually one parent, who holds the family's documents.
- **Problem:** a family's renewals depend on each other. A dependant's visa can't be renewed until the sponsor's visa is valid. A visa needs valid health insurance and a passport with enough months left. Car registration needs current car insurance. Families find out about these links when something is refused.
- **What the agent does:**
  - It reads documents, from a scan or a form.
  - It plans each person's steps, taking the sponsor link into account.
  - It tells you what is urgent today.
  - It proposes the reminders.
  - It acts only after a signed approval.
- **What it never does:** pay fees, submit applications or send messages.

## 2. System diagram

```
 Web app (Expo / React Native web)   Android app (Expo)   MCP client
            │  device-signed HTTPS              │              │ MCP token, propose-only
            └───────────────┬───────────────────┘              │
                            ▼                                  ▼
                 FastAPI  /api/v1  ─────────────────────►  /mcp (JSON-RPC)
                            │
                 Guardian (rules, no model call) ── refuses pay / submit / mass delete
                            │
                 Agent loop (Gemini function calling, fallback model)
                            │
          ┌─────────────────┼──────────────────┐
       Planner            Reader              Doer
  (household plan,    (document scan)   (proposes the pack)
   sponsor link)
                            │
                 Approval gate: PendingAction (payload hash, TTL, run once)
                            │  person signs "authorize" on a registered device
                 Execution: reminders, .ics calendar
                            │
                 Trace + activity log
```

## 3. Agent design

**Roles.** Each role is code with a fixed job; every turn's trace labels which role did each step.

| Role | What it does | Model? |
|---|---|---|
| Listener | Takes in the request and the short-term memory | no |
| Guardian | Pattern rules refuse payments, submissions and mass deletes before any model call | no |
| Planner | `compliance_overview`, `renewal_plan`: the deterministic household planner | no (the model chooses the call) |
| Reader | Document scan: Gemini vision, then checks in code, and a retake request when needed | yes, then validated by code |
| Doer | `prepare_renewal_pack`, `reminder_create`, `reminder_delete` | no; acts only after approval at level 3 |
| Watcher | Daily briefing for the household | no |

**Tools and risk levels.**

| Tool | Level | Effect |
|---|---|---|
| `datetime_now` | 0 | read only |
| `compliance_overview` | 0 | read only: the whole family |
| `renewal_plan` | 0 | read only: one person ("me" means the user) |
| `reminder_create` | 1 | creates one reminder |
| `prepare_renewal_pack` | 3 | proposal only; runs after a signed approval (TTL 10 min) |
| `reminder_delete` | 3 | proposal only |

**The prompt's contract.**
- Answer only from tool results.
- "Sort out my renewals" means: call `prepare_renewal_pack` with `employee='me'`.
- Explain the sponsor link when it holds someone up.
- Nothing has happened until the person approves.

**Memory.** The last conversation turns are stored per user and fed back as short-term memory.

**Failure handling.** This works the same way as in SPIDY Business:
- a fallback model;
- 429 retries;
- the "Nothing was changed" reply;
- `employee_not_found` returned to the model;
- a cap of 60 AI requests per user per hour.

## 4. Domain model and rules

- **Data:** a household has family members, each with a relationship (self, spouse, child, parent) and an optional sponsor. Each member has documents.
- **Document types (8):** passport, residence visa, Emirates ID, health insurance, driving licence, vehicle insurance, vehicle registration, tenancy contract.
- **Gates** (one document must be renewed before another):
  - health insurance and passport, then the residence visa;
  - the residence visa, then the Emirates ID;
  - vehicle insurance, then vehicle registration.
- **Gate margin:** a gating document must stay valid past the gated step by a margin: 180 days for a passport, 30 days for the others.
- **Sponsor link:** a dependant's visa step is `blocked_by="sponsor:<name>"` while the sponsor's own visa needs renewing.
- **These rules are SPIDY's planning policy, not official rules.** `backend/app/compliance/rules.py` says so, and each note tells the user to check the current requirement.

## 5. Trust layer

This is the same engine as SPIDY Business:
- **Device keys:**
  - **Web:** a WebCrypto P-256 key, non-extractable, stored in IndexedDB.
  - **Android:** an interim `@noble/curves` key in `expo-secure-store`, labelled as **not hardware-backed**. **Planned:** Android Keystore.
- **Signed requests:** single-use nonces, a time window of ±5 min.
- **Approvals:** payload-hash bound, with a TTL; they run once and refuse a changed payload.
- **Guardian:** refuses payment and submission requests before any model call.
- **MCP:** uses a separate token and can only propose.
- **Audit:** the trace and the activity log record every step.

## 6. Data and privacy

- **Stored:**
  - accounts (Argon2id);
  - devices and public keys;
  - the household, family members (name, relationship, sponsor) and document fields;
  - reminders, pending actions and the trace.
- **Images:** scans go to Gemini for reading and are **not stored**.
- **Demo data:** the demo household ("The Haddad family") is **synthetic**: invented names and numbers, labelled as synthetic in the UI and in the data.
- **Gap:** family data is stored in plaintext. **Planned:** field-level envelope encryption. For a family product this matters more than for a business one.

## 7. Deployment

- **Image:** one Docker image (`Dockerfile`). The Expo web export is served at `/` by FastAPI, on the same origin as the API.
- **Startup:** `alembic upgrade head` runs on start.
- **Hosting:** Render free plan (`render.yaml`) plus its own Neon Postgres database, separate from Business.
- **Settings and limits:** the same environment variables and free-plan limits as SPIDY Business: the service sleeps when idle and runs as one process.

## 8. Testing and evidence

- **Automated tests:** `pytest` covers:
  - the household planner (gates, the sponsor link, margins);
  - the Guardian and the reader;
  - the full family flow: plan, proposal, signed approval, execution;
  - the failure paths: tamper, duplicate, rejection, expiry, another user's approval, model failure, MCP propose-only.
  - **60 tests pass.**
- **Live evals:** the scripts are in `backend/scripts/`. **No live family eval has been run yet.** The live results in the pitch come from the shared engine's runs, which are reported in the Business entry. They should not be presented as Personal results until `live_agent_eval.py` has been run with family scenarios.
- **Rule:** every number in the pitch must trace to a results file.

## 9. Built vs planned

| Area | Built | Planned |
|---|---|---|
| Household model, 8 document types, gates, sponsor link | yes | more relationships (domestic worker) |
| Agent loop, Guardian, Planner, Reader, Doer | yes | |
| Signed approvals (hash, TTL, run once) | yes | biometric confirm key on Android |
| Web app (React Native web) | yes | |
| Android app (Expo) | builds from this code; not yet verified on a phone | Keystore-backed key |
| MCP server (propose-only) | yes | |
| Live family eval | no | yes, before the pitch |
| Arabic interface | no | yes |
| Field encryption | no | yes |
| Government or insurer integrations | no; none claimed | |
