"""The judge demo (ADR 0048): the link opens straight into the synthetic family,
with no sign-in; the session survives a reload; Start over and an ended demo
both lead to a new one; the one-minute tour. Runs on the judge-demo build (`run.py demo`).
Synthetic data only."""
import asyncio
import json

from webcheck.harness import Context

# Records what the page asks the browser to read aloud (headless Chrome has no audio).
SPEECH_SPY = ("(() => { window.__said = []; const s = window.speechSynthesis; if (!s || s.__spied) return;"
              " const speak = s.speak.bind(s); s.speak = (u) => { window.__said.push(u.text); try { speak(u); } catch (e) {} };"
              " s.__spied = true; })()")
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

    # The guided tour (ADR 0048, ADR 0050): opens once per device, explains every part of Home,
    # reads each step aloud with the browser's own voice, and rings the part it explains.
    await p.text_has("Welcome to SPIDY", 20)
    ctx.check("the tour opens by itself on a first visit", True)
    await p.js(SPEECH_SPY)

    async def stop(text: str, target: str | None = None) -> None:
        await p.text_has(text, 15)
        await asyncio.sleep(0.8)
        if target:
            ringed = await p.js(f"getComputedStyle(document.querySelector('[data-testid={target}]')).boxShadow !== 'none'")
            ctx.check(f"the tour rings the part it explains: {target}", bool(ringed))

    await p.click_text("^Start$")
    await stop("SPIDY checks every expiry date each day", "brief")
    said = await p.js("window.__said")
    ctx.check("each step is read aloud, a sentence at a time", bool(said) and said[0] == "Today's brief." and len(said) >= 4,
              json.dumps(said[:2]))
    await p.shot("tour-brief", 1440)
    await p.click_text("^Next$")
    await stop("This is where SPIDY thinks ahead", "caught")
    said = await p.js("window.__said")
    ctx.check("Next while it is speaking: the next step is read aloud too", "SPIDY caught this." in said, json.dumps(said[-3:]))
    await p.click_text("^Next$")
    await stop("SPIDY can prepare the work", "caught-actions")
    await p.click_text("^Prepare Omar's renewals first$")
    await p.text_has("Here is the approval card", 40)
    ctx.check("the approval step waits for the approval; nothing is made yet",
              ctx.db("SELECT status FROM pending_actions WHERE tool_id = 'prepare_renewal_pack'") == [("pending",)])
    await p.shot("tour-approve-phone", 390, mobile=True)
    await p.size(1440, 900)
    await p.click_text("^Approve with this device$")
    await p.text_has("The renewal pack is ready under", 40)
    ctx.check("approved, the tour says where the pack is", True)
    await p.click_text("^Next$")
    await stop("With your permission, SPIDY learns", "noticed")
    await p.click_text("^Next$")
    await stop("A team of small agents answers", "ask")
    await p.click_text("^What does Adam need before his visa can be renewed\\?$")
    await p.text_has("Mock reply: today is", 40)
    ctx.check("the ask step's question runs in the Ask card", True)
    await p.click_text("^Next$")
    await stop("To add a document, photograph it", "documents")
    await p.click_text("^Next$")
    await stop("The menu opens everything else", "nav")
    await p.click_text("^Next$")
    await stop("Everything SPIDY says is labelled", "trust")
    await p.shot("tour-safe", 1440)
    await p.click_text("^Back$")
    await stop("The menu opens everything else")
    ctx.check("Back goes to the step before", True)
    await p.click_text("^Next$")
    await p.click_text("^Finish$")
    await p.text_gone("Everything SPIDY says is labelled", 10)
    ctx.check("finished, the ring is gone", await p.js(
        "getComputedStyle(document.querySelector('[data-testid=trust]')).boxShadow === 'none'"))
    await p.goto(ctx.url)
    await p.text_has("Adam Haddad", 40)
    await asyncio.sleep(1.5)
    ctx.check("finished, it does not open again on this device", "Welcome to SPIDY" not in await p.text())

    await p.js(SPEECH_SPY)
    await p.click_text("^Tour$")
    await p.text_has("Welcome to SPIDY", 10)
    await p.click_label("Stop reading aloud")
    await p.click_text("^Start$")
    await p.text_has("SPIDY checks every expiry date each day", 15)
    await asyncio.sleep(0.8)
    ctx.check("with the voice off, nothing is read aloud", not await p.js("window.__said.some(t => t.startsWith(\"Today's brief\"))"))
    await p.click_label("Skip tour")
    await p.text_gone("SPIDY checks every expiry date each day", 10)
    ctx.check("the banner opens it again, and Skip closes it", True)

    await p.goto(ctx.url)
    await p.text_has("Adam Haddad", 40)
    await asyncio.sleep(1.0)
    ctx.check("a reload keeps the same demo", len(ctx.db(DEMO_USERS)) == 1)

    await p.click_text("^Start over$")
    # The old family stays on screen until the new one is ready, so wait for the new account first.
    for _ in range(60):
        if len(ctx.db(DEMO_USERS)) == 2:
            break
        await asyncio.sleep(0.5)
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
