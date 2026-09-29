/* myCityScopes() decides which countries' cities the Location filter offers. It must
 * always include the countries the user is legally authorised to work in (authCountries,
 * from their work-auth answer), unioned with whatever they separately picked in the
 * abroad/relocation cascade (location_countries) — those are two different questions.
 *
 * Regression: an Indian citizen who selected "where I can work" plus remote/relocation but
 * never touched the abroad cascade with India specifically saw ZERO India cities in the
 * Location filter, because the old code read location_countries alone. Cut out of
 * dashboard_template.html at run time so this cannot pass against a copy that drifted.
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
  return TPL.slice(a, b);
}

const src = cut("function authCountries(){", "// Short forms for the profile summary row.") +
            cut("function countryCodeToScope(code){", "\nfunction countryName(code){") +
            cut("function myCityScopes(){", "\n/* ── Job Cards & List");

let failures = 0;
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failures++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}  got=${JSON.stringify(got)} want=${JSON.stringify(want)}`);
}

function run(profile) {
  const state = { profile };
  const TAX = { cities: { india: [1], us: [1], uk: [1] } };
  const fn = new Function("state", "TAX", src + "\nreturn myCityScopes();");
  return fn(state, TAX);
}

check("Indian citizen who only picked abroad countries in the relocation cascade still sees India",
  run({ _authPicks: ["in"], location_countries: ["us"] }),
  ["us", "india"]);

check("no work-auth stated, only relocation picks: unions to just those (no fallback-to-empty crash)",
  run({ _authPicks: [], location_countries: ["us", "uk"] }),
  ["us", "uk"]);

check("neither stated: falls back to every known country's cities",
  run({ _authPicks: [], location_countries: [] }),
  ["india", "us", "uk"]);

check("authCountries and location_countries overlap: de-duplicated, no repeats",
  run({ _authPicks: ["us"], location_countries: ["us"] }),
  ["us"]);

console.log(failures ? `${failures} failing` : "all city-scope cases pass");
process.exit(failures ? 1 : 0);
