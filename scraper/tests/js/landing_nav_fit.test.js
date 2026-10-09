/* The landing header collapses when it stops fitting, and "fits" is a measurement.
 *
 * A breakpoint cannot answer this: the five nav labels are up to a third wider once
 * translated, so at 1000px the header measured three rows tall in 15 of the 16 offered
 * languages and one row in Chinese. fitLandingNav() asks the question directly - and got
 * it wrong twice while being written, both times in a way that looked plausible:
 *
 *   - comparing offsetTop between children called a 1600px header with room to spare
 *     "wrapped", because a 40px button and a 24px logo on the SAME row have different
 *     tops. Hence the rect top/bottom comparison.
 *   - checking only the links missed 1100px, where the links still sit beside the logo
 *     and it is language + sign-in that drops to a second row.
 *
 * Both are cases below. The function is cut out of dashboard_template.html at run time,
 * so this can never pass against a copy that has since drifted.
 */
const fs = require("fs");
const path = require("path");

const TPL = fs.readFileSync(
  path.join(__dirname, "..", "..", "dashboard_template.html"), "utf8");

const from = TPL.indexOf("function fitLandingNav(){");
const to = TPL.indexOf('window.addEventListener("resize", fitLandingNav);', from);
if (from < 0 || to < 0) {
  console.error("fitLandingNav not found in the template");
  process.exit(1);
}

function classList(initial) {
  const s = new Set(initial);
  return { add: c => s.add(c), remove: c => s.delete(c), contains: c => s.has(c) };
}

/* A child is `[left, right, top, height]`; the stub returns exactly that as a rect. */
function child(left, right, top, height) {
  return { getBoundingClientRect: () => ({ left, right, top, height,
                                           width: right - left, bottom: top + height }) };
}

/* kids in DOM order: logo, hamburger, links, and (except where a case leaves it out)
 * the language + sign-in pair. #landingLinks is the third, never the last - pointing it
 * at the last child is a stub bug that hides the 1100px case entirely, since there the
 * wrapped child IS the last one. */
function build(kids, scrollWidth, clientWidth) {
  const links = { classList: classList(["open"]),
                  getBoundingClientRect: kids[2].getBoundingClientRect };
  const ham = { attrs: {}, setAttribute(k, v){ this.attrs[k] = v; } };
  const nav = { classList: classList(["collapsed"]), children: kids,
                firstElementChild: kids[0], scrollWidth, clientWidth };
  const run = new Function("document", "$", TPL.slice(from, to) + "\nreturn fitLandingNav;")(
    { querySelector: sel => (sel === "#view-landing .nav" ? nav : null) },
    id => (id === "landingLinks" ? links : id === "landingHamburger" ? ham : null));
  run();
  return { collapsed: nav.classList.contains("collapsed"),
           menuOpen: links.classList.contains("open"),
           expanded: ham.attrs["aria-expanded"] };
}

let failures = 0;
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failures++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}  got=${JSON.stringify(got)}`);
}

/* 1600px, English: logo 24px tall at y=11, hamburger hidden (width 0), links and the
 * language+sign-in pair beside it at their own heights. One row. */
const LOGO = child(24, 226, 11, 24);
const HIDDEN_HAM = child(0, 0, 0, 0);
check("different heights on one row are not a wrap",
      build([LOGO, HIDDEN_HAM, child(430, 861, 20, 21), child(879, 1137, 6, 44)], 1180, 1180),
      { collapsed: false, menuOpen: false, expanded: "false" });

/* 1100px, Spanish: links still beside the logo, actions pushed onto row two. */
check("the second row can be the actions, not the links",
      build([LOGO, HIDDEN_HAM, child(430, 1050, 20, 21), child(24, 282, 69, 44)], 1085, 1085),
      { collapsed: true, menuOpen: true, expanded: undefined });

/* Above 1100px the nav is nowrap, so not fitting is overflow rather than a second row. */
check("overflow with everything on one row still collapses",
      build([LOGO, HIDDEN_HAM, child(430, 1200, 20, 21), child(1218, 1476, 6, 44)], 1476, 1180),
      { collapsed: true, menuOpen: true, expanded: undefined });

/* The hamburger is display:none while expanded and reports an all-zero rect. That rect
 * is above the logo, not below it, so it reads as "same row" and needs no special case -
 * which is why the function does not have one. */
check("a display:none child does not read as a second row",
      build([child(24, 226, 40, 24), HIDDEN_HAM, child(430, 861, 44, 21)], 1180, 1180),
      { collapsed: false, menuOpen: false, expanded: "false" });

console.log(failures ? `${failures} failing` : "all landing-nav-fit cases pass");
process.exit(failures ? 1 : 0);
