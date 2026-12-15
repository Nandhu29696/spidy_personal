# Runbook: back up, check and rotate SPIDY_DATA_KEY

This runbook is for whoever runs the SPIDY Personal deployment (Render and Neon today). The design is in ADR 0026.

`SPIDY_DATA_KEY` protects every encrypted document number and phone. **If it is lost, those values are gone**; nothing can recover them. Read section 1 before anything else.

All commands run from `backend/`, with the backend's virtual environment active:

```powershell
cd backend ; .\.venv\Scripts\Activate.ps1
function Read-Secret($prompt) {   # like Read-Host, but nothing shows on screen
  $s = Read-Host $prompt -AsSecureString
  [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
}
```

Use a PowerShell window opened for this task only, and close it when done: the values live only in that window's environment.

The tool never prints a key, a data key or a decrypted value. Exit status 0 means every check passed, 1 means something failed (read the `FAILED` or `Stopped` lines), and 2 means a usage error.

## 1. Back up the key (do this now, and after every rotation)

1. Copy the value of `SPIDY_DATA_KEY` from the Render dashboard (Environment).
2. Store it in a password manager entry named, for example, `SPIDY_DATA_KEY <key id> <date>`. Keep a second copy in a separate place you control, such as an encrypted offline file. **Never put it in the repository, a chat or an email.**
3. Get the key id, so the entry can be matched later. In a PowerShell window used only for this:
   ```powershell
   $env:SPIDY_DATA_KEY = Read-Secret "Key"   # paste; nothing shows or is stored
   python -m app.ops.data_key fingerprint
   Remove-Item Env:SPIDY_DATA_KEY
   ```
   Write the `local-…` id it prints into the password manager entry.
4. **Prove that the backup opens the data.** Point the tool at the database as the table owner (on Neon, the owner role's connection string), and paste the backed-up key when asked:
   ```powershell
   $env:SPIDY_OPS_DATABASE_URL = Read-Secret "Owner connection string"
   python -m app.ops.data_key check-backup
   ```
   It must end with "This key opens every household's data key". If it does not, the backup is wrong: fix it before anything else.

## 2. Check the data at any time (read only)

```powershell
$env:SPIDY_DATA_KEY = Read-Secret "Key"
$env:SPIDY_OPS_DATABASE_URL = Read-Secret "Owner connection string"
python -m app.ops.data_key verify
```

`verify` opens every household's data key and decrypts every encrypted field. While it runs, writes to the three household tables wait (one batch at a time); run it at a quiet moment.

## 3. Routine rotation (new master key, same data keys)

Use this on a schedule (proposed: yearly), and when someone who knew the key leaves.

1. **Back up the current key** (section 1). Call it the *old key*.
2. **Make a new key** and back it up the same way, with its key id:
   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
3. **In Render**, set:
   - `SPIDY_DATA_KEY_PREVIOUS` to the old key;
   - `SPIDY_DATA_KEY` to the new key.

   Then deploy. The app now reads with both keys and writes with the new one. Nothing is unreadable at any point.
4. **Dry run, then apply,** with the same two keys in your shell and the owner connection:
   ```powershell
   $env:SPIDY_DATA_KEY = Read-Secret "New key"
   $env:SPIDY_DATA_KEY_PREVIOUS = Read-Secret "Old key"
   $env:SPIDY_OPS_DATABASE_URL = Read-Secret "Owner connection string"
   python -m app.ops.data_key rotate            # dry run: shows what would change
   python -m app.ops.data_key rotate --apply
   python -m app.ops.data_key verify            # must show "with the previous key: 0"
   ```
5. **Wait 24 hours,** the lifetime of stored idempotent responses sealed under the old key. Then remove `SPIDY_DATA_KEY_PREVIOUS` in Render and deploy.
6. **Keep the old key's backup** for as long as you keep any database backup taken before step 4. A Neon point-in-time restore to an earlier moment needs the old key. After that, delete the old entry.
7. Clear the shell: `Remove-Item Env:SPIDY_DATA_KEY, Env:SPIDY_DATA_KEY_PREVIOUS, Env:SPIDY_OPS_DATABASE_URL`.

## 4. After a suspected leak (new master key and new data keys)

If the key may have leaked together with a copy of the database, the data keys must change too: anyone holding both could already have unwrapped them.

1. Do steps 1 to 3 of section 3.
2. **Stop the API and the worker.** In Render, suspend the service.
3. Run:
   ```powershell
   python -m app.ops.data_key rotate --apply --new-deks --app-stopped
   python -m app.ops.data_key verify
   ```
4. Resume the service.
5. Remove `SPIDY_DATA_KEY_PREVIOUS` straight away: there is no reason to wait 24 hours after a leak. Idempotent replays sealed under the old key will then fail; clients retry with a new key.
6. Record the incident in the security log. Backups taken before the leak should be treated as exposed.

## 5. Restore drill (proposed: every quarter)

1. Restore a recent database backup into a scratch Neon branch.
2. Run `check-backup` against it with the backed-up key from the password manager.
3. Run `verify` against it.
4. Record the date, the key id and the result.

The drill proves that the backup key and the database backup work together.

## If something fails

| Message | Meaning and action |
|---|---|
| `Stopped: Could not change row-level security on …` | The connection is not the table owner. Use the role that runs migrations (`SPIDY_OPS_DATABASE_URL`) |
| `Stopped: FORCE ROW LEVEL SECURITY is off on …` | Should not happen: the tool restores it in the same transaction. Run `ALTER TABLE <table> FORCE ROW LEVEL SECURITY` as the owner at once, then investigate |
| `FAILED household …: no configured key opens its data key` | That household's data key was wrapped by a key you have not given. Find the right backup with `check-backup` |
| `FAILED household …: an encrypted field does not decrypt` | A damaged value. The household was left unchanged. Investigate before rotating it |
| The app will not start: `SPIDY_DATA_KEY_PREVIOUS is the same as SPIDY_DATA_KEY` | Step 3 of section 3 was half done. Set the new key as `SPIDY_DATA_KEY` |

## After restoring the database by other means (ADR 0031)

Since migration 0018 the tables live in the `core`, `ai` and `personal` schemas, and the database's `search_path` finds them. A plain `pg_dump` does not carry that setting. After restoring into a new database without `--create`, run as the database's owner:

```sql
ALTER DATABASE <db> SET search_path TO public, core, ai, personal;
```

Without it the app fails at once with "relation … does not exist"; nothing is read or written wrongly.
