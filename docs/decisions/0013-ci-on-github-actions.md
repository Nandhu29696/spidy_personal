# 0013. CI on GitHub Actions, with dependency and secret scans

- **Status:** Withdrawn (user, 12 Dec 2026). Removed on 12 Dec 2026 at the user's request (GitHub Actions billing): the workflow file is deleted and Actions is turned off for the repository. The same checks run locally before each commit (`SPIDY_TEST_REPORT.md`); the file is in git history (commit 90a0786) to bring back. Before that: Accepted (Phase 1, 10 Dec 2026). Phase 1 slice 5. On 10 Dec 2026 the user said "continue with the next slice".
- **Phase:** 1

## Context

Two blueprint items:

- **Roadmap (§24.4):** "GitHub Actions: tests, image build, push, deploy to staging". Its bar: every merge to `main` deploys to staging, and a failing test blocks it.
- **Gate 1 (§25.5), "every merge":** unit, API, tool-permission and isolation suites; dependency and secret scans. CI runs with PostgreSQL and Redis containers and synthetic fixtures (§25).

The repository is on GitHub (`origin`) and had no workflow. The user stays on Render's free plan with `autoDeploy: false` (ADR 0010). There is no staging environment and no container registry.

## Decision

`.github/workflows/ci.yml` runs on every push and pull request, and by hand. It holds only read permission, and needs no secrets beyond the automatic `GITHUB_TOKEN` that gitleaks uses.

| Job | What it runs |
|---|---|
| **Backend (SQLite)** | `ruff check`; `pip-audit -r requirements.txt` (fails on any known vulnerability); `pytest -q`; migrations head, `check`, base, head, `check` |
| **Backend (PostgreSQL 17 service)** | Creates an app role without BYPASSRLS and a non-superuser schema owner (the Neon case). Runs the isolation suite with `SPIDY_REQUIRE_PG_TESTS=1`, so missing database URLs fail the run instead of skipping it. Then the full migration round trip as the non-superuser owner, under forced RLS. |
| **App** | `npm ci`; `npx tsc --noEmit`; `npm audit --omit=dev --audit-level=high` |
| **Secrets** | gitleaks over the whole git history |
| **Traceability** | `docs/scripts/trace_check.py`. It runs only while `SPIDY_PERSONAL_BLUEPRINT.md` is committed. The file is untracked today (an open question for the user), so the job prints a notice and skips. |
| **Image** | Builds the Dockerfile (web export plus API), starts it against a PostgreSQL service with migrations at start-up, then checks `/health`, the web app at `/`, and a 401 Problem Details from the API |

**What is left out.** There is no registry push and no deploy. Deploys stay manual on Render, and there is no staging environment. A Render deploy hook, kept as a repository secret and called after `main` passes, is the small next step once the user wants it. Redis is not in CI because nothing uses it yet (in-memory nonce cache, ADR 0011).

### Dependency updates

The first scan of the pinned backend dependencies found known advisories:

| Package | Was | Advisories | Now |
|---|---|---|---|
| PyJWT (signs the access tokens) | 2.10.1 | 17 | 2.15.1 |
| cryptography | 44.0.2 | 6 | 51.0.1 |
| python-multipart | 0.0.20 | 6 | 0.0.34 |
| starlette (through FastAPI) | 0.41.3 | 7 | starlette 1.10.0 (FastAPI 0.115.6 to 0.166.0) |
| pyOpenSSL (through webauthn) | 25.1.0 | 2 | pyOpenSSL 26.5.1 (webauthn 2.5.2 to 3.0.1; the passkey routes are stubs, so nothing imports it yet) |

After the update, `pip-audit` reports no known vulnerabilities. Every suite passes on the new versions; see the Phase 1 gap report. The only new output is deprecation warnings: Starlette renamed `HTTP_422_UNPROCESSABLE_ENTITY`, and `starlette.testclient` with httpx is deprecated. Neither changes behaviour.

The app's runtime packages have 6 **moderate** advisories, all in Expo's build tooling (`minimatch` through `@expo/fingerprint`). npm's only offered fix downgrades Expo to 52, which would be a breaking change. So the app job fails on high and critical only, and the moderates stay listed in the job log until Expo ships a fix.

## Consequences

- A push to any branch, including the `phase-*` branches, runs all six jobs. A pull request to `main` shows them as checks.
- To make them **block** merges, turn on branch protection for `main` on GitHub (required checks). That is a repository setting the user controls; the workflow cannot set it.
- The workflow has not run on GitHub yet, because nothing has been pushed (the build prompt: push only when the user asks). Each job's commands were run locally first:
  - the clean-checkout test run;
  - the PostgreSQL suite with the guard;
  - the migration round trips;
  - the npm audit and the type check;
  - the web export;
  - the container's start command with the same smoke checks.

  Two things were not run locally: `docker build` (Docker Desktop is not running on this machine) and gitleaks (not installed). A grep of the full history for key patterns, and for committed `.env`, `.db` or key files, found none.
- Not covered yet:
  - Schemathesis contract tests from the OpenAPI document;
  - the live model eval (it needs `GEMINI_API_KEY` and spends quota, so it stays a manual run);
  - Redis, once it is used.
