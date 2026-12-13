"""The judge demo (ADR 0048): the link opens straight into the synthetic family,
with no sign-in; the session survives a reload; Start over and an ended demo
both lead to a new one; the one-minute tour. Runs on the judge-demo build (`run.py demo`).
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

    # The one-minute tour (ADR 0048): opens once per device; every step is still the person's tap.
    await p.text_has("Welcome to SPIDY", 20)
    ctx.check("the tour opens by itself on a first visit", True)
    await p.click_text("^Start$")
    await p.text_has("What SPIDY caught", 10)
    ctx.check("step 1 points at what SPIDY caught", "step 1 of 3" in (await p.text()).lower())
    await p.shot("tour-step1", 1440)
    await p.click_text("^Next$")
    await p.text_has("You approve, then it acts", 10)
    await p.click_text("^Prepare Omar's renewals first$")
    await p.text_has("Now approve it with", 40)
    ctx.check("step 2 waits for the approval; nothing is made yet",
              ctx.db("SELECT status FROM pending_actions WHERE tool_id = 'prepare_renewal_pack'") == [("pending",)])
    await p.shot("tour-step2-phone", 390, mobile=True)
    await p.size(1440, 900)
    await p.click_text("^Approve with this device$")
    await p.text_has("Done. The pack is under", 40)
    ctx.check("approved, the tour says where the pack is", True)
    await p.click_text("^Next$")
    await p.text_has("Type or speak a question", 10)
    await p.click_text("^What does Adam need before his visa can be renewed\\?$")
    await p.text_has("Mock reply: today is", 40)
    ctx.check("step 3's question runs in the Ask card", True)
    await p.click_text("^Finish$")
    await p.text_gone("Type or speak a question", 10)
    await p.goto(ctx.url)
    await p.text_has("Adam Haddad", 40)
    await asyncio.sleep(1.5)
    ctx.check("finished, it does not open again on this device", "Welcome to SPIDY" not in await p.text())
    await p.click_text("^Tour$")
    await p.text_has("Welcome to SPIDY", 10)
    await p.click_text("^Skip tour$")
    await p.text_gone("Welcome to SPIDY", 10)
    ctx.check("the banner opens it again, and Skip closes it", True)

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
