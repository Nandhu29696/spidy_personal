"""Signing out reaches the server (ADR 0038, tracker W63): Sign out ends this
device's session; Sign out everywhere ends every session and says so.
Synthetic data only."""
import asyncio

from webcheck.harness import Context


def _user(ctx: Context, email: str) -> str:
    return ctx.db("SELECT id FROM users WHERE email = ?", email)[0][0]


def _live_refresh(ctx: Context, user_id: str) -> int:
    return ctx.db("SELECT count(*) FROM refresh_tokens WHERE user_id = ? AND revoked_at IS NULL", user_id)[0][0]


async def run(ctx: Context) -> None:
    p = ctx.page
    email = ctx.email("session")
    await ctx.sign_up(email, demo=True)
    uid = _user(ctx, email)
    ctx.check("signed in on a registered device", _live_refresh(ctx, uid) >= 1)

    await ctx.sign_out()
    await asyncio.sleep(0.5)
    signed_out = ctx.db("SELECT count(*) FROM devices WHERE user_id = ? AND signed_out_at IS NOT NULL", uid)[0][0]
    ctx.check("Sign out tells the server: the device is signed out", signed_out == 1)
    ctx.check("Sign out tells the server: its refresh token is revoked", _live_refresh(ctx, uid) == 0)

    await ctx.sign_in(email)
    ctx.check("signing in again on the same device works", await p.has_label("More") and _live_refresh(ctx, uid) >= 1)

    await p.click_label("More")
    await asyncio.sleep(1.0)
    await p.shot("session-more", 1440)
    await p.click_text("^Sign out everywhere$")
    await p.wait_label("Email")
    await p.text_has("You are signed out on every device.", 15)
    ctx.check("Sign out everywhere: back at sign-in, with the notice", True)
    revoked = ctx.db("SELECT sessions_revoked_at FROM users WHERE id = ?", uid)[0][0]
    ctx.check("Sign out everywhere: the account's cut-off is set", revoked is not None)
    ctx.check("Sign out everywhere: no refresh token is left", _live_refresh(ctx, uid) == 0)
    await p.shot("session-signed-out-everywhere", 1440)

    await ctx.sign_in(email)
    ctx.check("signing in after Sign out everywhere works", await p.has_label("More"))
