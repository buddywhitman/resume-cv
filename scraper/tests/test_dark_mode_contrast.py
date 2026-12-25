"""The referral pitch section's three step cards (.trio.plain .card) sit inside a
section with a fixed lime background (color:var(--ink), correctly dark against lime),
but the cards themselves swap to var(--surface), which DOES flip dark in dark mode -
without overriding the inherited ink text color, the cards rendered near-black text on
a near-black background (docs/landing.png). Real browser only: computed color is a
cascade/inheritance result no static template assertion can verify.
"""
import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8093
BASE_URL = f"http://localhost:{PORT}/"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"


async def test_dark_mode_contrast():
    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
    wait_listening(PORT, proc)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1440, "height": 900})
            await page.goto(BASE_URL, wait_until="networkidle")

            await page.evaluate("document.documentElement.setAttribute('data-theme', 'dark')")
            await page.wait_for_timeout(150)

            colors = await page.evaluate("""() => {
                const card = document.querySelector('.trio .card');
                const h3 = card.querySelector('h3');
                function toRgb(s) {
                    const m = s.match(/\\d+/g).map(Number);
                    return m;
                }
                return {
                    bg: toRgb(getComputedStyle(card).backgroundColor),
                    text: toRgb(getComputedStyle(h3).color),
                };
            }""")

            def luminance(rgb):
                def chan(c):
                    c = c / 255
                    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
                r, g, b = [chan(c) for c in rgb]
                return 0.2126 * r + 0.7152 * g + 0.0722 * b

            l_bg = luminance(colors["bg"])
            l_text = luminance(colors["text"])
            lighter, darker = max(l_bg, l_text), min(l_bg, l_text)
            contrast = (lighter + 0.05) / (darker + 0.05)
            print(f"  dark-mode card bg={colors['bg']} text={colors['text']} contrast={contrast:.2f}:1")
            # WCAG AA for normal text is 4.5:1; this was ~1.05:1 before the fix
            # (near-identical near-black-on-near-black).
            assert contrast >= 4.5, f"contrast {contrast:.2f}:1 fails WCAG AA (need >= 4.5:1)"
            print("  [OK] Dark-mode referral card text meets WCAG AA contrast.")

            # Popovers only show on hover or a tap, so no page sweep ever read them: "Your asks"
            # was black text on a black card. Put each kind on the page and read it in dark mode.
            worst = await page.evaluate("""() => {
                const rgb = s => (s.match(/[\\d.]+/g) || []).map(Number);
                const lum = c => { const [r, g, b] = c.slice(0, 3).map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
                const bgOf = el => { for (; el; el = el.parentElement) { const c = rgb(getComputedStyle(el).backgroundColor); if (c.length === 3 || c[3] > 0.5) return c; } return [20, 17, 15]; };
                const host = document.createElement('div');
                host.innerHTML = '<span class="asks-wrap open"><span class="asks-pop"><b>Your asks</b><span class="asks-row ok"><i>y</i>Level</span><span class="asks-row no"><i>n</i>City</span><span class="asks-row na"><i>?</i>Visa</span></span></span>' +
                    '<div class="sortmenu" role="menu"><button type="button" role="menuitem">Newest</button></div>' +
                    '<div class="acct-pop"><a href="#">Account</a></div>';
                document.body.appendChild(host);
                const out = [];
                host.querySelectorAll('.asks-pop, .asks-pop *, .sortmenu button, .acct-pop a').forEach(el => {
                    if (!Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim())) return;
                    const a = lum(rgb(getComputedStyle(el).color)), b = lum(bgOf(el));
                    out.push([(Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), el.textContent.trim().slice(0, 30)]);
                });
                host.remove();
                return out.sort((x, y) => x[0] - y[0])[0];
            }""")
            print(f"  dark-mode popovers: lowest contrast {worst[0]:.2f}:1 ({worst[1]!r})")
            assert worst[0] >= 3.0, f"popover text is unreadable in dark mode: {worst}"

            await page.close()
            await browser.close()
        print("\n[OK] DARK MODE CONTRAST VERIFIED")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(test_dark_mode_contrast())
