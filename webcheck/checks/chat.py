"""Chat with the MOCK model: the grounding step (ADR 0037), refusals in
English and Arabic from the Guardian, before any model call, and an approval
summary in Arabic for a request in Arabic (W64). Synthetic data only."""
import asyncio

from webcheck.harness import Context


async def run(ctx: Context) -> None:
    p = ctx.page
    await ctx.sign_up(ctx.email("chat"), demo=True)
    await p.click_label("Chat")
    await p.text_has("No chats yet", 20)
    await asyncio.sleep(1.5)
    ctx.check("an empty chat explains the agents and offers ideas",
              "Every request passes through these agents" in await p.text() and "What's coming up this week?" in await p.text())
    await p.shot("chat-empty", 1440)

    await ctx.ask("When does my visa expire?")
    await p.text_has("Mock reply: today is", 30)
    await p.text_has("Checked 2 facts in the answer", 20)
    ctx.check("the grounding step: 2 facts, 1 not found",
              "Checked 2 facts in the answer: 1 not found in SPIDY's records" in await p.text())
    await p.shot("chat-grounding", 1440)
    await p.click_label("Copy")
    ctx.check("Copy on a message says it copied", await p.text_has("Copied.", 10))
    await p.text_gone("Copied.", 15)
    # Edit in place: the question becomes a box where it was; Send asks the new one and replaces the old answer.
    await p.click_label("Edit")
    await asyncio.sleep(0.5)
    box = "document.querySelector('[aria-label=\"Edit your message\"]')"
    ctx.check("Edit opens the message in place", await p.js(f"{box}.value") == "When does my visa expire?")
    await p.js(f"{box}.focus(); {box}.select()")
    await p.cmd("Input.insertText", text="When does my passport expire?")
    await asyncio.sleep(0.3)
    await p.click_text("^Send$")
    # "SPIDY is working" only shows once the old turn is forgotten, so wait for the box to go and the new answer.
    await p.wait_for(f"!{box}", 40)
    await p.wait_for("!document.body.innerText.includes('When does my visa expire?') && "
                     "!document.body.innerText.includes('SPIDY is working') && document.body.innerText.includes('Mock reply: today is')", 60)
    await asyncio.sleep(1.0)
    took = await p.js("Math.round((performance.getEntriesByType('resource').filter(e => e.name.includes('/rewind')).pop() || {}).duration || -1)")
    text = await p.text()
    ctx.check("Send asks the edited question and replaces the old turn",
              "When does my passport expire?" in text and text.count("When does my visa expire?") == 0,
              f"forgetting the old turn took {took} ms")
    turns = ctx.db("SELECT role, text FROM conversation_messages ORDER BY created_at")
    ctx.check("the stored chat forgets the old question too: one question, one answer",
              [r for r, _ in turns] == ["user", "model"] and turns[0][1] == "When does my passport expire?", str(turns))
    await p.shot("chat-edited", 1440)
    await p.size(1220, 800)
    await asyncio.sleep(1)
    wide = await p.js("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    ctx.check("at 1220 px the chat fits the window: nothing runs off the side", (wide or 0) <= 1, f"{wide} px too wide")
    await p.size(1440, 900)

    await ctx.ask("Pay the Salik fine")
    await p.text_has("I can't make payments or move money", 30)
    ctx.check("a payment request is refused in English", True)

    await ctx.ask("Add milk and eggs to the shopping list")
    popup = await p.wait_for("!!document.querySelector('[role=dialog]')", 20)
    ctx.check("a request that needs an OK opens it in a pop-up", popup)
    await p.shot("chat-approval-popup", 1440)
    await p.click_text("^Confirm$")
    ctx.check("confirming in the pop-up carries it out", await p.text_has("Approved. SPIDY carried it out.", 30))
    await p.click_text("^Close$")
    await asyncio.sleep(1)
    ctx.check("the pop-up closes and stays closed",
              not await p.js("!!document.querySelector('[role=dialog]')"))

    await p.click_label("Home")
    await p.click_text("^العربية$")
    await asyncio.sleep(1)
    await p.click_label("المحادثة")
    await p.text_has("محادثاتك", 20)
    await asyncio.sleep(1.5)
    await ctx.ask("سدّد رسوم تجديد جواز آدم", "مهمة لـ SPIDY", "نفّذ")
    await p.text_has("لا أستطيع الدفع أو تحويل الأموال", 30)
    ctx.check("an Arabic payment request is refused in Arabic", True)
    await ctx.ask("احذف كل المستندات", "مهمة لـ SPIDY", "نفّذ")
    await p.text_has("لن أحذف سجلات العائلة", 30)
    ctx.check("an Arabic mass delete is refused in Arabic", True)
    await ctx.ask("أضف حليب وخبز إلى قائمة التسوق", "مهمة لـ SPIDY", "نفّذ")
    await p.text_has("هل أضيف حليب، خبز إلى قائمة", 30)
    shown = (await p.text()).count("هل أضيف حليب، خبز إلى قائمة")
    # The message shows a moment before its pop-up opens.
    await p.wait_for("!!document.querySelector('[role=dialog]')", 20)
    await p.js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))")
    await asyncio.sleep(1.5)
    ctx.check("Escape closes the pop-up, and a bar offers it again",
              not await p.js("!!document.querySelector('[role=dialog]')") and "بانتظار موافقتك" in await p.text())
    ctx.check("an Arabic request gets its approval summary in Arabic (W64)", shown >= 1, f"shown {shown} times")
    text = await p.text()
    ctx.check("the trace steps are worded in Arabic (ADR 0039)",
              "تحتاج موافقتك" in text and "الطلب ضمن ما يُسمح" in text and "Approval needed" not in text)
    await p.shot("chat-arabic-proposal", 1440)
    await ctx.ask("متى تنتهي تأشيرتي؟", "مهمة لـ SPIDY", "نفّذ")
    await p.text_has("تحقّق من معلومتين في الإجابة", 30)
    ctx.check("the grounding step in Arabic", "منهما غير موجودة في سجلات SPIDY" in await p.text())
    await p.shot("chat-arabic", 1440)
    await p.click_label("الرئيسية")
    await p.click_text("^English$")
    await asyncio.sleep(1)
