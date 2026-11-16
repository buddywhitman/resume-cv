// HTML -> PDF with headless Chromium, plus how full the single page is.
// usage: node render.js resume.html resume.pdf A4|Letter <page height mm>
// prints {"pages": n, "fill": content height / page height}
const fs = require('fs');
const path = require('path');

(async () => {
  const [, , htmlPath, pdfPath, format, pageHmm] = process.argv;
  let chromium;
  try { ({ chromium } = require('playwright')); } catch (e) { ({ chromium } = require('playwright-core')); }
  const opts = fs.existsSync('/opt/pw-browsers/chromium') && !process.env.PLAYWRIGHT_BROWSERS_PATH ? {} : {};
  const browser = await chromium.launch(opts);
  const page = await browser.newPage();
  await page.goto('file://' + path.resolve(htmlPath));
  await page.emulateMedia({ media: 'print' });
  const pxPerMm = 96 / 25.4;
  const contentPx = await page.evaluate(() => document.getElementById('page').getBoundingClientRect().height);
  const fill = contentPx / (parseFloat(pageHmm) * pxPerMm);
  // tagged: writes the structure tree (headings, lists, links, reading order) that screen readers and some résumé parsers use
  await page.pdf({ path: pdfPath, format, printBackground: true, margin: { top: 0, right: 0, bottom: 0, left: 0 }, preferCSSPageSize: true, tagged: true });
  await browser.close();
  const pages = Math.max(1, Math.ceil(fill - 0.0005));
  console.log(JSON.stringify({ pages, fill: Math.round(fill * 1000) / 1000 }));
})().catch((e) => { console.error(String(e)); process.exit(1); });
