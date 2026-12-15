"""Phase 2 Arabic web check: drive the real SPIDY web app (served by the backend) in
headless Chrome over CDP, exercise the Phase 2 flows and take screenshots.
Same needs as web_check_phase2.py; signs up its own synthetic account.
Usage: python docs/scripts/web_check_phase2_ar.py <out_dir> <chrome_exe>"""
import asyncio, base64, json, re, subprocess, sys, time, urllib.request
from pathlib import Path

import websockets

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
CHROME = sys.argv[2]
URL = "http://127.0.0.1:8001/"
PORT = 9333
PROFILE = OUT / "profile"
import builtins; _p = builtins.print; print = lambda *a, **k: _p(*a, **{**k, "flush": True})

proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={PROFILE}",
                         "--window-size=1440,1000", "--no-first-run", "--hide-scrollbars", "about:blank"])
for _ in range(50):
    try:
        targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
        page = next(t for t in targets if t["type"] == "page")
        break
    except Exception:
        time.sleep(0.3)

_id = 0
RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, note: str = "") -> None:
    RESULTS.append((name, ok, note))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({note})" if note else ""))


async def main():
    global _id
    async with websockets.connect(page["webSocketDebuggerUrl"], max_size=80_000_000) as ws:
        async def cmd(method, **params):
            global _id
            _id += 1
            my = _id
            await ws.send(json.dumps({"id": my, "method": method, "params": params}))
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("id") == my:
                    if "error" in msg:
                        raise RuntimeError(msg["error"])
                    return msg.get("result", {})

        async def js(expr):
            r = await cmd("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
            return r.get("result", {}).get("value")

        async def wait_for(expr, timeout=30):
            end = time.time() + timeout
            while time.time() < end:
                if await js(expr):
                    return True
                await asyncio.sleep(0.4)
            raise TimeoutError(expr)

        async def text_has(s, timeout=30):
            return await wait_for(f"document.body.innerText.includes({json.dumps(s)})", timeout)

        async def click_at(selector):
            box = await js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return null; e.scrollIntoView({{block: 'center'}}); const r = e.getBoundingClientRect(); return [r.x + r.width/2, r.y + r.height/2]; }})()")
            if not box:
                raise RuntimeError(f"not found: {selector}")
            for t in ("mousePressed", "mouseReleased"):
                await cmd("Input.dispatchMouseEvent", type=t, x=box[0], y=box[1], button="left", clickCount=1)
            await asyncio.sleep(0.3)

        async def click_label(label):
            await click_at(f'[aria-label={json.dumps(label, ensure_ascii=False)}]')

        async def click_text(pattern, roles="[role=button],[role=tab]"):
            found = await js(f"(() => {{ const re = new RegExp({json.dumps(pattern)}); const b = [...document.querySelectorAll({json.dumps(roles)})].reverse().find(b => re.test(b.textContent.replace(/[\ue000-\uf8ff]/g, '').trim())); if (!b) return false; b.setAttribute('data-x','tgt'); return true; }})()")
            if not found:
                raise RuntimeError(f"no button matching {pattern}")
            await click_at('[data-x="tgt"]')
            await js("document.querySelectorAll('[data-x=tgt]').forEach(e => e.removeAttribute('data-x'))")

        async def type_label(label, text, clear=False):
            await click_label(label)
            if clear:
                await js(f"(() => {{ const e = document.querySelector('[aria-label={json.dumps(label)[1:-1]}]'); e.select && e.select(); }})()")
            await cmd("Input.insertText", text=text)

        async def shot(name, width, mobile=False):
            await cmd("Emulation.setDeviceMetricsOverride", width=width, height=900, deviceScaleFactor=2 if mobile else 1, mobile=mobile)
            await asyncio.sleep(1.2)
            h = await js("Math.max(document.documentElement.scrollHeight, ...[...document.querySelectorAll('div')].map(d => d.scrollHeight))")
            await cmd("Emulation.setDeviceMetricsOverride", width=width, height=min(int(h) + 40, 5000), deviceScaleFactor=2 if mobile else 1, mobile=mobile)
            await asyncio.sleep(1.0)
            data = (await cmd("Page.captureScreenshot", format="png", captureBeyondViewport=False))["data"]
            (OUT / f"{name}.png").write_bytes(base64.b64decode(data))
            await cmd("Emulation.setDeviceMetricsOverride", width=1440, height=1000, deviceScaleFactor=1, mobile=False)
            await asyncio.sleep(0.6)
            print("shot", name)

        async def body():
            return await js("document.body.innerText")

        await cmd("Page.enable")
        await cmd("Runtime.enable")
        await cmd("Page.addScriptToEvaluateOnNewDocument", source="window.__errors=[];window.addEventListener('error',e=>window.__errors.push(String(e.message)));window.addEventListener('unhandledrejection',e=>window.__errors.push('rejection: '+String(e.reason)));")
        await cmd("Emulation.setDeviceMetricsOverride", width=1440, height=1000, deviceScaleFactor=1, mobile=False)
        await cmd("Page.navigate", url=URL)
        await wait_for("!!document.querySelector('[aria-label=\"Email\"]')")
        await type_label("Email", f"p2ui{int(time.time())}@example.com")
        await type_label("Password", "correct horse battery")
        await click_label("Create account")
        await wait_for("[...document.querySelectorAll('[role=button]')].some(b => /Load the demo family/.test(b.textContent))", 40)
        await click_text("Load the demo family")
        await text_has("Adam Haddad", 40)
        await text_has("Coming up this week", 20)
        await asyncio.sleep(2)
        check("home shows the 7-day calendar", "Coming up this week" in await body())
        check("rail has six tabs", await js("document.querySelectorAll('[role=tab]').length") >= 6)
        await shot("p2-01-home-web", 1440)

        await click_label("More")
        await text_has("What SPIDY remembers")
        # ---- Arabic
        await click_text("^العربية$")
        await asyncio.sleep(2)
        await click_label("الخطة")
        await asyncio.sleep(1.5)
        await shot("p2-15-plan-arabic-web", 1440)
        await click_label("المال")
        await asyncio.sleep(1.5)
        check("Arabic money screen", "حسب الفئة" in await body())
        await shot("p2-16-money-arabic-mobile", 412, mobile=True)
        await shot("p2-18-home-arabic-mobile-pre", 412, mobile=True)
        await click_label("المحادثة")
        await asyncio.sleep(1.5)
        await shot("p2-17-chat-arabic-web", 1440)
        await click_label("المستندات")
        await asyncio.sleep(1.5)
        await shot("p2-19-vault-arabic-web", 1440)
        await click_label("المزيد")
        await asyncio.sleep(1.5)
        await shot("p2-20-more-arabic-mobile", 412, mobile=True)

        errors = await js("JSON.stringify(window.__errors || [])")
        check("no page errors", errors == "[]", errors[:300])


try:
    asyncio.run(main())
finally:
    proc.terminate()
    print("SUMMARY", sum(ok for _, ok, _ in RESULTS), "/", len(RESULTS))
