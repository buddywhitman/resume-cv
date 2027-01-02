"""Browser E2E: what a fund watches never reaches an analytics host.

Opens a watchlist, a name and a comparison in the workspace against a stub PostHog host and
fails if any request to an analytics host carries one of the test tickers, in its URL or body.
The stub library does what the real one does that matters here: sends every click with the text
of its element, every page view with the full URL, all through the page's own `before_send`.
Set POSTHOG_ARRAY_JS=<file> to run the same checks against a downloaded copy of the real library.

Run: python tests/test_intel_privacy_e2e.py
"""
import asyncio
import base64
import gzip
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = int(os.environ.get("PRIVACY_E2E_PORT", "8098"))
BASE = f"http://localhost:{PORT}"
HOST = "https://ph.stub.test"
TICKERS = ["ZZQA", "ZZQB", "ZZQC"]
STUB = r"""
(function(){ var q = window.posthog, a = q._i[0], cfg = a[1];
  function send(name, props){
    var ev = { event: name, properties: Object.assign({ $current_url: location.href, $host: location.host }, props || {}),
               $set_once: { $initial_current_url: location.href } };
    ev = cfg.before_send ? cfg.before_send(ev) : ev; if (!ev) return;
    fetch(cfg.api_host + "/e/", { method: "POST", mode: "no-cors", body: JSON.stringify(ev) }); }
  var ph = { capture: send, identify: function(){}, register_once: function(){}, setPersonProperties: function(){}, set_config: function(){},
    startSessionRecording: function(){ window.__rec = true; }, stopSessionRecording: function(){ window.__rec = false; }, getFeatureFlag: function(){}, onFeatureFlags: function(){} };
  window.posthog = ph; window.__rec = !cfg.disable_session_recording;
  document.addEventListener("click", function(e){ send("$autocapture", { $el_text: (e.target.textContent || "").slice(0, 400) }); }, true);
  var push = history.pushState; history.pushState = function(){ push.apply(history, arguments); send("$pageview"); };
  send("$pageview"); cfg.loaded(ph); })();
"""


def readable(req) -> str:
    """Everything a request to an analytics host says, unpacked the ways the real library packs it."""
    raw = req.post_data_buffer or b""
    out = [urllib.parse.unquote(req.url), raw.decode("latin-1")]
    try:
        out.append(gzip.decompress(raw).decode("utf-8", "replace"))
    except Exception:
        pass
    form = urllib.parse.parse_qs(raw.decode("latin-1")).get("data")
    if form:
        try:
            out.append(base64.b64decode(form[0]).decode("utf-8", "replace"))
        except Exception:
            pass
    return urllib.parse.unquote(" ".join(out)).upper()


