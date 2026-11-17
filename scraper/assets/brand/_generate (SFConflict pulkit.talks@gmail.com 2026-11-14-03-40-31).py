"""One-off generator for the brand asset exports in this directory. Run manually
(`python _generate.py`) after `playwright install chromium` - not wired into CI or the
app; the exported files are the deliverable, not this script."""
import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

HERE = Path(__file__).parent

FAVICON_SVG = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
               "<g transform='rotate(-4 16 16)'>"
               "<rect x='4' y='5' width='24' height='23' fill='#14110F'/>"
               "<rect x='2.5' y='3' width='24' height='23' fill='#CCFF33' stroke='#14110F' stroke-width='2.5'/>"
               "<text x='14.5' y='21.5' font-family='Georgia,serif' font-size='19' font-weight='bold' "
               "fill='#14110F' text-anchor='middle'>E</text></g></svg>")

ICON_SIZES = [16, 32, 48, 180, 192, 512]


async def main():
    (HERE / "icon.svg").write_text(FAVICON_SVG, encoding="utf-8")

    async with async_playwright() as p:
        browser = await p.chromium.launch()

        # Icon mark at every size a browser/OS/app-manifest realistically asks for.
        for size in ICON_SIZES:
            page = await browser.new_page(viewport={"width": size, "height": size}, device_scale_factor=1)
            await page.set_content(
                f'<style>*{{margin:0}}body{{width:{size}px;height:{size}px}}</style>{FAVICON_SVG}')
            await page.locator("svg").screenshot(path=str(HERE / f"icon-{size}.png"), omit_background=True)
            await page.close()
        # apple-touch-icon wants an opaque (non-transparent) background by convention.
        page = await browser.new_page(viewport={"width": 180, "height": 180}, device_scale_factor=1)
        await page.set_content(
            f'<style>*{{margin:0}}body{{width:180px;height:180px;background:#FFF9EC}}</style>{FAVICON_SVG}')
        await page.locator("body").screenshot(path=str(HERE / "apple-touch-icon-180.png"))
        await page.close()

        # Full wordmark, light- and dark-background variants, at high device scale for
        # crisp use at any size up to real print/large-display resolution.
        page = await browser.new_page(viewport={"width": 900, "height": 400}, device_scale_factor=3)
        await page.goto(f"file:///{(HERE / '_render_harness.html').as_posix()}")
        await page.wait_for_timeout(400)  # webfont load
        await page.locator("#light").screenshot(path=str(HERE / "wordmark-light.png"))
        await page.locator("#dark").screenshot(path=str(HERE / "wordmark-dark.png"))
        await page.close()

        await browser.close()

    # favicon.ico: a real multi-resolution ICO (16/32/48), not just a renamed PNG.
    from PIL import Image
    imgs = [Image.open(HERE / f"icon-{s}.png") for s in (16, 32, 48)]
    imgs[0].save(HERE / "favicon.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48)],
                 append_images=imgs[1:])

    print("done:", sorted(p.name for p in HERE.glob("*.png")) + ["favicon.ico", "icon.svg"])


if __name__ == "__main__":
    asyncio.run(main())
