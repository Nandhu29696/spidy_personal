"""Personal voice V1 and V2 (ADR 0041, ADR 0042, tracker W72): consent with a recorded
line, a draft voice, a take of a script line checked and counted, deleting the voice
as an L3 approval, withdrawal. Chrome's microphone plays a synthetic tone file; no
voice is recorded (D-V2). The provider is the MOCK."""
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

    # V2: a take of the first script line, checked on the server and counted.
    await p.click_text("^Record lines$")
    await p.wait_for("document.body.innerText.toLowerCase().includes('line 1 of 20')", 15)  # an upper-case label
    await p.click_text("^Record this line$")
    await p.wait_for("[...document.querySelectorAll('[role=button]')].some(b => b.textContent.includes('Stop and check'))", 20)
    await asyncio.sleep(4.0)
    await p.click_text("^Stop and check$")
    await p.wait_for("document.body.innerText.includes('Kept: ') || document.body.innerText.includes('Not kept')", 20)
    text = await p.text()
    ctx.check("the take is checked and kept", "Kept: " in text, "" if "Kept: " in text else text[-400:])
    # The verdict shows first; the meter and the voice's state come with the lists' reloads just after.
    await p.text_has("1 of 8 kinds of line", 15)
    text = await p.text()
    counted = "1 of 8 kinds of line" in text and "line 2 of 20" in text.lower() and "Collecting" in text
    ctx.check("the meter counts it and the next line is offered", counted, "" if counted else text[-400:])
    takes = ctx.db("SELECT status, object_key FROM voice_recordings WHERE user_id = ?", uid)
    kept = takes[0][1] if len(takes) == 1 and takes[0][0] == "accepted" else None
    blob = (Path(ctx.db_path).parent / "voice_store" / kept).read_bytes() if kept else b""
    ctx.check("one accepted take, stored encrypted", bool(blob) and b"RIFF" not in blob, str(takes))
    await p.shot("voice-take", 1440)

    # Deleting a voice that keeps takes is an L3 approval on this device.
    await p.click_text("^Close$")
    await p.click_text("^Delete$")
    await p.text_has("erase its kept recording?", 10)
    await p.click_text("^Confirm$")
    await p.text_has("Approve the deletion above", 15)
    await p.text_has("Delete a personal voice", 15)
    ctx.check("the approval names the voice and its takes", await p.text_has("Synthetic voice · 1 kept recording", 10))
    await p.shot("voice-approval", 1440)
    await p.click_text("^Approve with this device$")
    await p.text_gone("Delete a personal voice", 20)
    rows = ctx.db("SELECT p.state, r.status, r.object_key FROM voice_profiles p JOIN voice_recordings r"
                  " ON r.profile_id = p.id WHERE p.user_id = ?", uid)
    ctx.check("approved: the voice is deleted and its take erased",
              rows == [("deleted", "deleted", None)] and bool(kept)
              and not (Path(ctx.db_path).parent / "voice_store" / kept).exists(), str(rows))
    ctx.check("the card no longer lists the voice", await p.text_has("No voices yet", 15))

    await p.type_into("New voice", "Second voice")
    await p.click_text("^Make a draft$")
    await p.text_has("Second voice", 15)
    await p.click_text("^Withdraw consent$")
    await p.click_text("^Confirm$")
    await p.text_has("Consent withdrawn", 15)
    states = sorted(r[0] for r in ctx.db("SELECT state FROM voice_profiles WHERE user_id = ?", uid))
    ctx.check("withdrawing switches the voice off", states == ["deleted", "inactive"], str(states))
    ctx.check("the card asks for consent again", await p.text_has("Give consent", 10))
    await p.shot("voice-withdrawn", 1440)


async def _settles(p) -> None:
    """Waits until the consent is either given or refused; a refusal's text goes into the check's note."""
    await p.wait_for("document.body.innerText.includes('You gave consent on')"
                     " || document.body.innerText.includes('could not be used')", 20)
