"""Headless Chrome over the DevTools protocol, for the web checks (tracker W62).

One `Page` drives one tab: navigate, read the page text, click by accessible
label or button text, type, take screenshots, and record page errors. Checks
use it through `Context`, which also records each result and reads the
check's own SQLite database. Synthetic data only; nothing here calls an
outside service.
"""
from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
import subprocess
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import websockets

PASSWORD = "correct horse battery"  # synthetic accounts only

_ERRORS_HOOK = (
    "window.__errors=[];"
    "window.addEventListener('error',e=>window.__errors.push(String(e.message)));"
    "window.addEventListener('unhandledrejection',e=>window.__errors.push('rejection: '+String(e.reason)));"
)


class Chrome:
    """A headless Chrome with its own throwaway profile, ended on close."""

    def __init__(self, exe: str, profile: Path, port: int, fake_audio: Path | None = None) -> None:
        """`fake_audio`: a WAV file Chrome plays as the microphone, with the permission granted, so a
        check records synthetic audio and never a real voice (ADR 0041, D-V2)."""
        self.port = port
        audio = ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                 f"--use-file-for-fake-audio-capture={fake_audio.as_posix()}"] if fake_audio else []
        self.proc = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={port}",
                                      f"--user-data-dir={profile}", "--window-size=1440,1000", "--no-first-run",
                                      "--no-default-browser-check", "--hide-scrollbars", *audio, "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def page_url(self) -> str:
        for _ in range(150):
            try:
                targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json"))
                return next(t for t in targets if t["type"] == "page")["webSocketDebuggerUrl"]
            except Exception:  # noqa: BLE001 - Chrome is still starting
                time.sleep(0.3)
        raise RuntimeError("Chrome did not start")

    def close(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


class Page:
    def __init__(self, ws, out: Path) -> None:
        self.ws, self.out, self._id = ws, out, 0

    async def cmd(self, method: str, **params):
        self._id += 1
        mine = self._id
        await self.ws.send(json.dumps({"id": mine, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == mine:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result", {})

    async def setup(self, passkeys: bool = True) -> None:
        await self.cmd("Page.enable")
        await self.cmd("Runtime.enable")
        await self.cmd("Page.addScriptToEvaluateOnNewDocument", source=_ERRORS_HOOK)
        await self.size(1440, 1000)
        if passkeys:  # a virtual authenticator, for passkey sign-in and L4 step-up
            await self.cmd("WebAuthn.enable", enableUI=False)
            await self.cmd("WebAuthn.addVirtualAuthenticator", options={
                "protocol": "ctap2", "transport": "internal", "hasResidentKey": True, "hasUserVerification": True,
                "isUserVerified": True, "automaticPresenceSimulation": True})

    async def js(self, expr: str):
        r = await self.cmd("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return r.get("result", {}).get("value")

    async def goto(self, url: str) -> None:
        await self.cmd("Page.navigate", url=url)

    async def text(self) -> str:
        return await self.js("document.body.innerText") or ""

    async def wait_for(self, expr: str, timeout: float = 30) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if await self.js(expr):
                return True
            await asyncio.sleep(0.4)
        await self._failure_capture()
        raise TimeoutError(expr)

    async def text_has(self, s: str, timeout: float = 30) -> bool:
        return await self.wait_for(f"document.body.innerText.includes({json.dumps(s, ensure_ascii=False)})", timeout)

    async def text_gone(self, s: str, timeout: float = 30) -> bool:
        return await self.wait_for(f"!document.body.innerText.includes({json.dumps(s, ensure_ascii=False)})", timeout)

    async def has_label(self, label: str) -> bool:
        return bool(await self.js(f"!!document.querySelector({json.dumps(_label(label), ensure_ascii=False)})"))

    async def wait_label(self, label: str, timeout: float = 30) -> bool:
        return await self.wait_for(f"!!document.querySelector({json.dumps(_label(label), ensure_ascii=False)})", timeout)

    async def click_at(self, selector: str) -> None:
        box = await self.js(
            f"(() => {{ const e = document.querySelector({json.dumps(selector, ensure_ascii=False)}); if (!e) return null;"
            " e.scrollIntoView({block: 'center'}); const r = e.getBoundingClientRect();"
            " return [r.x + r.width/2, r.y + r.height/2]; })()")
        if not box:
            raise RuntimeError(f"not found: {selector}")
        for kind in ("mousePressed", "mouseReleased"):
            await self.cmd("Input.dispatchMouseEvent", type=kind, x=box[0], y=box[1], button="left", clickCount=1)
        await asyncio.sleep(0.3)

    async def click_label(self, label: str) -> None:
        """Clicks the visible element with this accessible label (Home and Chat
        can both hold one with the same label; the hidden one is skipped)."""
        found = await self.js(
            f"(() => {{ const e = [...document.querySelectorAll({json.dumps(_label(label), ensure_ascii=False)})]"
            ".find(e => e.checkVisibility() && e.getBoundingClientRect().width > 0); if (!e) return false;"
            " document.querySelectorAll('[data-x=tgt]').forEach(x => x.removeAttribute('data-x'));"
            " e.setAttribute('data-x', 'tgt'); return true; })()")
        if not found:
            raise RuntimeError(f"no visible element labelled {label!r}")
        await self.click_at('[data-x="tgt"]')

    async def click_text(self, pattern: str, roles: str = "[role=button],[role=tab]") -> None:
        """Clicks the last button whose text matches the regular expression."""
        found = await self.js(
            f"(() => {{ const re = new RegExp({json.dumps(pattern, ensure_ascii=False)});"
            f" const b = [...document.querySelectorAll({json.dumps(roles)})].reverse()"
            ".find(b => re.test(b.textContent.replace(/[\\ue000-\\uf8ff]/g, '').trim())); if (!b) return false;"
            " document.querySelectorAll('[data-x=tgt]').forEach(x => x.removeAttribute('data-x'));"
            " b.setAttribute('data-x', 'tgt'); return true; })()")
        if not found:
            raise RuntimeError(f"no button matching {pattern!r}")
        await self.click_at('[data-x="tgt"]')

    async def type_into(self, label: str, text: str) -> None:
        await self.click_label(label)
        await self.cmd("Input.insertText", text=text)

    async def size(self, width: int, height: int, mobile: bool = False) -> None:
        await self.cmd("Emulation.setDeviceMetricsOverride", width=width, height=height,
                       deviceScaleFactor=2 if mobile else 1, mobile=mobile)

    async def shot(self, name: str, width: int = 1440, mobile: bool = False) -> Path:
        """A full-height screenshot at this width, then back to the desktop size."""
        await self.size(width, 900, mobile)
        await asyncio.sleep(1.2)
        h = await self.js("Math.max(document.documentElement.scrollHeight,"
                          " ...[...document.querySelectorAll('div')].map(d => d.scrollHeight))")
        await self.size(width, min(int(h or 900) + 40, 5000), mobile)
        await asyncio.sleep(1.0)
        data = (await self.cmd("Page.captureScreenshot", format="png"))["data"]
        path = self.out / f"{name}.png"
        path.write_bytes(base64.b64decode(data))
        await self.size(1440, 1000)
        await asyncio.sleep(0.6)
        return path

    async def page_errors(self) -> list[str]:
        return json.loads(await self.js("JSON.stringify(window.__errors || [])") or "[]")

    async def _failure_capture(self) -> None:
        try:
            (self.out / "fail.txt").write_text(await self.text(), encoding="utf-8")
            data = (await self.cmd("Page.captureScreenshot", format="png"))["data"]
            (self.out / "fail.png").write_bytes(base64.b64decode(data))
        except Exception:  # noqa: BLE001 - best effort on the way to a failure
            pass


def _label(label: str) -> str:
    return "[aria-label=" + json.dumps(label, ensure_ascii=False) + "]"


@dataclass
class Context:
    """What a check gets: the page, the app's URL, its database and a results list."""
    page: Page
    url: str
    db_path: Path
    out: Path
    results: list[dict] = field(default_factory=list)
    check_name: str = ""

    def check(self, name: str, ok: bool, note: str = "") -> bool:
        self.results.append({"check": self.check_name, "name": name, "ok": bool(ok), "note": note})
        print(("PASS " if ok else "FAIL ") + f"[{self.check_name}] {name}" + (f"  ({note})" if note else ""), flush=True)
        return bool(ok)

    def db(self, sql: str, *args) -> list[tuple]:
        con = sqlite3.connect(self.db_path)
        try:
            rows = con.execute(sql, args).fetchall()
            con.commit()  # a check may also change the database (e.g. end a demo, ADR 0048)
            return rows
        finally:
            con.close()

    def email(self, tag: str) -> str:
        return f"web-{tag}-{int(time.time() * 1000)}@example.com"

    # Steps many checks share -------------------------------------------------

    async def sign_up(self, email: str, demo: bool = True) -> None:
        p = self.page
        await p.goto(self.url)
        await p.wait_label("Email")
        await p.type_into("Email", email)
        await p.type_into("Password", PASSWORD)
        await p.click_label("Create account")
        await p.wait_for("[...document.querySelectorAll('[role=button]')].some(b => /Load the demo family/.test(b.textContent))", 40)
        await asyncio.sleep(1.5)
        if demo:
            await p.click_text("Load the demo family")
            try:
                await p.text_has("Adam Haddad", 20)
            except TimeoutError:  # the first tap can land while the card is still settling
                await p.click_text("Load the demo family")
                await p.text_has("Adam Haddad", 40)

    async def sign_in(self, email: str) -> None:
        p = self.page
        await p.goto(self.url)
        await p.wait_label("Email")
        await p.type_into("Email", email)
        await p.type_into("Password", PASSWORD)
        await p.click_label("Sign in")
        await p.wait_label("More", 40)
        await asyncio.sleep(1.5)

    async def sign_out(self) -> None:
        p = self.page
        await p.click_label("More")
        await asyncio.sleep(1.0)
        await p.click_text("^Sign out$")
        await p.wait_label("Email")

    async def ask(self, text: str, label: str = "Task for SPIDY", run: str = "Run") -> None:
        p = self.page
        await p.click_label(label)
        await p.cmd("Input.insertText", text=text)
        await asyncio.sleep(0.3)
        await p.click_label(run)
        await p.wait_for("!document.body.innerText.includes('SPIDY is working')", 40)
        await asyncio.sleep(1.5)


async def open_page(chrome: Chrome, out: Path):
    ws = await websockets.connect(chrome.page_url(), max_size=80_000_000)
    page = Page(ws, out)
    await page.setup()
    return ws, page
