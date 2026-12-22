// Judge-journey check: drives a real browser through the path a judge takes on the
// public demo, and fails on any step that does not show what it should, on any
// resource the Content-Security-Policy blocks, and on any uncaught page error.
//
// No dependencies: it talks to Chrome or Edge over the DevTools protocol (Node 22+).
//
//   node e2e/judge-journey.mjs http://127.0.0.1:8002
//   node e2e/judge-journey.mjs https://spidy-personal.sugas-aitech.in --out result.json
//
// Options: --browser <path to chrome or msedge>  (or SPIDY_E2E_BROWSER)
//          --port <devtools port, default 9334>  --out <json file>  --headed
//
// It uses the synthetic demo family only. Against the live site it makes one AI
// request and approves one renewal pack in that throwaway demo family.
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const args = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : fallback;
};
const URL_ = args.find((a) => /^https?:\/\//.test(a)) || "http://127.0.0.1:8081";
const PORT = Number(opt("port", 9334));
const OUT = opt("out");
const HEADED = args.includes("--headed");
const MEMBER = opt("member", "Omar");

function findBrowser() {
  const given = opt("browser", process.env.SPIDY_E2E_BROWSER);
  if (given) return given;
  const known = [
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
  ];
  const hit = known.find((p) => existsSync(p));
  if (!hit) throw new Error("No Chrome or Edge found: pass --browser <path>");
  return hit;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
function check(name, ok, detail = "") {
  results.push({ name, ok: Boolean(ok), detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  (${detail})` : ""}`);
  return ok;
}

// ---- DevTools protocol ----
let ws;
let seq = 0;
const waiting = new Map();
const events = { csp: [], errors: [] };
function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++seq;
    waiting.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
}
async function evaluate(expression) {
  const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result.value;
}
const bodyText = () => evaluate("document.body ? document.body.innerText : ''");
async function waitForText(texts, timeoutMs = 20000) {
  const want = [].concat(texts);
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    // Case-insensitive: some headings are shown in capitals, which innerText reflects.
    const t = (await bodyText().catch(() => "")).toLowerCase();
    const found = want.find((w) => t.includes(w.toLowerCase()));
    if (found) return found;
    await sleep(400);
  }
  return null;
}
// Clicks the visible control whose label or text matches; returns true when clicked.
const click = (label) =>
  evaluate(`(() => {
    const want = ${JSON.stringify(label)};
    const nodes = [...document.querySelectorAll('[role=button],[role=link],[role=tab],button,a')];
    const vis = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
    const text = (el) => (el.innerText || '').trim();
    const hit = nodes.find((el) => vis(el) && (el.getAttribute('aria-label') === want || text(el) === want))
      || nodes.find((el) => vis(el) && ((el.getAttribute('aria-label') || '').startsWith(want) || text(el).startsWith(want)));
    if (!hit) return false;
    hit.scrollIntoView({ block: 'center' });
    hit.click();
    return true;
  })()`);
// Types into a React Native Web text field so React sees the change.
const type = (label, value) =>
  evaluate(`(() => {
    const el = document.querySelector('[aria-label=${JSON.stringify(label)}]');
    if (!el) return false;
    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, ${JSON.stringify(value)});
    el.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
  })()`);

async function main() {
  // Headers first: the policy itself must be served with the page.
  const head = await fetch(URL_, { redirect: "follow" });
  const csp = head.headers.get("content-security-policy") || "";
  check("Page is served", head.ok, `HTTP ${head.status}`);
  check("Content-Security-Policy is sent", csp.includes("default-src"), csp ? "present" : "missing");
  check("Page refuses to be framed", /frame-ancestors 'none'/.test(csp) || head.headers.get("x-frame-options") === "DENY");

  const profile = mkdtempSync(join(tmpdir(), "spidy-e2e-"));
  const browser = spawn(
    findBrowser(),
    [
      ...(HEADED ? [] : ["--headless=new"]),
      `--remote-debugging-port=${PORT}`,
      `--user-data-dir=${profile}`,
      "--no-first-run",
      "--disable-sync",
      "--window-size=1280,900",
      "about:blank",
    ],
    { stdio: "ignore" },
  );
  try {
    let page;
    for (let i = 0; i < 50 && !page; i++) {
      await sleep(200);
      const list = await fetch(`http://127.0.0.1:${PORT}/json`).then((r) => r.json()).catch(() => []);
      page = list.find((t) => t.type === "page");
    }
    if (!page) throw new Error(`browser did not open DevTools on port ${PORT}`);
    ws = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise((r, j) => ((ws.onopen = r), (ws.onerror = j)));
    ws.onmessage = (m) => {
      const msg = JSON.parse(m.data);
      if (msg.id && waiting.has(msg.id)) {
        const w = waiting.get(msg.id);
        waiting.delete(msg.id);
        msg.error ? w.reject(new Error(msg.error.message)) : w.resolve(msg.result);
      } else if (msg.method === "Runtime.exceptionThrown") {
        events.errors.push(msg.params.exceptionDetails.exception?.description?.split("\n")[0] || msg.params.exceptionDetails.text);
      } else if (msg.method === "Runtime.consoleAPICalled" && msg.params.type === "error") {
        const line = msg.params.args.map((a) => a.value ?? a.description ?? "").join(" ");
        if (/Content.Security.Policy|Refused to/i.test(line)) events.csp.push(line.slice(0, 200));
      } else if (msg.method === "Log.entryAdded" && /Content.Security.Policy|Refused to/i.test(msg.params.entry.text)) {
        events.csp.push(msg.params.entry.text.slice(0, 200));
      }
    };
    await send("Page.enable");
    await send("Runtime.enable");
    await send("Log.enable");
    // Catches every blocked resource, including ones the console does not report.
    await send("Page.addScriptToEvaluateOnNewDocument", {
      source: "window.__csp=[];document.addEventListener('securitypolicyviolation',e=>window.__csp.push(e.violatedDirective+' '+(e.blockedURI||'inline')));",
    });
    await send("Page.navigate", { url: URL_ });

    // 1. The demo family opens with no sign-in.
    check("Home opens", await waitForText("Ask SPIDY", 40000));
    if (await waitForText("Skip tour", 3000)) await click("Skip tour");
    // The judge demo loads the family at once; a local dev server offers a button.
    if (await click("Load the demo family")) await sleep(500);
    check("Synthetic demo family is shown", await waitForText(MEMBER, 20000));

    // 2. Meet the agents explains the team.
    check("Meet the agents opens", (await click("Meet the agents")) && (await waitForText("How a request works")));
    check("Agents page lists the safety agent", await waitForText("Guardian", 3000));
    await click("Close");
    await sleep(600);

    // 3. A real request: SPIDY plans and stops for approval.
    const ask = `Sort out ${MEMBER}'s renewals`;
    check("Request typed into Ask SPIDY", await type("Task for SPIDY", ask));
    await sleep(300);
    await click("Run");
    const card = await waitForText(["Approve with this device", "Approve with a passkey", "One tap"], 60000);
    check("SPIDY stops for approval before acting", card, card || "no approval card");

    // 4. Approve on this device; SPIDY carries it out once and reads it back.
    if (card === "Approve with this device") {
      await click("Approve with this device");
      const done = await waitForText(["Approved. SPIDY prepared the pack.", "Approved. SPIDY carried it out.", "Done ·"], 30000);
      check("Approved action is carried out", done, done || "no result");
      check("Result is read back and checked", await waitForText(["Checked: read back", "matches your approval"], 10000));
    } else {
      check("Approved action is carried out", false, `card needs "${card}", not a device approval`);
    }

    // 5. Nothing was blocked, nothing crashed.
    const blocked = [...events.csp, ...(await evaluate("window.__csp || []"))];
    check("No resource blocked by the Content-Security-Policy", blocked.length === 0, blocked.slice(0, 5).join(" | "));
    check("No uncaught page errors", events.errors.length === 0, events.errors.slice(0, 3).join(" | "));
  } finally {
    try {
      ws?.close();
    } catch {}
    browser.kill();
    await sleep(800);
    try {
      rmSync(profile, { recursive: true, force: true });
    } catch {}
  }
}

main()
  .catch((e) => check("Journey ran to the end", false, e.message))
  .finally(() => {
    const failed = results.filter((r) => !r.ok).length;
    const summary = { url: URL_, ranAt: new Date().toISOString(), passed: results.length - failed, failed, results };
    if (OUT) writeFileSync(OUT, JSON.stringify(summary, null, 1));
    console.log(`\n${summary.passed} passed, ${failed} failed`);
    process.exitCode = failed ? 1 : 0;
  });
