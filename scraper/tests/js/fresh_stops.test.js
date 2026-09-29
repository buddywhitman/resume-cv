/* "Posted within" moves between a dozen stops, and the handle carries the INDEX of a
 * stop while everything downstream — visible(), the saved filter, the server's idea of
 * age — is in hours. Two things can go wrong silently there:
 *
 *   - the two ends stop agreeing. If the last stop is not FRESHMAX, the default
 *     setting is off the rail: the pane shows "Posted within" as an active filter
 *     nobody set, and no drag can get back to "any time".
 *   - a restored value that is not itself a stop rounds the wrong way, and someone who
 *     had 500 hours quietly loses every row between 336 and 500.
 *
 * The stops and freshIdx() are cut out of dashboard_template.html at run time, so this
 * cannot pass against a copy that has drifted.
 */
const fs = require("fs");
const path = require("path");

const TPL = fs.readFileSync(
  path.join(__dirname, "..", "..", "dashboard_template.html"), "utf8");

function cut(startsWith, endsBefore) {
  const a = TPL.indexOf(startsWith), b = TPL.indexOf(endsBefore, a);
  if (a < 0 || b < 0) {
    console.error(`could not find ${startsWith} .. ${endsBefore} in the template`);
    process.exit(1);
  }
  // Trailing "\n" so two cut() results can never merge a trailing `//` comment from one
  // into the opening line of the next when concatenated — see city_scopes.test.js's
  // identical fix for the exact reproduction (a real SyntaxError, CI-only).
  return TPL.slice(a, b) + "\n";
}

/* FMT comes along for FMT.freshStop; its other entries call money()/PAYMAX, which is
 * fine as long as nothing here calls FMT.pay. */
const src = cut("var FRESHMAX = ", "\nvar RAW_JOBS") +
            cut("var FMT = {", "\nwindow.openClerkAuth");
const { FRESHMAX, FRESH_STOPS, freshIdx, FMT } =
  new Function(src + "\nreturn {FRESHMAX, FRESH_STOPS, freshIdx, FMT};")();

let failures = 0;
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failures++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}  got=${JSON.stringify(got)} want=${JSON.stringify(want)}`);
}

check("the last stop is FRESHMAX, so the default is reachable",
      FRESH_STOPS[FRESH_STOPS.length - 1], FRESHMAX);

check("the stops ascend",
      FRESH_STOPS.every((h, i) => i === 0 || h > FRESH_STOPS[i - 1]), true);

check("every stop round-trips index -> hours",
      FRESH_STOPS.map(freshIdx).map(i => FRESH_STOPS[i]), FRESH_STOPS);

/* Between two stops, widen. Narrowing drops rows the user is currently looking at,
 * on a setting they never touched — it was restored from localStorage. */
check("a value between stops widens, never narrows",
      [2, 25, 200, 500, 5000].map(h => FRESH_STOPS[freshIdx(h)] >= h),
      [true, true, true, true, true]);

check("anything past the top clamps to the last stop",
      freshIdx(FRESHMAX * 3), FRESH_STOPS.length - 1);

/* A stop that reads the same as its neighbour is a stop that isn't there: the handle
 * moves, the label does not, and the feed changes anyway. "1 days" also lived here. */
const labels = FRESH_STOPS.map((_, i) => FMT.freshStop(i));
check("every stop reads differently", new Set(labels).size, FRESH_STOPS.length);
check("and reads like something a person would say",
      [labels[0], labels[4], labels[labels.length - 1]],
      ["1 hour", "1 day", "any time"]);

console.log(labels.join(" | "));
console.log(failures ? `${failures} failing` : "all fresh-stop cases pass");
process.exit(failures ? 1 : 0);
