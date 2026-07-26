import asyncio
from playwright.async_api import async_playwright
from playwright_stealth import Stealth

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            channel="chrome",
            args=[
                "--no-sandbox", 
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu"
            ]
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800}
        )
        page = await context.new_page()
        try:
            await Stealth().apply_stealth_async(page)
        except Exception:
            pass
            
        # Intercept and log ALL fetch/xhr responses to see the exact data load
        def handle_response(response):
            url = response.url
            if response.request.resource_type in ["xhr", "fetch"]:
                print(f"[XHR/Fetch] {response.status}: {url}")
                
        page.on("response", handle_response)
        
        print("Navigating to Unstop Jobs...")
        try:
            await page.goto("https://unstop.com/jobs", wait_until="domcontentloaded", timeout=45000)
            print("Page loaded. Sleeping 10s...")
            await asyncio.sleep(10)
            
            # Scroll down to trigger more lazy loading / API requests
            print("Scrolling down...")
            for _ in range(5):
                await page.mouse.wheel(0, 800)
                await asyncio.sleep(3)
                
            print("Finished scrolling. Sleeping 5s...")
            await asyncio.sleep(5)
        except Exception as e:
            print(f"Navigation error: {e}")
            
        await browser.close()

if __name__ == '__main__':
    asyncio.run(main())
