/* A tap on "Sign in" before Clerk has loaded must open the form once Clerk is ready, not
 * throw "ClerkJS components are not ready yet" and leave a dead button (PostHog, Dec 2026,
 * Android and Windows visitors from Instagram links). openClerkAuth() is cut out of
 * dashboard_template.html at run time, so this cannot pass against a drifted copy. */
const fs = require("fs");
const path = require("path");
const TPL = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard_template.html"), "utf8");
const a = TPL.indexOf("window.openClerkAuth = function(mode, _t0){");
const b = TPL.indexOf("/* ── Range Components", a);
if (a < 0 || b < 0) { console.error("openClerkAuth not found in the template"); process.exit(1); }
const src = TPL.slice(a, b);

let failures = 0;
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failures++;
  console.log(`${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : `: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`}`);
}

// A fake clock: setTimeout queues, tick() advances Date.now and runs what is due.
let now = 0; const queue = [];
const realNow = Date.now;
Date.now = () => now;
global.setTimeout = (fn, ms) => { queue.push({ at: now + ms, fn }); };
function tick(ms) {
  const end = now + ms;
  for (;;) {
    queue.sort((x, y) => x.at - y.at);
    if (!queue.length || queue[0].at > end) break;
    const t = queue.shift(); now = t.at; t.fn();
  }
  now = end;
}
const toasts = [];
global.toast = (m) => toasts.push(m);
// tl() translates for the current language; English here.
global.tl = (s) => s;
// Names the Clerk dialog once it mounts; there is no DOM here, so it is a no-op.
global.labelClerkDialog = () => {};
// The in-app-browser notice (BL-08) lives outside the cut-out function; a regular browser here.
global.IN_APP = false; global._inAppAck = false; global._authAsk = 0;
global.showInAppAuth = () => false;
// BL-08: a sign-in that never opens is tracked as signin_failed.
const tracked = [];
global.track = (e, p) => tracked.push([e, p]);
global.window = global;
eval(src);

// 1. Clerk script present but its UI not loaded: the form opens once it loads.
let opened = 0;
global.Clerk = { loaded: false, openSignIn() { if (!this.loaded) throw new Error("ClerkJS components are not ready yet."); opened++; } };
window.openClerkAuth("sign-in");
tick(500);
check("does not open while Clerk is loading", opened, 0);
Clerk.loaded = true;
tick(300);
check("opens once Clerk has loaded", opened, 1);

// 2. A noticeable wait says so, once.
window.__authWaitShown = false; toasts.length = 0; opened = 0;
Clerk.loaded = false;
window.openClerkAuth("sign-in");
tick(2000);
check("one 'Opening sign-in' notice during a long wait", toasts, ["Opening sign-in…"]);
Clerk.loaded = true; tick(300);
check("and the form still opens", opened, 1);

// 3. Clerk never arrives: the person is told what to do, and the retries stop.
delete global.Clerk; toasts.length = 0; window.__authWaitShown = false; queue.length = 0;
window.openClerkAuth("sign-up");
tick(13000);
check("says sign-in could not load after the wait", toasts[toasts.length - 1],
      "Sign-in could not load. Check your connection and reload the page.");
check("and stops retrying", queue.length, 0);
check("and records why", JSON.stringify(tracked[tracked.length - 1]),
      JSON.stringify(["signin_failed", { reason: "clerk_not_loaded", webview_app: "" }]));

// 4. A UI chunk that fails to download keeps throwing: retry, then say so.
toasts.length = 0; queue.length = 0;
global.Clerk = { loaded: true, openSignIn() { throw new Error("ChunkLoadError"); }, openSignUp() { throw new Error("ChunkLoadError"); } };
window.openClerkAuth("sign-in");
tick(13000);
check("a failing chunk ends in a message, not silence", toasts[toasts.length - 1],
      "Sign-in could not load. Check your connection and reload the page.");
check("and records it", tracked[tracked.length - 1][1].reason, "open_failed");

Date.now = realNow;
console.log(failures ? `${failures} failing` : "all clerk-auth wait cases pass");
process.exit(failures ? 1 : 0);
