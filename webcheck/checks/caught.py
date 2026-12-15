"""SPIDY caught this: the synthetic family's renewals that wait for each other,
in the order they can be done (the planner's rules, no model). Adam's visa
waits for his own expired passport and for Omar's visa; Omar's waits for his
health insurance. Lina's documents are fine, so she is not in the chain. "Prepare" proposes a renewal
pack (L3), approved on this device. Phone width and Arabic too. Synthetic
data only; the MOCK model proposes the pack."""
import asyncio
import json
from pathlib import Path

from webcheck.harness import Context

EN = json.loads((Path(__file__).resolve().parents[2] / "app" / "src" / "i18n" / "en.json").read_text(encoding="utf-8"))

ORDER = [  # by stage, then family order, then the planner's own order
    ["omar-health_insurance", "adam-passport"],
    ["omar-residence_visa"],
    ["omar-emirates_id", "adam-residence_visa"],
    ["adam-emirates_id"],
]


async def run(ctx: Context) -> None:
    p = ctx.page
    await ctx.sign_up(ctx.email("caught"), demo=True)
    await p.text_has("SPIDY caught this", 30)
    text = await p.text()
    ctx.check("Home shows what SPIDY caught", "6 renewals across 2 people depend on each other" in text)
    ctx.check("the sponsor's visa holds back the family's",
              "Adam's residence visa waits for Omar's, because Omar is the visa sponsor." in text)
    ctx.check("an expired passport comes before the visa",
              "Adam's passport expired 3 days ago, so it comes before Adam's residence visa." in text)
    ctx.check("insurance comes before the visa",
              "Omar's health insurance expires in 12 days, so it comes before Omar's residence visa." in text)
    ctx.check("a family member with nothing due is left out", "Lina's" not in text.split("SPIDY caught this")[1].split("Prepare Omar")[0])

    shown = await p.js("[...document.querySelectorAll('[data-testid^=caught-step-]')].map(e => e.dataset.testid.slice(12))")
    ctx.check("the order: 4 steps, things that can happen together side by side",
              shown == [k for stage in ORDER for k in stage], json.dumps(shown))
    ctx.check("Adam's visa says both things it waits for",
              "After Adam's passport and Omar's residence visa" in text)
    ctx.check("step 1 starts now, the rest after", "start now" in text.lower() and "then, after step 3" in text.lower())
    ctx.check("the card is labelled as an AI agent's", await p.js(
        "!!document.querySelector('[data-testid=caught]') && document.querySelector('[data-testid=caught]').textContent.includes('AI agent')"))
    await p.shot("caught-home", 1440)
    await p.shot("caught-home-phone", 390, mobile=True)
    await p.size(1440, 900)

    # Prepare goes through the approval, like every renewal pack.
    await p.click_text("^Prepare Omar's renewals first$")
    await p.text_has(EN["approval"]["approve"], 40)
    ctx.check("Prepare asks for approval first; nothing is done yet",
              ctx.db("SELECT status FROM pending_actions WHERE tool_id = 'prepare_renewal_pack'") == [("pending",)])
    await p.shot("caught-approval", 1440)
    await p.click_text("^" + EN["approval"]["approve"] + "$")
    for _ in range(40):
        rows = ctx.db("SELECT status FROM pending_actions WHERE tool_id = 'prepare_renewal_pack'")
        if rows == [("executed",)]:
            break
        await asyncio.sleep(0.5)
    ctx.check("approved on this device, the pack is made", rows == [("executed",)], str(rows))

    await p.click_text("^" + EN["lang"]["other"] + "$")
    await asyncio.sleep(1.5)
    text = await p.text()
    ctx.check("shown in Arabic", "SPIDY انتبه لهذا" in text and "ابدأ الآن" in text)
    await p.shot("caught-home-ar", 1440)
    ctx.check("no page errors", not await p.page_errors(), "; ".join(await p.page_errors()))
