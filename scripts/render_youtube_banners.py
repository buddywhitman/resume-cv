import asyncio
import os
from pathlib import Path
from playwright.async_api import async_playwright

HERE = Path(__file__).parent.parent / "scraper" / "assets" / "brand"
DOWNLOADS = Path(os.path.expanduser("~")) / "Downloads"

HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,800&family=Hanken+Grotesk:wght@500&display=swap" rel="stylesheet">
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  width: 2560px;
  height: 1440px;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}
body.banner-dark {
  background: #14110F;
  color: #FFF9EC;
}
body.banner-light {
  background: #FFF9EC;
  color: #14110F;
}
.logo {
  font-family: 'Bricolage Grotesque', sans-serif;
  font-weight: 800;
  display: flex;
  align-items: baseline;
  gap: 0;
  letter-spacing: -0.04em;
  white-space: nowrap;
}
.logo .emp-box {
  background: #CCFF33;
  color: #14110F;
  border: 12px solid #14110F;
  padding: 0 28px;
  box-shadow: 12px 12px 0 #14110F;
  transform: rotate(-4deg);
  display: inline-block;
  margin-right: -4px;
  line-height: 1.1;
  font-size: 160px;
}
.banner-dark .logo .emp-box {
  border-color: #14110F;
  box-shadow: 12px 12px 0 #000000;
}
.logo .emp-text {
  text-transform: lowercase;
  font-size: 154px;
  margin-left: 6px;
  line-height: 1;
}
.banner-light .logo .emp-text {
  color: #14110F;
}
.banner-dark .logo .emp-text {
  color: #FFF9EC;
}
.logo-by {
  font-family: 'Hanken Grotesk', system-ui, sans-serif;
  font-size: 82px;
  font-weight: 500;
  letter-spacing: 0;
  margin-left: 48px;
  white-space: nowrap;
}
.banner-light .logo-by {
  color: #14110F;
  opacity: 0.65;
}
.banner-dark .logo-by {
  color: #FFF9EC;
  opacity: 0.65;
}
</style>
</head>
<body class="{theme}">
  <div class="logo">
    <span class="emp-box">E</span><span class="emp-text">mployed</span>
    <span class="logo-by">by Guaq AI</span>
  </div>
</body>
</html>"""

async def render():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        
        # 1. Dark Mode Banner (2560x1440)
        page_dark = await browser.new_page(viewport={"width": 2560, "height": 1440}, device_scale_factor=1)
        await page_dark.set_content(HTML_TEMPLATE.replace("{theme}", "banner-dark"))
        # Wait for web fonts to load
        await page_dark.wait_for_function("document.fonts.status === 'loaded'")
        await page_dark.wait_for_timeout(500)
        
        dark_brand = HERE / "youtube-banner-dark-2560x1440.png"
        dark_dl = DOWNLOADS / "youtube-banner-dark-2560x1440.png"
        await page_dark.screenshot(path=str(dark_brand))
        await page_dark.screenshot(path=str(dark_dl))
        print("Generated Dark Banner:", dark_brand)
        await page_dark.close()

        # 2. Light Mode Banner (2560x1440)
        page_light = await browser.new_page(viewport={"width": 2560, "height": 1440}, device_scale_factor=1)
        await page_light.set_content(HTML_TEMPLATE.replace("{theme}", "banner-light"))
        await page_light.wait_for_function("document.fonts.status === 'loaded'")
        await page_light.wait_for_timeout(500)
        
        light_brand = HERE / "youtube-banner-light-2560x1440.png"
        light_dl = DOWNLOADS / "youtube-banner-light-2560x1440.png"
        await page_light.screenshot(path=str(light_brand))
        await page_light.screenshot(path=str(light_dl))
        print("Generated Light Banner:", light_brand)
        await page_light.close()

        # 3. Dark Mode Banner (1366x768)
        page_dark_1366 = await browser.new_page(viewport={"width": 1366, "height": 768}, device_scale_factor=1)
        scale_1366 = 1366 / 2560
        html_1366 = HTML_TEMPLATE.replace("width: 2560px;", "width: 1366px;").replace("height: 1440px;", "height: 768px;")
        html_1366 = html_1366.replace("12px solid", f"{round(12*scale_1366, 1)}px solid")
        html_1366 = html_1366.replace("12px 12px 0", f"{round(12*scale_1366, 1)}px {round(12*scale_1366, 1)}px 0")
        html_1366 = html_1366.replace("padding: 0 28px;", f"padding: 0 {round(28*scale_1366, 1)}px;")
        html_1366 = html_1366.replace("font-size: 160px;", f"font-size: {round(160*scale_1366, 1)}px;")
        html_1366 = html_1366.replace("font-size: 154px;", f"font-size: {round(154*scale_1366, 1)}px;")
        html_1366 = html_1366.replace("font-size: 82px;", f"font-size: {round(82*scale_1366, 1)}px;")
        html_1366 = html_1366.replace("margin-left: 48px;", f"margin-left: {round(48*scale_1366, 1)}px;")
        
        await page_dark_1366.set_content(html_1366.replace("{theme}", "banner-dark"))
        await page_dark_1366.wait_for_function("document.fonts.status === 'loaded'")
        await page_dark_1366.wait_for_timeout(400)
        await page_dark_1366.screenshot(path=str(HERE / "youtube-banner-dark-1366x768.png"))
        await page_dark_1366.screenshot(path=str(DOWNLOADS / "youtube-banner-dark-1366x768.png"))
        print("Generated Dark Banner 1366x768")
        await page_dark_1366.close()

        # 4. Light Mode Banner (1366x768)
        page_light_1366 = await browser.new_page(viewport={"width": 1366, "height": 768}, device_scale_factor=1)
        await page_light_1366.set_content(html_1366.replace("{theme}", "banner-light"))
        await page_light_1366.wait_for_function("document.fonts.status === 'loaded'")
        await page_light_1366.wait_for_timeout(400)
        await page_light_1366.screenshot(path=str(HERE / "youtube-banner-light-1366x768.png"))
        await page_light_1366.screenshot(path=str(DOWNLOADS / "youtube-banner-light-1366x768.png"))
        print("Generated Light Banner 1366x768")
        await page_light_1366.close()

        await browser.close()

if __name__ == "__main__":
    asyncio.run(render())
