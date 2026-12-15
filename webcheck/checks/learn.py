"""Trust labels (W83) and SPIDY learns (ADR 0049): off until the person turns it on from Home; then
the three suggestions from the synthetic family's past, each with its
evidence; accepting saves the task once (a household task asks for one more
tap), and "Not now" is remembered. Also shown in Arabic. Synthetic data only."""
import asyncio
import json
from pathlib import Path

from webcheck.harness import Context

EN = json.loads((Path(__file__).resolve().parents[2] / "app" / "src" / "i18n" / "en.json").read_text(encoding="utf-8"))


async def _tap(ctx: Context, kind: str, text: str) -> None:
    """Taps the button with this text on one suggestion's card."""
    found = await ctx.page.js(
        f"(() => {{ const b = [...document.querySelectorAll('[data-testid=insight-{kind}] [role=button]')]"
        f".find(b => b.textContent.replace(/[\\ue000-\\uf8ff]/g, '').trim() === {json.dumps(text, ensure_ascii=False)});"
        " if (!b) return false; document.querySelectorAll('[data-x=tgt]').forEach(x => x.removeAttribute('data-x'));"
        " b.setAttribute('data-x', 'tgt'); return true; })()")
    if not found:
        raise RuntimeError(f"no {text!r} on the {kind} suggestion")
    await ctx.page.click_at('[data-x="tgt"]')


def _user(ctx: Context, email: str) -> str:
    return ctx.db("SELECT id FROM users WHERE email = ?", email)[0][0]


async def run(ctx: Context) -> None:
    p = ctx.page
    email = ctx.email("learn")
    await ctx.sign_up(email, demo=True)
    uid = _user(ctx, email)
    # Trust labels (W83): the first-run note says SPIDY is an AI agent, once per device.
    await p.text_has("You're talking to SPIDY, an AI agent.", 30)
    ctx.check("the first-run note says SPIDY is an AI agent", True)
    await p.click_label("Got it")
    await p.text_gone("You're talking to SPIDY, an AI agent.", 10)
    await p.goto(ctx.url)
    await p.text_has("Adam Haddad", 40)
    await asyncio.sleep(1.5)
    ctx.check("closed, it stays closed on this device", "You're talking to SPIDY, an AI agent." not in await p.text())
    await p.text_has("Let SPIDY learn your household's habits?", 30)
    ctx.check("Home invites; nothing is learned before consent",
              ctx.db("SELECT count(*) FROM insights WHERE user_id = ?", uid)[0][0] == 0)
    ctx.check("the card is labelled as an AI agent", "AI agent" in await p.text())

    await p.click_text("^Turn on$")
    await p.text_has("by hand 3 months running", 30)
    text = await p.text()
    ctx.check("a monthly bill paid by hand is noticed", "Top up Salik (road tolls)" in text)
    ctx.check("a bill paid late is noticed", "paid late 2 of the last 3 times" in text)
    ctx.check("the last renewal's length is noticed", "Your last residence visa renewal took 19 days." in text)
    granted = ctx.db("SELECT granted FROM consents WHERE user_id = ? AND purpose = 'learning' ORDER BY created_at DESC", uid)
    ctx.check("Turn on records the consent", bool(granted) and bool(granted[0][0]))
    await p.shot("learn-home", 1440)
    await p.shot("learn-home-phone", 390, mobile=True)
    await p.size(1440, 900)

    await _tap(ctx, "late_payment", "Why?")
    await p.text_has("Due ", 10)
    await _tap(ctx, "repeating_bill", "Why?")
    await p.text_has("Paid on ", 10)
    ctx.check("Why? shows the evidence: the dates behind each suggestion", True)
    await p.shot("learn-why", 1440)

    await _tap(ctx, "repeating_bill", "Add monthly reminder")
    await p.text_has("Added “Top up Salik (road tolls)”", 20)
    rows = ctx.db("SELECT recurrence, source FROM tasks WHERE title = 'Top up Salik (road tolls)' AND status = 'open'")
    ctx.check("accepting saves one monthly task", rows == [("monthly", "agent")], str(rows))

    await _tap(ctx, "late_payment", "Not now")
    await p.text_gone("paid late 2 of the last 3 times", 20)
    ctx.check("Not now is remembered", ctx.db(
        "SELECT status FROM insights WHERE user_id = ? AND kind = 'late_payment'", uid) == [("dismissed",)])

    await _tap(ctx, "renewal_lead", "Add renewal task")
    await p.text_has("Everyone in your household will see it.", 10)
    ctx.check("a household task asks for one more tap first",
              ctx.db("SELECT count(*) FROM tasks WHERE title LIKE 'Start the residence visa renewals%'")[0][0] == 0)
    await p.click_text("^" + EN["approval"]["confirm"] + "$")
    await p.text_has("Added “Start the residence visa renewals", 20)
    rows = ctx.db("SELECT visibility FROM tasks WHERE title LIKE 'Start the residence visa renewals%'")
    ctx.check("then it is saved for the household", rows == [("household",)], str(rows))
    await asyncio.sleep(1.0)
    await p.text_has(EN["learn"]["none"], 20)
    ctx.check("nothing answered is offered again", True)

    await p.click_text("^" + EN["lang"]["other"] + "$")
    await asyncio.sleep(1.5)
    await p.shot("learn-home-ar", 1440)
    ctx.check("the card is shown in Arabic", "لاحظ SPIDY" in await p.text())
