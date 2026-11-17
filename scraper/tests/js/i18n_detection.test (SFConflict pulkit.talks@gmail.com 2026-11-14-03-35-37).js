// Exercises the language-detection rule that actually matters: several independent
// signals, at least two agreeing, and the IP alone never sufficient.
const fs = require("fs");
const path = require("path");

global.window = {};
global.localStorage = {
  _v: {},
  getItem(k) { return this._v[k] || null; },
  setItem(k, v) { this._v[k] = v; }
};
global.esc = s => String(s);
global.$ = () => null;
global.document = { documentElement: {}, querySelectorAll: () => [] };
global.track = () => {};

eval(fs.readFileSync(path.join(__dirname, "i18n_core.js"), "utf8"));

let pass = 0, fail = 0;
const check = (name, got, want) => {
  const ok = got === want;
  ok ? pass++ : fail++;
  console.log(`${ok ? "OK  " : "FAIL"} ${name}\n       got=${JSON.stringify(got)} want=${JSON.stringify(want)}`);
};
// Node 25 ships its own `navigator` as a getter-only global, so a plain assignment is
// silently discarded and every case reads the host's real locale (en-IN here) instead of
// the one under test. Cost three "failures" that were the harness, not the code.
const env = (langs, tz, cf) => {
  Object.defineProperty(global, "navigator", {
    value: { languages: langs }, configurable: true, writable: true
  });
  Object.defineProperty(global, "Intl", {
    value: { DateTimeFormat: () => ({ resolvedOptions: () => ({ timeZone: tz }) }) },
    configurable: true, writable: true
  });
  window.__CF_COUNTRY = cf || "";
};

// --- t() and fmt() -------------------------------------------------------------
check("english passthrough", t("feed", "Feed"), "Feed");
localStorage.setItem("guaq_lang", "fr");
check("translates a known key", t("feed"), "Flux");
check("unknown key falls back to the supplied text", t("no_such_key", "Fallback"), "Fallback");
check("fmt substitutes", fmt(t("showing_x_of_y"), { a: 25, b: 900 }), "Affichage de 25 sur 900");
localStorage.setItem("guaq_lang", "en");

// --- detection -----------------------------------------------------------------
env(["de-DE", "de"], "America/New_York");
check("browser language, primary + secondary, reaches the bar", detectLang(), "de");

env(["de-DE"], "America/New_York");
check("ONE signal alone is never enough", detectLang(), "");

env(["de-DE"], "Europe/Berlin");
check("browser + timezone agree", detectLang(), "de");

// The whole point of not trusting IP: a VPN moves the address and nothing else.
env(["en-US"], "America/New_York", "DE");
check("IP alone (the VPN case) suggests nothing", detectLang(), "");

env(["en-GB", "en"], "Europe/London", "GB");
check("an English-primary country is never offered a switch", detectLang(), "");

env(["sw-KE", "sw"], "Africa/Nairobi", "KE");
check("a language with no dictionary is never offered", detectLang(), "");

env(["ja-JP", "ja"], "Asia/Tokyo", "JP");
check("all three agree", detectLang(), "ja");

env(["fr-FR"], "Europe/Paris", "FR");
check("browser + timezone + IP for France", detectLang(), "fr");

// A traveller: German browser, sitting in Tokyo on a Japanese network. The browser
// language is the stated preference and must win.
env(["de-DE", "de"], "Asia/Tokyo", "JP");
check("traveller keeps their own browser language", detectLang(), "de");

// --- every dictionary is structurally complete ----------------------------------
// Keys come from en, the dictionary the markup's data-i18n attributes are written
// against. Taking them from a translation meant a key added to en and to nothing else
// was absent from the list doing the checking, so no dictionary was ever reported
// missing it.
const keys = Object.keys(I18N.en).filter(k => k !== "_name");
// The headline is split around <span class="hl">Google</span>, so exactly one pair of
// keys may legitimately be "": ja/ko put the whole phrase before the brand name and
// zh/ru/ar/id/vi/tr put all of it after. A plain truthiness test called those eight
// correctly-translated dictionaries broken. Anywhere else "" is a blank label in the UI,
// so it still counts as missing - and both halves empty means a headline with no words,
// which the truthiness test did catch and this must keep catching.
const MAY_BE_EMPTY = ["hero_h1_prefix", "hero_h1_suffix"];
let missing = [];
for (const lang of Object.keys(I18N)) {
  if (lang === "en") continue;
  if (!I18N[lang]._name) missing.push(`${lang}: no _name`);
  for (const k of keys) {
    if (!(k in I18N[lang])) missing.push(`${lang}.${k}`);
    else if (!I18N[lang][k] && !MAY_BE_EMPTY.includes(k)) missing.push(`${lang}.${k} (empty)`);
  }
  if (MAY_BE_EMPTY.every(k => !I18N[lang][k])) missing.push(`${lang}: headline is entirely empty`);
}
check("no dictionary is missing a key", missing.join(",") || "none", "none");

// Every language the country map can produce must have a dictionary, or detection can
// resolve to something that cannot be offered.
const unmapped = [...new Set(Object.values(COUNTRY_LANG))].filter(l => !I18N[l]);
console.log(`\nNOTE languages named by COUNTRY_LANG with no dictionary yet (never suggested): ${unmapped.join(", ") || "none"}`);

console.log(`\npassed ${pass}, failed ${fail}`);
process.exit(fail ? 1 : 0);
