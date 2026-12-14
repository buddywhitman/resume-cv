/* Sign out must leave the page even when Clerk refuses: signOut() rejects with "You are
 * signed out" on an expired session, and a success-only callback left the button dead
 * (PostHog, Dec 2026). signOutTo() is cut out of dashboard_template.html at run time. */
const fs = require("fs");
const path = require("path");
const TPL = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard_template.html"), "utf8");
const a = TPL.indexOf("function signOutTo(url){");
const b = TPL.indexOf("window.openClerkAuth = function(", a);
if (a < 0 || b < 0) { console.error("signOutTo not found"); process.exit(1); }
const src = TPL.slice(a, b);
let failures = 0;
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failures++;
  console.log(`${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : `: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`}`);
}
const timers = [];
global.setTimeout = (fn, ms) => timers.push(fn);
global.window = global;
let hrefs = [];
global.location = {};
Object.defineProperty(window, "location", { value: { set href(v) { hrefs.push(v); } }, configurable: true });
eval(src + "; global.signOutTo = signOutTo;");

(async () => {
  global.Clerk = { signOut: () => Promise.reject(new Error("You are signed out")) };
  hrefs = []; signOutTo("/"); await new Promise(r => setImmediate(r));
  check("an expired session still leaves for /", hrefs, ["/"]);

  global.Clerk = { signOut: (cb) => Promise.resolve().then(cb) };
  hrefs = []; signOutTo("/"); await new Promise(r => setImmediate(r));
  check("a normal sign-out leaves once", hrefs, ["/"]);

  global.Clerk = { signOut: () => new Promise(() => {}) };
  hrefs = []; timers.length = 0; signOutTo("/");
  timers.forEach(f => f());
  check("a stalled sign-out leaves after the timeout", hrefs, ["/"]);

  global.Clerk = { signOut: () => { throw new Error("boom"); } };
  hrefs = []; signOutTo("/");
  check("a throwing sign-out leaves", hrefs, ["/"]);

  check("no call site still waits on Clerk's success callback",
        (TPL.match(/Clerk\.signOut\(function/g) || []).length, 0);
  console.log(failures ? `${failures} failing` : "all sign-out cases pass");
  process.exit(failures ? 1 : 0);
})();
