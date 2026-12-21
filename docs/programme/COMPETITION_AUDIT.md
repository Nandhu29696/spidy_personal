# SPIDY Personal: competition audit and proposed plan

**Date:** 20 December 2026
**Scope:** Phase 1 of the "Dubai AI Agent Challenge" preparation brief. Audit only. Nothing in the product was changed for this report.
**Code audited:** `main` at `b39600b` (PRs #9 to #15 merged).

## How this was checked

- **Read:** the agent loop, approvals, tool registry, memory, document reader, conversations and live voice code.
- **Run on the public site** (https://spidy-personal.sugas-aitech.in), with short-lived judge demo accounts and the synthetic Haddad family:
  - the brief's primary demo request, twice;
  - approving the proposed pack, then approving it a second time;
  - weather;
  - a general question;
  - a live voice call with two spoken questions;
  - the AI voice reading;
  - mock email;
  - the live voice ticket and socket.
- **Tests:** the backend suite, run on 19 December with the PostgreSQL isolation tests: 455 passed, 1 skipped.
- **Not checked:**
  - a real microphone in a browser;
  - Google Calendar and real email (neither is set up on the server);
  - web research (Google refuses search on the server's key until billing is on);
  - the Android app.

Where this report says "verified", it means seen working on the site or in a test run. "Code says" means read but not run.

## Size of the system

| | Count |
|---|---|
| Backend | 147 Python files, about 19,700 lines |
| API routes | 142 (FastAPI), plus an MCP server that can only propose |
| Database migrations | 34 (PostgreSQL with forced row-level security) |
| Backend tests | 53 files, 417 test functions |
| App | Expo (web and Android): 51 TypeScript files, about 9,200 lines |
| Decision records | 56 ADRs |
| Tools | 26, each with a fixed permission level from L0 to L4 |

## 1. What works today (verified)

| Capability | Evidence |
|---|---|
| **Multi-step agent turn** | Primary demo request on the live site: `compliance_overview`, then `renewal_plan`, then `prepare_renewal_pack`. 1.6 to 2.7 s. |
| **Several tool calls per model step, up to 6 rounds** | `app/agent/service.py:168,364-426`. Calls in one step run one after another. |
| **Approval bound to the exact payload** | The pack became an L3 pending action with a payload hash. Approval with that hash executed it (3 reminders). A second approval gave `409 already_executed`. |
| **Approval checks** | Wrong hash: 409. Expired: 410, after 60 to 600 s per tool. Another user's action: 404. L4 needs a passkey. Tests: `test_api_contract.py:91-93`, `test_compliance.py:140-197`. |
| **Guard before the model** | `check_request` refuses out-of-scope requests before any model call (`service.py:343-348`). |
| **Activity trace** | Every step is an `AgentEvent`, committed as it happens and streamed to the app ("How SPIDY worked it out"). |
| **Grounding check** | Dates, amounts and counts in a reply are checked against tool results and memories, then recorded in the trace (ADR 0037). It measures; it does not block. |
| **General questions** | Typed, by microphone and in a live call: "The capital of Japan is Tokyo." |
| **Weather** | Real Open-Meteo data: "22 °C, clear, no rain" (3.1 s). |
| **Live two-way voice** | Two spoken questions answered aloud on the site, first audio 2.2 to 2.6 s after each. |
| **Natural AI voice for replies** | Works, but Google's free limit refuses it often. It now falls back fast (PR #14, not yet deployed). |
| **Mock email delivery** | The code is shown in the app and verification works. |
| **Memory** | Saved with consent; recalled by keyword and vector ranking; listed, deleted (24 h undo) and forgotten all at once (L3) from Privacy. |
| **Document reader** | Photo of a UAE document (passport, Emirates ID, visa and 5 more) to fields, with quality and confidence checks; the owner confirms before saving. Document numbers are encrypted (AES-256-GCM). |
| **Data isolation** | Forced row-level security per household; PostgreSQL isolation tests run against a throwaway database. |
| **Arabic** | Replies, the interface and live voice work in Arabic. |

## 2. Broken or weak (verified)

1. **The primary demo loses its plan.** When SPIDY reaches a step that needs approval, the turn stops at once. The reply only says "I've prepared a renewal pack for Omar Haddad… Approve it?" It does not show the prioritised plan the user asked for, even when `renewal_plan` ran.
2. **Only one approval per turn.** Two of the three family members need attention, but SPIDY proposed a pack for one person only. Every proposal ends the turn.
3. **The plan step is not reliable.** In the second identical run, SPIDY skipped `renewal_plan`. The same request can take different paths.
4. **No check after acting.** After approval, the result says "3 reminders set". Nothing reads the reminders back to confirm they exist, so there is no "verified" step in the trace.
5. **Reminders and tasks run without approval.** `reminder_create`, `task_create` and `calendar_add` are L1: they run at once and are recorded. The brief's demo expects an approval before creating reminders. Only the pack (L3) asks.
6. **A running task can't be cancelled.** Pending approvals can be cancelled (`POST /actions/{id}/cancel`). A turn that is running can't be stopped.
7. **Failed tools are not retried.** A failed tool's error goes back to the model, which may try again within the 6 rounds. There is no safe automatic retry and no per-tool timeout.
8. **AI voice and web research depend on billing.** On the server's key, Google refuses Search grounding every time and refuses voice often.
9. **The deploy script can remove the website's nginx site.** This happened on 19 December, and the site was restored by hand. Fix the script before the next deploy.

## 3. Missing capabilities

| Brief asks for | Status |
|---|---|
| An explicit execution plan the user can see before running | **Missing.** Planning happens inside the model; the trace shows steps only after they happen. |
| Parallel independent tool calls | **Missing.** Calls run one after another, which is fine at today's speed (under 3 s). |
| Store of ongoing tasks and previous outcomes | **Missing.** Steps (`AgentEvent`) and approvals (`PendingAction.result`) are stored, but nothing joins them into a "task" with a status, and outcomes are not fed back to the agent. |
| Activity view with Planning, Waiting, Running, Completed, Failed, Cancelled | **Partial.** The data exists; the trace shows one run at a time, and approvals have their own statuses. There is no task-level history screen. |
| PDF upload, summaries, Q&A over document content | **Missing.** The reader takes one image (JPEG, PNG or WebP, up to 5 MB). The image is never stored, so only the confirmed fields can be asked about. |
| Light-first design | **Different by decision.** SPIDY Personal is dark-first. A light theme would be a new design decision, not a fix. |
| 3D orb | **Designed, not built.** The prototype canvas was deleted; the files are kept locally. |

## 4. Security findings

**Strengths (code says, most with tests):**
- Every action request is signed by a registered device, with single-use nonces.
- Approvals are bound to the payload hash.
- L4 actions need a passkey.
- Forced row-level security covers family data.
- Document and phone numbers are encrypted per household.
- Card numbers are masked before logs, storage and the model.
- An AI consent switch exists.
- AI use is limited per hour, and an allowance caps it per month.
- The Gemini key stays on the server: live voice relays audio through SPIDY with a one-use ticket and an Origin check (ADR 0056).
- MCP can only propose actions.

**Findings, most serious first:**

| # | Finding | Severity | Status |
|---|---|---|---|
| S1 | **Two simultaneous approvals could both run.** `authorize_action` reads the action, then writes `executing` with no lock or conditional update (`app/actions/service.py:18-30,79`). Sequential double approvals are refused and tested; simultaneous ones are not tested. | High (duplicate actions) | Code says. Prove with a PostgreSQL test, then fix with a conditional `UPDATE … WHERE status='pending'`. |
| S2 | **L3 approval proves the device, not a fresh biometric check.** This is written down as a known gap in `actions/service.py:41-47`. L4 already uses a passkey. | Medium | Known, documented. |
| S3 | **Memory rows are protected per household only** in the database (`0004_row_level_security.py:45`). Keeping one member's memories from another relies on app code. Memory embeddings check the owner too. | Medium | Code says. |
| S4 | **Only card numbers are filtered in code.** Passport, Emirates ID, IBAN and health details are kept out of memory by the system prompt only. | Medium | Code says. |
| S5 | **A deleted memory stays until forget-all or account deletion.** Single deletes are soft deletes with a 24 h undo, and no job erases them after the undo window. | Medium (privacy promise) | Code says. |
| S6 | **Document photos, including the passport number, go to Gemini** for reading, guarded by the AI consent. Expected for the feature, but it should be stated plainly to judges. | Low (disclosed) | By design. |
| S7 | **Public demo cost exposure.** Any visitor can start a demo account and paid AI and live calls, capped by the demo limits and the allowance. | Low | By design. Watch Google spend once billing is on. |

**From the authentication, rate-limit, configuration and test review** (findings S8 to S10 and S12 were checked in code; the others are code says):

| # | Finding | Severity | Status |
|---|---|---|---|
| S8 | **Login, signup, refresh and Google sign-in have no rate limit** (`auth/router.py`), so passwords can be guessed without limit. A login for an unknown email also skips the password hash, so response time shows whether an account exists. On the judge server, new signups are closed. | High | Checked in code. |
| S9 | **The server trusts every proxy's `X-Forwarded-For`** (`Dockerfile`: `--forwarded-allow-ips='*'`), and the demo-start limit counts by that address. The judge site's nginx block replaces the header with the real address, so it is safe there. The hand-written `api.spidypersonal…` site must be checked. Fix: trust only `127.0.0.1`. | High if the header can be faked | Checked in code; VPS file not checked. |
| S10 | **A tool that raises an error crashes the agent turn.** `ToolRegistry.invoke` and the agent loop don't catch handler exceptions, and tool arguments are not checked against each tool's `input_schema` (handlers check their own). | Medium | Checked in code. |
| S11 | **Refresh tokens:** a reused refresh token gets a 401, but the rest of its chain isn't revoked. Two refreshes at the same moment can both succeed. | Medium | Code says. |
| S12 | **MCP tokens survive "sign out everywhere"** until they expire (24 h): the MCP context skips the session-end check. | Medium | Code says. |
| S13 | **Prompt injection:** the guard checks only the user's own words. Memories are quoted as data with an instruction to ignore commands in them. Search results and document fields are not marked that way. The real protection is that every action at L2 or above needs approval. | Medium | Code says. |
| S14 | **Hardening:** no CSP or X-Frame-Options; `/docs` and `/openapi.json` open in production; the web refresh token sits in `localStorage`; the web device key is labelled "hardware backed" though it isn't; signatures don't cover the query string; only 16 of 59 request models refuse unknown fields. | Low to medium | Code says. |
| S15 | **Request limits fail open:** if Redis is down, requests aren't limited. | Low | Code says. |

**Also confirmed as strengths:**
- **Passwords and tokens:** Argon2id passwords; 15-minute access tokens; hashed, rotated refresh tokens.
- **Request signing:** P-256 device signatures with a 300 s window, and a nonce store that fails closed.
- **Row-level security:** forced on 46 of 49 tables; the 3 without it are fixed reference tables of roles and permissions.
- **Secrets:** no secret in the app bundle (only `EXPO_PUBLIC_SPIDY_API_URL` and `EXPO_PUBLIC_SPIDY_DEMO`).
- **Containers:** they run as a non-root user.

## 5. Test coverage against the brief

| Area | Tested? |
|---|---|
| Authentication, sessions, devices, passkeys, Google sign-in | Yes |
| User data isolation | Yes. 27 PostgreSQL tests run only when a test database is configured; they passed on 19 Dec. |
| Conversation persistence | Yes |
| Memory retrieval | Yes (`test_memory_recall`, `test_rag`) |
| Multi-step agent execution | Partly (`test_compliance.py:107`) |
| Several tool calls in one turn | One case (`test_compliance.py:113-116`) |
| Tool input validation | **No** |
| Approval authorization, tampering, expiry | Yes |
| Duplicate execution | One after another only; **no test of simultaneous approvals** |
| Tool failure and retry | Model failure only; **no test of a tool that raises an error** |
| Task cancellation | Pending approvals only; a running turn can't be stopped |
| Audit trail | Partly, through the trace tests |
| Document upload and extraction | Yes (`test_compliance.py:289`) |
| API error handling | Yes |
| The 6-round limit | **No** |
| The Expo app | **No tests**: only a type check |

## 6. Performance

| Path | Measured on the site |
|---|---|
| Chat turn with 2 to 3 tools | 1.6 to 2.7 s |
| Weather question | 2.5 to 3.1 s |
| Approval execution | 0.1 s |
| Live voice, first audio after a question | 2.2 to 2.6 s |
| AI voice reading | 3 to 4 s when Google accepts it; refused often on the free key |

No bottleneck limits the demo. The risks are Google's free-tier limits, not SPIDY's own speed.

## 7. Competition readiness (my judgement, not a measurement)

| Area | Score / 10 | Why |
|---|---|---|
| Real AI integration | 8 | Gemini tools, live voice, weather and voice work live. Research is blocked by billing. |
| Approval and security | 7 | Payload-bound approvals, device signing, RLS, encryption. S1, S8 and S9 hold it back. |
| Agent execution | 6 | Multi-round and multi-tool, but the plan is lost at approval, one proposal per turn, no verification or cancel. |
| Memory | 7 | Consented, ranked and deletable. Isolation and sensitive-data gaps. |
| Transparency and activity | 7 | Live trace and grounding check. No task-level history. |
| Document intelligence | 4 | Good photo reader for 8 UAE document types. No PDF, summary or content Q&A. |
| Demo reliability | 6 | The main flow works, but its path varies, and the deploy script and Google limits are risks. |
| **Overall** | **6.5** | Strong, honest foundations. The gap to an outstanding demo is in how the agent finishes a multi-step task, not in the basics. |

## 8. Proposed implementation plan (first version; superseded by section 10)

Each item is small enough for one pull request with its own tests.

### P0: agent execution reliability, approval security, real AI

| # | Change | Fixes | Size |
|---|---|---|---|
| 1 | **Atomic approval claim**: a conditional update, plus a PostgreSQL test with two simultaneous approvals | S1 | S |
| 2 | **Keep working after a proposal**: let the turn finish its read-only steps, allow several proposals in one turn (one pack per person, or one family pack), and reply with the plan plus the waiting approvals | Broken 1 and 2 | M |
| 3 | **Verify after acting**: after an approved action, read back what it created (reminders, events) and add a "verified" step to the trace and the reply | Broken 4 | S |
| 4 | **A steadier plan for multi-step requests**: a prompt rule plus a checklist test with a scripted model, and a small live evaluation script for the 5 demo requests | Broken 3 | S |
| 5 | **Cancel a running turn**: stop between rounds, with a Stop button in chat | Broken 6 | M |
| 6 | **Limits, errors and retries**: catch tool errors and pass them back to the model (S10); check tool arguments against their schema; rounds and timeouts as settings; a per-tool timeout; one retry for read-only tools on short-lived errors | Broken 7, S10 | S |
| 6b | **Sign-in abuse**: rate-limit login, signup and refresh by address and by account, with even timing for unknown emails (S8); trust only the local proxy's address (S9) | S8, S9 | S |
| 7 | **Fix the deploy script** so it can't remove the nginx site, then deploy PRs #14 and #15 | Broken 9 | S |

### P1: memory, tool registry, activity history

| # | Change | Size |
|---|---|---|
| 8a | Sessions: revoke the refresh chain on reuse and lock rotation (S11); apply session-end checks to MCP (S12); mark search results and document fields as untrusted data in prompts (S13) | M |
| 8 | Memory: owner check in row-level security (S3), purge job after the undo window (S5), code filters for passport, Emirates ID and IBAN (S4), and no "newest" fill when nothing matches | M |
| 9 | Task history: an API and screen that group runs into tasks with Planning, Waiting for approval, Running, Completed, Failed and Cancelled statuses, from data already stored | M |
| 10 | Decide whether reminders created by the agent should ask first (L1 to L2) for the demo flow | S (decision) |

### P2: documents and demo workflows

| # | Change | Size |
|---|---|---|
| 11 | PDF upload (first pages) through the same reader, with size and page limits | M |
| 12 | Demo workflows: a research summary report (needs billing) and "organise tasks by deadline" | M |

### P3: interface and presentation

| # | Change | Size |
|---|---|---|
| 12b | Hardening: CSP and frame headers, `/docs` off in production, query string in signatures, strict request models (S14) | S |
| 13 | A task history screen and a clearer approval sheet (the 3D orb is dropped: the 20 Dec brief rules out new 3D interfaces) | M |
| 14 | Updated deck and 3-minute demo script built on the P0 flow | S |

## 9. Decisions needed from you

1. **Billing** on the Gemini key, with a spending limit. Web research and steady AI voice depend on it.
2. **Theme:** keep dark-first, as now, or add a light theme as the brief asks?
3. **Reminders in the demo:** should SPIDY ask before creating reminders (item 10)?
4. **Order:** start P0 items 1 to 3 now?
5. **For item 7:** the output of `grep -nE "include" /etc/nginx/nginx.conf` from the VPS.

## 10. Baseline and prioritised issue list (20 Dec 2026, "competition perfection" brief)

### Baseline (Stage B), on main at `b39600b` before any change

| Check | Result |
|---|---|
| Backend tests, with the PostgreSQL isolation tests | 455 passed, 1 skipped, 0 failed |
| Backend lint (ruff) | No errors |
| App type check (`tsc --noEmit`) | No errors |
| App tests | None exist (only the type check) |
| Web production build (`expo export`) | Not run: stopped at the user's request |
| Database migrations | One head, `0034` |
| Security warnings | 3 moderate Dependabot alerts for `css-what` in the app's dependencies (fixed in 8.1.0) |

### Issue list (Stage C)

Priorities follow the brief: P0 security, data integrity and critical function; P1 agent reliability; P2 UX,
responsive layout and accessibility; P3 performance, maintenance and presentation.

| ID | P | File or module | Problem | Impact | Fix | Tests | Regression risk | Status |
|---|---|---|---|---|---|---|---|---|
| S1 | P0 | `app/actions/service.py` | Two simultaneous approvals could both run the action | A payment-like action could happen twice | Conditional `UPDATE … WHERE status='pending'`; 409 for the loser | PostgreSQL test forcing both approvals to read "pending" first (fails on the old code) | Low | **Done, tested** (PR #16, ADR 0057) |
| B1 | P0 | `app/agent/service.py` | The turn stopped at the first proposal; the plan was lost | The main demo showed one pack and no plan | Turn continues; code-written waiting list | `test_agent_plan.py` | Medium (every turn with an approval changes) | **Done, tested** (PR #16) |
| B2 | P0 | `app/agent/service.py`, app chat | Only one approval per turn | A family request covered one person | Up to 5 approvals per turn; `pending_actions` in the API; the app opens each | `test_agent_plan.py` | Medium | **Done, tested** (PR #16); not yet seen on screen |
| B9 | P0 | `deploy/hostinger/judge-demo.sh` | The script removed the website's nginx site on 19 Dec | Website down after a deploy | Only add or replace SPIDY's own site file, back it up first, `nginx -t`, restore on failure | Script dry run on the VPS | Medium | **Blocked:** needs the VPS's `nginx.conf` include lines |
| S8 | P0 | `app/auth/router.py` | No rate limit on login, signup, refresh, Google sign-in; unknown emails answer faster | Password guessing; account discovery | Limits by address and by account; a dummy hash for unknown emails | Limit and timing tests | Low | **Done, tested** (branch `feat/signin-protection`, ADR 0059) |
| S9 | P0 | `backend/Dockerfile` | Trusts any proxy's `X-Forwarded-For` | The demo-start limit could be bypassed on a hand-written proxy | Trust only `127.0.0.1` | Header test | Low (the judge site's nginx sets the header) | **Done, tested** (ADR 0059); takes effect at the next deploy |
| S3 | P0 | migration, `app/household` memory | Memory RLS is per household, not per owner | Another family member could read private memories if app code slipped | Owner check in the RLS policy | PostgreSQL test with two members of one household | Medium (RLS) | **Done, tested** (branch `feat/memory-protection`, ADR 0060, migration 0035) |
| S4 | P0 | memory save path | Only card numbers are filtered in code | Passport, Emirates ID, IBAN or health details could be stored | Code filters before saving and before embedding | Unit and API tests | Low | **Done, tested** (ADR 0060); the refusal text is English only |
| S5 | P0 | memory, worker | Deleted memories are never purged after the 24 h undo | The privacy promise isn't kept | Purge job after the undo window, embeddings included | Purge test | Low | **Done, tested** (ADR 0060); runs daily at 04:15 Dubai |
| B4 | P1 | `app/actions` | No read-back after acting | "Done" was only the tool's word | Read back reminders and tasks; verified, unverified or not checked | `test_agent_plan.py` | Low | **Done, tested** (PR #16); other actions say "not checked" |
| S10, B7 | P1 | `app/agent/service.py` | A crashing tool ended the turn; no timeout; no retry | One failure lost the whole reply | Catch and report; 20 s limit and one retry for reads; writes never retried | `test_agent_reliability.py` | Medium | **Done, tested** (branch `feat/agent-reliability`, ADR 0058) |
| B6 | P1 | agent router, app chat | A running turn couldn't be stopped | No way out of a long or wrong request | Stop endpoint and button; stop before the next step | `test_agent_reliability.py` | Low | **Done, tested** (backend); button type-checked, not seen on screen |
| B3 | P1 | agent prompt, tests | The same request could take different paths; repeated reads | An unsteady demo | Reuse identical reads; scripted workflow tests; a live check of the 5 demo requests | Scripted tests done; live check not yet | Low | **Partly done** |
| S11, S12, S13 | P1 | auth, MCP, prompts | Refresh reuse, MCP sessions, untrusted search text | Session and injection hardening | As in section 8, item 8a | Auth and MCP tests | Medium | Not started |
| U1 | P2 | approval sheet | Needs the affected person, dates, level, consequence and expiry in one place | Approvals are the core trust moment | Improve the existing sheet; guard against double taps | Type check; screen check | Low | **Done, type-checked** (branch `feat/approval-sheet`): one "Before you approve" panel (who, what approving does, level, expiry), plain lines for every action and no raw JSON, the pack's email and Google Calendar shown, one decision per card; seen on screen at 360 px with a real "Forget everything" approval (21 Dec, local copy); other actions and the renewal pack's email and calendar lines not yet seen |
| U2 | P2 | activity screen | Steps aren't grouped into runs with statuses | Hard to follow what SPIDY did | Group stored events by run; show waiting, completed, failed, cancelled and verified | Type check; screen check | Low | **Done, type-checked** (branch `feat/activity-runs`): "What SPIDY did" in Notifications lists recent requests with one of 11 statuses, approval runs folded in; the grouping was run against sample events for every status; not yet seen on screen |
| U3 | P2 | all screens | Responsive layout and accessibility not reviewed at phone and tablet widths | Judges may use a phone | Check at 360, 768 and 1280 px; fix overflow, touch targets and labels | Screen check | Low | **Done, screen-checked** (branch `feat/responsive`): all 6 tabs and Notifications at 360, 768 and 1280 px, plus Arabic at 360, in headless Edge on a local copy with demo data. No sideways overflow or unlabeled controls; every control now 44 px or more; fixed the clipped 360 px header, squashed demo notice, "Docume…" tab, empty space on Plan, and on/off and selected states the web never announced. Real phones and screen readers not tried |
| D1 | P3 | `app/package-lock.json` | `css-what` alerts | Security warnings on the repository | Update the dependency | Type check, web build | Low | Not started |
| D2 | P3 | presentation | The deck and demo script predate these changes | The demo story should show plan, approval, execute, verify | Update the deck and the 3-minute script | Rehearsal | None | Not started |

