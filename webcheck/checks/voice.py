"""Personal voice V1 (ADR 0041, tracker W72): consent with a recorded line, a draft
voice, withdrawal. Chrome's microphone plays a synthetic tone file; no voice is
recorded (D-V2). The provider is the MOCK."""
import asyncio
from pathlib import Path

from webcheck.harness import Context


async def run(ctx: Context) -> None:
    p = ctx.page
    email = ctx.email("voice")
    await ctx.sign_up(email, demo=True)
    uid = ctx.db("SELECT id FROM users WHERE email = ?", email)[0][0]

    await p.click_label("More")
    # The card's title shows before its consent request answers: wait for the loaded card.
    await p.text_has("Synthetic voices only for now", 20)
    text = await p.text()
    ctx.check("the voice card says synthetic voices only", "Synthetic voices only for now" in text)
    ctx.check("the voice card names the mock provider", "a test stand-in (mock)" in text)
    ctx.check("the consent statement is shown", "I agree that SPIDY may create an AI copy of my own voice" in text)

    await p.type_into("Your full name", "Omar Haddad")
    await p.click_text("^Record$")
    await p.wait_for("[...document.querySelectorAll('[role=button]')].some(b => b.textContent.includes('Stop'))", 20)
    await asyncio.sleep(4.0)  # timed from when the microphone is open
    await p.click_text("^Stop$")
    ctx.check("a clip is recorded from the synthetic microphone", await p.text_has("Recorded ", 15))
    await p.shot("voice-consent", 1440)
    await p.click_text("^Give consent$")
    await _settles(p)
    given = "You gave consent on" in await p.text()
    ctx.check("consent is given with the typed name and the spoken line", given,
              "" if given else (await p.text())[-400:])

    rows = ctx.db("SELECT granted, typed_name, spoken_object_key FROM voice_consent_records WHERE user_id = ?", uid)
    ctx.check("one consent record, granted, with its clip", len(rows) == 1 and rows[0][0] == 1 and rows[0][2])
    if rows and rows[0][2]:
        stored = Path(ctx.db_path).parent / "voice_store" / rows[0][2]
        blob = stored.read_bytes() if stored.exists() else b""
        ctx.check("the clip is stored encrypted, not as WAV", bool(blob) and b"RIFF" not in blob and b"WAVE" not in blob)

    await p.type_into("New voice", "Synthetic voice")
    await p.click_text("^Make a draft$")
    made = await p.text_has("Draft voice made.", 15)
    ctx.check("a draft voice is made", made and await p.text_has("Synthetic voice", 5))
    await p.shot("voice-draft", 1440)

    await p.click_text("^Withdraw consent$")
    await p.click_text("^Confirm$")
    await p.text_has("Consent withdrawn", 15)
    states = [r[0] for r in ctx.db("SELECT state FROM voice_profiles WHERE user_id = ?", uid)]
    ctx.check("withdrawing switches the voice off", states == ["inactive"], str(states))
    ctx.check("the card asks for consent again", await p.text_has("Give consent", 10))
    await p.shot("voice-withdrawn", 1440)


async def _settles(p) -> None:
    """Waits until the consent is either given or refused; a refusal's text goes into the check's note."""
    await p.wait_for("document.body.innerText.includes('You gave consent on')"
                     " || document.body.innerText.includes('could not be used')", 20)
