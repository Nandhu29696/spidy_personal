"""Sign up, load the synthetic demo family, and open every tab, wide and
compact. Synthetic data only."""
import asyncio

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
    for tab in TABS:
        await p.click_label(tab)
        await asyncio.sleep(1.5)
        ctx.check(f"{tab} opens with content", len((await p.text()).strip()) > 40)
    await p.click_label("Home")
    await asyncio.sleep(1.0)
    await p.shot("core-home-wide", 1440)
    await p.shot("core-home-compact", 412, mobile=True)

    rows = ctx.db("SELECT count(*) FROM family_members m JOIN family_groups g ON g.id = m.tenant_id "
                  "JOIN users u ON u.id = g.owner_user_id WHERE u.email = ?", email)
    ctx.check("the household is in the database: the 3 synthetic members", rows[0][0] == 3, f"{rows[0][0]} members")
