/* The app shell's logo used to be `<a href="#">` - a link that went nowhere. It now
 * points at /feed (a real served route, see APP_SCREEN_PATHS in dashboard.py) and the
 * global click delegate turns a plain click into an SPA screen swap.
 *
 * The interesting part is what it must NOT swallow. preventDefault() on every click
 * would break ctrl/cmd-click and middle-click - "open in a new tab" is how people keep
 * the feed open while reading something else, and silently doing nothing there reads as
 * a broken link. So the branch is exercised here against the real source: the branch is
 * cut out of dashboard_template.html at run time, never a copy, so this cannot pass
 * against logic that has since changed.
 */
const fs = require("fs");
const path = require("path");

const TPL = fs.readFileSync(
  path.join(__dirname, "..", "..", "dashboard_template.html"), "utf8");

const start = TPL.indexOf('document.addEventListener("click", function(e){');
if (start < 0) { console.error("click delegate not found in template"); process.exit(1); }
const from = TPL.indexOf("var a = e.target.closest", start);
const to = TPL.indexOf('var b = e.target.closest("button");', start);
if (from < 0 || to < 0 || from > to) {
  console.error("the a[data-go] branch is gone, or no longer precedes the button branch");
  process.exit(1);
}

// `prevented.v = true` stands in for e.preventDefault() so the harness can observe it.
const branch = TPL.slice(from, to).replace(/e\.preventDefault\(\)/, "prevented.v = true");
const handler = new Function("e", "go", "prevented", branch + "\nreturn 'fellthrough';");

let calls = [];
const go = (s) => { calls.push(s); return "went"; };

function evt(over) {
  const logo = { dataset: { go: "feed" } };
  return Object.assign(
    { metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, button: 0,
      target: { closest: (sel) => (sel === "a[data-go]" ? logo : null) } },
    over || {});
}

let failures = 0;
function check(name, e, wantGo, wantPrevented) {
  calls = [];
  const prevented = { v: false };
  handler(e, go, prevented);
  const okGo = wantGo ? (calls.length === 1 && calls[0] === "feed") : calls.length === 0;
  const ok = okGo && prevented.v === wantPrevented;
  if (!ok) failures++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}  go=${JSON.stringify(calls)} prevented=${prevented.v}`);
}

check("plain left click on the logo swaps screens without a reload", evt(), true, true);
check("ctrl+click is left to the browser", evt({ ctrlKey: true }), false, false);
check("cmd+click is left to the browser", evt({ metaKey: true }), false, false);
check("shift+click is left to the browser", evt({ shiftKey: true }), false, false);
check("middle click is left to the browser", evt({ button: 1 }), false, false);
check("a click on anything else falls through to the button branch",
      { metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, button: 0,
        target: { closest: () => null } }, false, false);

console.log(failures ? `${failures} failing` : "all logo-nav cases pass");
process.exit(failures ? 1 : 0);
