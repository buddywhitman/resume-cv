/* Ticking a country used to throw you into the next column.
 *
 * The cascade scrolls a newly-opened column into view. On a 390px viewport that means
 * the strip glides to its rightmost edge, so after ticking Brazil the country column -
 * with Argentina in it - was entirely off-screen and had to be swiped back to. Measured
 * live: scrollLeft went 344 -> 676 on the tick.
 *
 * A region is navigation and nothing else, so opening one should carry you in. Ticking
 * a country is already a complete answer; the status column only refines it. `_advance`
 * is what tells those two apart, and this exercises the real click() cut out of
 * dashboard_template.html at run time, never a copy.
 */
const fs = require("fs");
const path = require("path");

const TPL = fs.readFileSync(
  path.join(__dirname, "..", "..", "dashboard_template.html"), "utf8");

const from = TPL.indexOf("Cascade.prototype.click = function(level, key){");
const to = TPL.indexOf("Cascade.prototype.scrollToLevel", from);
if (from < 0 || to < 0) {
  console.error("Cascade.prototype.click not found in the template");
  process.exit(1);
}
// The guard in render() is the other half; without it _advance is just a stored boolean.
if (!/pathChanged && this\._advance\) el\.scrollLeft/.test(TPL)) {
  console.error("render() no longer consults _advance before scrolling");
  process.exit(1);
}

const src = TPL.slice(from, to);
const Cascade = function(){};
new Function("Cascade", "trackOnboardingClick", src)(Cascade, function(){});

function inst(roots) {
  const c = new Cascade();
  c.roots = roots;
  c.selected = [];
  c.open = [];
  c._advance = true;
  c.popStep = "workauth";
  c.nodesAt = function(level){
    if (level === 0) return this.roots;
    let list = this.roots;
    for (let i = 0; i < level; i++) {
      const n = list.find(x => x.key === this.open[i]);
      if (!n) return [];
      list = n.children || [];
    }
    return list;
  };
  c.render = function(){};
  c.onChange = function(){};
  return c;
}

const TREE = [{ key: "region:latam", label: "Latin America", nav: true, children: [
  { key: "br", label: "Brazil", children: [{ key: "br:citizen", label: "Citizen", children: [] }] },
  { key: "ar", label: "Argentina", children: [{ key: "ar:citizen", label: "Citizen", children: [] }] },
]}];

let failures = 0;
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failures++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}  got=${JSON.stringify(got)}`);
}

let c = inst(TREE);
c.click(0, "region:latam");
check("opening a region advances - that is all a region does", c._advance, true);
check("...and a nav node is never selected", c.selected, []);

c.click(1, "br");
check("ticking a country does not advance", c._advance, false);
check("...but it is selected, and its status column is open", [c.selected, c.open],
      [["br"], ["region:latam", "br"]]);

c.click(1, "ar");
check("ticking a second country in the same column still does not advance",
      c._advance, false);
check("...and both are kept", c.selected, ["br", "ar"]);

c.click(2, "ar:citizen");
check("a leaf status does not advance either", c._advance, false);

console.log(failures ? `${failures} failing` : "all cascade-advance cases pass");
process.exit(failures ? 1 : 0);