async def main():
    env = {**os.environ, "ENABLE_DEV_BYPASS": "true", "ADMIN_EMAIL": "e2e-owner@test.local",
           "ADMIN_PASSWORD": "e2e-test-password", "POSTHOG_KEY": "phc_stub", "POSTHOG_HOST": HOST}
    proc = subprocess.Popen([sys.executable, str(Path(__file__).parent.parent / "dashboard.py"), "--port", str(PORT)], env=env)
    lib = os.environ.get("POSTHOG_ARRAY_JS")
    script = Path(lib).read_text() if lib else STUB
    sent = []
    try:
        wait_listening(PORT, proc)
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            ctx = await browser.new_context(viewport={"width": 1440, "height": 900}, bypass_csp=True,
                                            # The real library sends nothing for a headless browser.
                                            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
            await ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', { get: () => false });Object.defineProperty(navigator, 'userAgentData', { get: () => undefined })")
            await ctx.add_init_script("localStorage.setItem('guaq.ia.wizskip','1');localStorage.setItem('guaq.consent','granted')")

            async def third_party(route):
                r = route.request
                if r.url.startswith(BASE):
                    if r.method == "POST" and "/api/intel/settings" in r.url:
                        await asyncio.sleep(0.9)        # a slow save: the next name is typed before it lands
                    return await route.continue_()
                sent.append(readable(r))
                if "array.js" in r.url:
                    return await route.fulfill(content_type="text/javascript", body=script,
                                               headers={"Access-Control-Allow-Origin": "*"})
                await route.fulfill(status=200, content_type="application/json", body="{}",
                                    headers={"Access-Control-Allow-Origin": "*"})
            await ctx.route("**/*", third_party)
            page = await ctx.new_page()
            if os.environ.get("PRIVACY_DEBUG"):
                page.on("console", lambda m: print("console:", m.text[:300]))
                page.on("pageerror", lambda e: print("pageerror:", str(e)[:300]))
            # Start with no list: names left by an earlier run hid that adding three quickly kept only the last.
            r = await ctx.request.post(f"{BASE}/api/intel/settings", data={"clerk_id": "dev_admin", "settings": {}})
            assert r.ok, await r.text()
            q = "%7C".join("T%3A" + t for t in TICKERS)
            await page.goto(f"{BASE}/?e2e_bypass=1&view=intel#intel/compare?t.q={q}", wait_until="domcontentloaded")
            await page.wait_for_selector("#intelScreen", timeout=20000)
            await page.wait_for_function("window.posthog && window.posthog.capture && !window.posthog._i || window.posthog && window.posthog.__loaded", timeout=20000)
            await page.wait_for_timeout(1500)
            # A comparison, a watchlist and one name, typed and clicked as a person would.
            for tab, field in (("compare", "#iaCmpIn"), ("watchlist", "#iaWlIn")):
                await page.evaluate(f"location.hash = '#intel/{tab}?t.q=T:{TICKERS[0]}'")
                await page.wait_for_timeout(700)
                box = page.locator(f"#intelScreen section[data-itab='{tab}'] input[type=text], #intelScreen section[data-itab='{tab}'] input:not([type])").first
                if await box.count():
                    for t in TICKERS:
                        await box.fill(t)
                        await box.press("Enter")
                        await page.wait_for_timeout(300)
                for chip in await page.locator("#intelScreen .ia-chip, #intelScreen .ia-tag, #intelScreen button").filter(has_text="ZZQ").all():
                    try:
                        await chip.click(timeout=800)
                    except Exception:
                        pass
            try:
                await page.wait_for_function("t => t.every(x => document.querySelector('#iaWlBody').textContent.includes(x))", arg=TICKERS, timeout=10000)
            except Exception:
                raise AssertionError("names added one after another are missing from the watchlist: " + await page.evaluate("document.querySelector('#iaWlBody').textContent"))
            recording = await page.evaluate("window.posthog.sessionRecordingStarted ? window.posthog.sessionRecordingStarted() : window.__rec")
            assert not recording, "session replay is running in the workspace"
            # An error that quotes the name, and an event raised by our own code.
            await page.evaluate("""() => { window.posthog.capture('$exception', { $exception_list: [{ type: 'Error',
                value: 'No company in the index is mapped to ticker ZZQA' }] });
                window.posthog.capture('probe', { $referrer: 'https://x.test/#intel/name?t.q=T:ZZQB',
                  nested: [{ url: '/api/intel/series?entity=T:ZZQC&days=30' }] }); }""")
            await page.wait_for_timeout(4500 if lib else 800)
            if os.environ.get("PRIVACY_DEBUG"):
                print("state", await page.evaluate("JSON.stringify({l: posthog.__loaded, cap: posthog.is_capturing && posthog.is_capturing(), ua: navigator.userAgent, wd: navigator.webdriver})"))
            await page.close(run_before_unload=True)
            await browser.close()
        if os.environ.get("PRIVACY_DEBUG"):
            print("\n".join(x[-1500:] for x in sent))
        assert any("PROBE" in s for s in sent), "no analytics request was captured"
        assert any("WORKSPACE_ACTION" in s for s in sent), "tab counts stopped being sent"
        for s in sent:
            for t in TICKERS:
                assert t not in s, f"{t} left the workspace in an analytics request: ...{s[max(0, s.find(t) - 160):s.find(t) + 40]}"
        assert not any("CLARITY.MS" in s for s in sent), "Clarity loaded in the workspace"
        print(f"[OK] {len(sent)} third-party requests, none names a watched company")
    finally:
        proc.terminate()
        proc.wait(timeout=15)


if __name__ == "__main__":
    asyncio.run(main())
