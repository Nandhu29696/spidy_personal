# 0059. Sign-in protection: attempt limits, even timing, trusted proxies only

- **Status:** Accepted (21 Dec 2026). Audit findings S8 and S9 (`docs/programme/COMPETITION_AUDIT.md`), on the
  user's "ok" to start them.
- **Relates to:** ADR 0028 and 0029 (rate limits); ADR 0048 (judge demo start limit).

## Context

- **S8:** login, sign-up, token refresh, Google sign-in and passkey sign-in had no attempt limit, so passwords
  could be guessed without end. A login for an unknown email also skipped the password hash, so it answered
  faster than a wrong password, which showed whether an account exists.
- **S9:** the server started uvicorn with `--forwarded-allow-ips='*'`. With that setting uvicorn takes the
  *leftmost* `X-Forwarded-For` entry, which the visitor can write themselves. Any limit counted by address (the
  demo-start limit, and now sign-in) could be dodged behind a proxy that appends to the header.

## Decision

1. **Limits, each over a sliding 15 minutes,** using the existing limiter (Redis when configured, otherwise
   memory; it fails open if Redis is down, as before):
   - sign-ins and sign-ups from one address (password login, sign-up, Google sign-in, passkey sign-in):
     30 (`SPIDY_SIGNIN_ATTEMPTS_PER_ADDRESS`);
   - token refreshes from one address: 120 (`SPIDY_REFRESHES_PER_ADDRESS`), higher because every signed-in
     device refreshes about every 15 minutes, and a judging room may share one network;
   - password logins for one account, from any address: 10 (`SPIDY_LOGIN_ATTEMPTS_PER_ACCOUNT`). The email is
     compared in lower case.
   - A refused request gets 429 `rate_limited` with `Retry-After`.
2. **Even work for unknown emails.** A login for an email with no password runs a real Argon2 check against a
   fixed random hash before answering "Invalid email or password".
3. **Forwarded addresses are believed only from loopback and private networks.** The image sets
   `FORWARDED_ALLOW_IPS` to `127.0.0.1, ::1, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, fc00::/7` instead of `*`.
   uvicorn then takes the rightmost address that isn't one of those, which is the one the proxy itself saw.
   - On the VPS, nginx on the host reaches the container through Docker's bridge (172.16/12), and the
     container's port is published on 127.0.0.1 only.
   - Caddy (the stand-alone compose file) is on the Docker network.
   - A host with proxies outside these ranges sets `FORWARDED_ALLOW_IPS` itself.
4. **App:**
   - A 429 at sign-in says how long to wait, in English or Arabic. It used to say "Email or password is wrong".
   - A wrong password no longer makes a second, plain login attempt. That attempt is now kept for a device the
     server no longer knows, so each wrong password counts once toward the account limit.
   - **A refused token refresh (429) no longer signs the user out.** The session is kept, and the request
     reports the limit.

## Consequences

- Anyone can lock one account's password sign-in for up to 15 minutes by guessing wrong 10 times. Passkey and
  Google sign-in aren't affected by the per-account limit. This is the usual trade-off; the limit is a setting.
- Sign-up still says when an email is already registered. The address limit slows anyone collecting accounts
  that way, and the judge server has sign-up closed.
- Tests: `tests/test_signin_protection.py`.
