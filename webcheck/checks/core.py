"""Sign up, load the synthetic demo family, and open every tab, wide and
compact. Synthetic data only."""
import asyncio
import base64

from webcheck.harness import Context

TABS = ["Home", "Chat", "Documents", "Plan", "Money", "More"]


async def run(ctx: Context) -> None:
    p = ctx.page
    email = ctx.email("core")
    await ctx.sign_up(email, demo=True)
    ctx.check("sign-up and the demo family", "Adam Haddad" in await p.text())
    ctx.check("the demo data is labelled synthetic", "ynthetic" in await p.text())

    labels = await p.js("[...document.querySelectorAll('[role=tab]')].map(e => e.getAttribute('aria-label'))") or []
    ctx.check("every tab is offered", all(t in labels for t in TABS), ", ".join(dict.fromkeys(labels)))
    headers = []
    for tab in TABS:
        await p.click_label(tab)
        await asyncio.sleep(1.5)
        ctx.check(f"{tab} opens with content", len((await p.text()).strip()) > 40)
        if not (await p.has_label("Sign out") and "العربية" in await p.text()):
            headers.append(tab)
    ctx.check("every screen has the same header: language and sign out", not headers, ", ".join(headers))
    # Documents comes in pages of 6, so the list fits without scrolling.
    await p.click_label("Documents")
    await p.text_has("1–6 of 16", 20)
    ctx.check("Documents shows the first page of 6", "Lina · Passport" not in await p.text())
    await p.size(1440, 900)
    await asyncio.sleep(0.8)
    shot = (await p.cmd("Page.captureScreenshot", format="png"))["data"]
    (ctx.out / "core-documents.png").write_bytes(base64.b64decode(shot))  # one screen, as a person sees it
    await p.click_label("Page 3 of 3")
    ctx.check("the last page shows the last 4", await p.text_has("13–16 of 16", 10))
    await p.click_text("^Previous$")
    ctx.check("Previous goes back a page", await p.text_has("7–12 of 16", 10))
    await p.click_text("^Lina$", "[role=button],[role=checkbox],[role=radio],[role=tab]")
    await asyncio.sleep(1.0)
    ctx.check("a filter starts again on one page", "Lina · Passport" in await p.text() and "of 16" not in await p.text())
    # A sample file for each synthetic record: Preview in a pop-up, Download as an image.
    await p.click_label("Lina Haddad Passport")
    ctx.check("a demo record has a sample file", await p.text_has("lina-haddad-passport-sample.svg", 15))
    await p.click_text("^Preview$")
    shown = await p.wait_for("!!document.querySelector('[role=dialog] svg')", 15)
    ctx.check("Preview opens the sample in a pop-up, marked synthetic", shown and "SYNTHETIC SAMPLE" in await p.js(
        "document.querySelector('[role=dialog]').innerHTML"))
    await p.size(1440, 900)
    await asyncio.sleep(0.8)
    shot = (await p.cmd("Page.captureScreenshot", format="png"))["data"]
    (ctx.out / "core-sample-file.png").write_bytes(base64.b64decode(shot))
    await p.click_text("^Download$")
    ctx.check("the sample shows the expiry with its year", await p.js(
        "/Expires[\\s\\S]*?\\d{1,2} [A-Za-z]+ 20\\d\\d/.test(document.querySelector('[role=dialog]').textContent)"))
    ctx.check("Download saves the sample file", await p.text_has("Downloaded lina-haddad-passport-sample.svg", 10))
    await p.js("document.querySelector('[role=dialog] [aria-label=\"Close\"]').click()")
    ctx.check("Close shuts the sample pop-up", await p.wait_for("!document.querySelector('[role=dialog]')", 10))
    # Plan fits on one screen: the list and its form side by side.
    await p.click_label("Plan")
    await asyncio.sleep(1.5)
    extra = await p.js("Math.max(0, ...Array.from(document.querySelectorAll('*')).filter(e => "
                       "['auto','scroll'].includes(getComputedStyle(e).overflowY)).map(e => e.scrollHeight - e.clientHeight))")
    ctx.check("Plan fits on one 1440 x 900 screen without scrolling", extra <= 4, f"{extra} px to scroll")
    shot = (await p.cmd("Page.captureScreenshot", format="png"))["data"]
    (ctx.out / "core-plan.png").write_bytes(base64.b64decode(shot))
    await p.click_label("Home")
    await asyncio.sleep(1.0)
    await p.shot("core-home-wide", 1440)
    await p.shot("core-home-compact", 412, mobile=True)

    rows = ctx.db("SELECT count(*) FROM family_members m JOIN family_groups g ON g.id = m.tenant_id "
                  "JOIN users u ON u.id = g.owner_user_id WHERE u.email = ?", email)
    ctx.check("the household is in the database: the 3 synthetic members", rows[0][0] == 3, f"{rows[0][0]} members")
