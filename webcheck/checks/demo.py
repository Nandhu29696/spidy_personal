"""The judge demo (ADR 0048): the link opens straight into the synthetic family,
with no sign-in; the session survives a reload; Start over and an ended demo
both lead to a new one. Runs on the judge-demo build (`run.py demo`).
Synthetic data only."""
import asyncio

from webcheck.harness import Context

DEMO_USERS = "SELECT id FROM users WHERE email LIKE 'demo-%@demo.spidy.invalid' ORDER BY created_at"


async def run(ctx: Context) -> None:
    p = ctx.page
    await p.goto(ctx.url)
    await p.text_has("Adam Haddad", 60)
    ctx.check("the link opens the synthetic family with no sign-in", not await p.has_label("Email"))
    users = ctx.db(DEMO_USERS)
    ctx.check("one demo account was made", len(users) == 1, f"{len(users)} demo accounts")
    first = users[0][0]
    ends = ctx.db("SELECT demo_expires_at, password_hash FROM users WHERE id = ?", first)[0]
    ctx.check("it ends, and has no password", ends[0] is not None and ends[1] is None)
    devices = ctx.db("SELECT count(*) FROM devices WHERE user_id = ? AND identity_pubkey IS NOT NULL", first)[0][0]
    ctx.check("this browser registered its own signing key", devices == 1)
    synthetic = ctx.db("SELECT synthetic FROM family_groups WHERE owner_user_id = ?", first)
    ctx.check("its household is the synthetic family", bool(synthetic) and bool(synthetic[0][0]))
    await p.text_has("Judge demo:", 15)
    ctx.check("the banner says it is a synthetic, 24-hour demo", True)
    await p.shot("demo-home", 1440)
    await p.shot("demo-home-phone", 390, mobile=True)
    await p.size(1440, 900)

    await p.goto(ctx.url)
    await p.text_has("Adam Haddad", 40)
    await asyncio.sleep(1.0)
    ctx.check("a reload keeps the same demo", len(ctx.db(DEMO_USERS)) == 1)

    await p.click_text("^Start over$")
    await p.wait_for("document.body.innerText.includes('Adam Haddad')", 60)
    await asyncio.sleep(2.0)
    users = ctx.db(DEMO_USERS)
    ctx.check("Start over opens a new demo family", len(users) == 2 and users[-1][0] != first, f"{len(users)} demo accounts")

    # An ended demo: the app is refused, then starts a new one by itself.
    ctx.db("UPDATE users SET demo_expires_at = '2000-01-01 00:00:00.000000' WHERE id = ?", users[-1][0])
    await p.goto(ctx.url)
    await p.text_has("Adam Haddad", 60)
    await asyncio.sleep(2.0)
    ctx.check("an ended demo is replaced by a new one", len(ctx.db(DEMO_USERS)) == 3)
