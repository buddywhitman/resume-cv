import asyncio
from playwright.async_api import async_playwright
from playwright_stealth import Stealth

async def main():
    async with async_playwright() as p:
        # Launch using the real Google Chrome channel to bypass Cloudflare/Akamai bot walls!
        browser = await p.chromium.launch(
            headless=True, 
            channel="chrome",
            args=["--no-sandbox", "--disable-setuid-sandbox"]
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
            
        print("Navigating to Unstop Jobs...")
        try:
            # Let it wait up to 10 seconds after loaded
            await page.goto("https://unstop.com/jobs", wait_until="domcontentloaded", timeout=45000)
            print("Page loaded. Sleeping to let loader page pass...")
            await asyncio.sleep(10)
        except Exception as e:
            print(f"Page load warning: {e}")
            
        # Take a screenshot
        try:
            await page.screenshot(path="unstop_jobs.png")
            print("Screenshot saved to unstop_jobs.png")
        except Exception as se:
            print(f"Screenshot failed: {se}")
            
        # Print some info about the cards
        try:
            cards = await page.evaluate("""
                () => {
                    const results = [];
                    // Look for job titles or link tags containing jobs
                    document.querySelectorAll('a').forEach(a => {
                        const text = a.innerText.trim();
                        if (text.length > 5 && a.href.includes('/jobs/')) {
                            results.push({ text, href: a.href });
                        }
                    });
                    
                    // Also query general job cards
                    const cardElements = document.querySelectorAll('.job-card, .opportunity-card, .card');
                    cardElements.forEach(card => {
                        const titleEl = card.querySelector('h2, h3, .title, .job-title');
                        const compEl = card.querySelector('.company, .company-name, .sub-title');
                        const linkEl = card.querySelector('a');
                        if (titleEl && linkEl) {
                            results.push({
                                text: `${titleEl.innerText.trim()} @ ${compEl ? compEl.innerText.trim() : 'Unknown'}`,
                                href: linkEl.href
                            });
                        }
                    });
                    return results;
                }
            """)
            print(f"Found {len(cards)} job links:")
            for c in cards[:25]:
                print(f" - {c['text']} -> {c['href']}")
        except Exception as ee:
            print(f"Evaluation failed: {ee}")
            
        await browser.close()

if __name__ == '__main__':
    asyncio.run(main())
