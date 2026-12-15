# SPIDY Personal on a new laptop

Everything needed to run, understand and continue this project on another Windows computer. Follow sections 1
to 5 in order; the rest is reference. Commands are for **PowerShell**.

**The state on 15 December 2026:** the judge demo is live, all code is on `main`, and the app uses invented
(synthetic) data only.

| What | Where |
|---|---|
| Code | https://github.com/Nandhu29696/spidy_personal, branch `main` |
| Live app | https://spidy-personal.sugas-aitech.in |
| Live API | https://api.spidypersonal.sugas-aitech.in/health |
| Submission and video | [SUBMISSION_AND_VIDEO.md](SUBMISSION_AND_VIDEO.md) |

## 1. Copy these from the old laptop first

GitHub doesn't have these. Use a USB drive or another private way. **Never commit, email or chat the files marked secret.**

| File or folder (from `spidy_personal\`) | Why | Secret? |
|---|---|---|
| `backend\.env` | Database, Gemini and sign-in keys | **Yes** |
| `app\.env` | App settings | No |
| `deliverables\` | Entry text, deck, handbook | No |
| `SPIDY_PERSONAL_BLUEPRINT.md`, `SPIDY_PERSONAL_BUILD_PROMPT.md`, `PERSONAL VOICE CLONING.md` | Product plans | Private |
| The two `.xlsx` trackers | Task tracking | Private |
| `docs\*.mp4`, `docs\SPIDY Personal competition submission.docx` | Mentor meeting, earlier entry | Private |
| `C:\Users\<you>\.claude\projects\d--Suga-S-AI-Tech-spidy-personal\memory\` | What Claude Code remembers about this project | Private |

Don't copy `node_modules`, `.venv`, `.expo`, `dist` or `__pycache__`. They are made again below.

**Also keep a safe copy of the server's secrets.** They exist only on the VPS, in
`/opt/spidy/deploy/hostinger/.env`. If its `SPIDY_DATA_KEY` is lost, encrypted values there can't be read again.

## 2. Install the tools

| Tool | Version used | Check |
|---|---|---|
| Git | 2.56 | `git --version` |
| Python | **3.12** (3.12.8) | `python --version` |
| Node.js | **22** (22.14) | `node --version` |
| Google Chrome | any recent | for the browser checks |
| VS Code, with the Claude Code extension | any recent | optional |
| GitHub CLI | 2.93 | `gh --version`, optional |

```powershell
winget install Git.Git Python.Python.3.12 OpenJS.NodeJS.22 GitHub.cli Microsoft.VisualStudioCode
```

Close and reopen PowerShell, then:

```powershell
git config --global core.longpaths true          # some package paths are very long
git config --global user.name  "<your name>"
git config --global user.email "<your GitHub email>"
gh auth login                                    # to push; choose GitHub.com, HTTPS, browser
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned   # lets .venv activate
```

Not needed to run the app: Docker, PostgreSQL 17 (only for the database isolation tests), Kafka, Terraform.

## 3. Get the code

Use the same folder as before if you have a D: drive, so the notes and Claude's memory still match. Any other
folder works too.

```powershell
mkdir "D:\Suga S AI Tech" -Force
cd "D:\Suga S AI Tech"
git clone https://github.com/Nandhu29696/spidy_personal.git
cd spidy_personal
```

Now copy the files from section 1 into the same places.

## 4. Set it up (once)

**Backend**

```powershell
cd "D:\Suga S AI Tech\spidy_personal\backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
alembic current                 # reads the database in backend\.env; should end in "0030 (head)"
```

If `alembic current` shows an older number, run `alembic upgrade head`, then
`python -m scripts.supabase_roles --apply`.

**App**

```powershell
cd "D:\Suga S AI Tech\spidy_personal\app"
npm ci
```

**No `.env` from the old laptop?** Start from the templates:

```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item app\.env.example app\.env
```

In `backend\.env`, set `GEMINI_API_KEY`, a long random `SPIDY_JWT_SECRET`, and the database. For a new Supabase
project, put the owner's session-pooler URL in `SPIDY_DATABASE_URL`, run `alembic upgrade head`, then
`python -m scripts.supabase_roles --apply`, which creates the app's own role and rewrites both URLs. Add
`SPIDY_DEMO_MODE=true` to open with no sign-in.

## 5. Run it (every day)

**Terminal 1, backend**

```powershell
cd "D:\Suga S AI Tech\spidy_personal\backend"
.\.venv\Scripts\Activate.ps1
$env:SPIDY_WORKER_MODE  = "inline"
$env:SPIDY_CORS_ORIGINS = "http://localhost:8081"
uvicorn app.main:app --host 127.0.0.1 --port 8001
```

**Terminal 2, app**

```powershell
cd "D:\Suga S AI Tech\spidy_personal\app"
npm run web
```

| Open | You should see |
|---|---|
| http://127.0.0.1:8001/health | `{"status":"ok","product":"personal"}` |
| http://localhost:8081 | the Haddad family, with no sign-in |

Stop each with `Ctrl+C`. More options (one server for both, Kafka, Android) are in `runapp.txt`.

## 6. When something fails

| You see | Cause and fix |
|---|---|
| Browser error 500 with `metro-runtime` | An old global Expo. Use `npm run web`, never `expo start` by itself. Try `npm run web -- --clear` |
| A change in `app\.env` has no effect | Restart with `npm run web -- --clear` |
| A new backend route answers 404 | The backend doesn't reload by itself. Stop and start it |
| `UndefinedColumnError` or "column … does not exist" | The database is behind: `alembic upgrade head`, then `python -m scripts.supabase_roles --apply` |
| "SQLite is refused", or the wrong database | An old setting in the terminal: `Remove-Item Env:SPIDY_DATABASE_URL` |
| The database doesn't answer | A free Supabase project may be paused. Open its dashboard and resume it |
| A sign-in page appears | `EXPO_PUBLIC_SPIDY_DEMO=1` in `app\.env` and `SPIDY_DEMO_MODE=true` in `backend\.env`, then restart both |
| `this server cannot start as SPIDY_DEPLOYMENT=family` | A production server without its purpose set. For the judge demo: `SPIDY_DEPLOYMENT=judge_demo`. Local work uses `SPIDY_ENVIRONMENT=dev` and isn't affected |
| `Filename too long` in Git | `git config --global core.longpaths true` |

## 7. What SPIDY is, and how it works

SPIDY is an AI family agent for Dubai households. It tracks documents and bills, works out which renewal has to
wait for which, prepares the next step, and stops until a person approves on their own device. It never pays,
submits or sends.

```
 Web / Android app (Expo)
        │  signed requests
        ▼
 FastAPI backend ── Listener → Guardian → Memory → Brain (Gemini) → tools
        │                                                  │
        │                            L2 and above: waits for approval on the device
        ▼
 PostgreSQL, row-level security: each household sees only its own rows
```

- The renewal order comes from **fixed rules in code**, not from the AI model.
- Tools have levels: L0 read, L1 own items, L2 another person's items, L3 consequential, L4 also a passkey.
- An approval is tied to the exact content by a hash, expires, and runs once.

### Project structure

```
app/                 The app: Expo 58, React 19, React Native
  src/app/           entry and layout
  src/screens/       Chat, Vault (documents), Plan, Money, More, Notifications …
  src/home/          Home: "SPIDY caught this", the family, the guided tour
  src/lib/           API client, request signing, passkeys, the chat and approval state (useDesk.ts)
  src/ui/            shared components
  src/i18n/          en.json and ar.json: every text in the app
backend/             The API: FastAPI, SQLAlchemy, Alembic
  app/agent/         the agent loop, memory and record search
  app/tools/         the assistant's tools and their levels
  app/compliance/    renewal rules, planner, Guardian, document reader
  app/actions/       approvals
  app/household/     family, documents, consents, SPIDY learns
  app/auth, devices, security/   accounts, passkeys, device keys, encryption
  app/db/            models and household isolation
  app/demo/          the no-sign-in judge demo
  app/mcp/           access for other AI assistants (read or propose only)
  app/voice/         personal voice, off by default
  app/worker/        daily expiry scan and other jobs
  alembic/versions/  database migrations, 0001 to 0030
  tests/             the test suite
deploy/hostinger/    the VPS setup (judge-demo.sh)
docs/decisions/      53 design decisions (ADRs): why things are the way they are
docs/security/       the data protection audit
webcheck/            browser checks with Chrome and a mock AI model
voice_engine/        the optional self-hosted voice server
infra/, render.yaml  other hosting options
competition/, design/   pitch notes and the design system
```

**Read in this order:** `README.md`, `SPIDY_ARCHITECTURE.md`, `TECHNICAL_DECISIONS.md`, then
`docs/security/data-protection-audit.md`.

### Settings that matter

All names are explained in `backend/.env.example`. Never commit a real `.env`.

| Setting | Meaning |
|---|---|
| `SPIDY_ENVIRONMENT` | `dev` locally, `production` on a server |
| `SPIDY_DEPLOYMENT` | On a server: `judge_demo` (synthetic data) or `family` (real data; refuses to start today) |
| `SPIDY_DATABASE_URL`, `SPIDY_OPS_DATABASE_URL` | the app's limited role, and the owner for migrations |
| `SPIDY_DATA_KEY` | encrypts document numbers and phones. **Lose it and those values are gone** |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | the AI model |
| `SPIDY_DEMO_MODE`, `EXPO_PUBLIC_SPIDY_DEMO` | open with no sign-in |

## 8. Check your work

```powershell
cd backend ; .\.venv\Scripts\Activate.ps1
pytest -q                          # in-memory database; never touches Supabase
ruff check .
cd ..\app ; npx tsc --noEmit       # app type check
cd .. ; backend\.venv\Scripts\python webcheck\run.py    # browser checks; also run "webcheck\run.py demo"
```

Some database tests are skipped unless a local PostgreSQL is set up: see `runapp.txt` and
`docs/decisions/0009-phase-1-tenant-isolation-first.md`. Point them only at a throwaway database on your own
computer; they erase it first.

## 9. Branches and daily Git

`main` holds everything. The older branches (`phase-1-foundation`, `feat/personal-voice-engine`,
`security/post-demo-data-protection`) are already merged into it. `fix/dependabot-vulns` was never merged; leave it.

```powershell
git switch main ; git pull
git switch -c feat/<short-name>          # one branch per piece of work
git add <files> ; git commit -m "…"
git push -u origin feat/<short-name>     # then open a pull request on GitHub
```

**The repository is public.** Before each push, check that no key is in it:

```powershell
git diff origin/main | Select-String -Pattern 'AIza[0-9A-Za-z_-]{20,}|sb_secret_|PRIVATE KEY'
```

No output means nothing matched.

## 10. The live server

SPIDY runs on a Hostinger VPS beside other sites, from `/opt/spidy`, with Docker. Nginx gives it the two
addresses above, and the certificates renew by themselves. Full guide: `deploy/hostinger/README.md`.

**Don't update or restart it until judging is over.** After that, to put new code on it:

```powershell
git switch main ; git pull
git -c core.autocrlf=false archive --format=tar.gz -o spidy-vps.tar.gz HEAD
scp spidy-vps.tar.gz root@<VPS IP>:/root/
ssh root@<VPS IP>
```

```bash
# on the VPS: back up the demo database, then update
cd /opt/spidy/deploy/hostinger && mkdir -p backups
docker compose exec -T db pg_dump -U postgres -Fc spidy_personal > backups/spidy-$(date +%F).dump
tar -xzf /root/spidy-vps.tar.gz -C /opt/spidy
bash judge-demo.sh            # keeps .env, rebuilds, and checks the site
```

To see what it is doing:
`docker compose -f docker-compose.yml -f docker-compose.shared.yml logs --tail 50 app`

## 11. What is done and what comes next

**Done:** documents and the renewal order, device-signed approvals, Arabic and English, SPIDY learns, the guided
tour, the judge demo, access for other assistants, and the first security fixes (lost keys, personal data in logs,
the AI switch, device trust). The live server runs the version from just before those security fixes.

**Next, in order:**

1. **Encrypt family text.** Names, chat, tasks, money and dates are still plain text in the database. The design
   and all decisions are in `docs/decisions/0053-encrypt-family-data.md`; start at step 3 of "Order of work".
   It changes the database, so test it on a copy first.
2. Update the small `css-what` package that GitHub's security page lists.
3. Native review of the Arabic text.
4. Real device checks (Play Integrity), hosting in the UAE, then a closed beta.

**Rules to keep**

- Synthetic data only, until the audit's P0 items are fixed and SPIDY is hosted in the UAE.
- SPIDY never pays, submits or sends. Actions at L2 and above need an approval.
- Never commit `.env` or database files. Don't present unbuilt features as working.
- Personal voice stays off on servers until its safety checks pass.

## 12. Continue with Claude Code

1. Install the Claude Code extension in VS Code, sign in, and open the `spidy_personal` folder.
2. Copy the `memory` folder from section 1 to the same place. Claude finds it by the project's folder path, so it
   matches only if the project is in `D:\Suga S AI Tech\spidy_personal`.
3. Old chats don't move with the code. Start with: *"Read docs/NEW_LAPTOP_SETUP.md and ADR 0053, then continue
   with encrypting family text."*
