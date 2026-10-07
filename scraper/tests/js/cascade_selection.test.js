/* Region checkboxes and Select all on the onboarding cascades.
 *
 * cascadeKeys / allSelected / toggleAll / groupState / toggleGroup are cut out of
 * dashboard_template.html at run time, never copied. render() is stubbed (it only paints),
 * and findNode is the real one.
 */
const fs = require("fs");
const path = require("path");

const TPL = fs.readFileSync(
  path.join(__dirname, "..", "..", "dashboard_template.html"), "utf8");

function cut(from, to) {
  const a = TPL.indexOf(from), b = TPL.indexOf(to, a);
  if (a < 0 || b < 0) { console.error("not found in template: " + from); process.exit(1); }
  return TPL.slice(a, b);
}
const find = cut("Cascade.prototype.findNode = function(key){", "Cascade.prototype.render");
const sel = cut("// Every selectable (non-nav) key", "var CASCADES = {};");

const Cascade = function(){};
new Function("Cascade", find + "\n" + sel + "\nCascade.cascadeKeys = cascadeKeys;")(Cascade);

function inst(roots, selected) {
  const c = new Cascade();
  c.roots = roots; c.selected = selected || [];
  c.render = function(){}; c.changes = 0;
  c.onChange = function(){ c.changes++; };
  return c;
}

const leaf = (key) => ({ key, label: key, children: [] });
const TREE = [
  { key: "region:eu", nav: true, group: true, children: [
    { key: "de", children: [leaf("city:berlin"), leaf("city:munich")] },
    { key: "fr", children: [leaf("city:paris")] },
  ]},
  { key: "region:as", nav: true, group: true, children: [{ key: "in", children: [] }] },
];
const CATS = [
  { key: "eng", children: [{ key: "eng/sw", children: [leaf("eng/sw/web")] }, leaf("eng/hw")] },
  { key: "art", children: [] },
];

let failures = 0;
function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failures++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}  got=${JSON.stringify(got)}`);
}
const eu = (c) => c.groupState(TREE[0]);

let c = inst(TREE);
check("nothing picked: region unticked", eu(c), "false");
c.toggleGroup("region:eu");
check("ticking a region picks its countries — and only them", c.selected, ["de", "fr"]);
check("...a region key is never stored", c.selected.some(k => k.indexOf("region:") === 0), false);
check("...all countries picked: region ticked", eu(c), "true");
check("...and the change is reported once", c.changes, 1);

c.toggleGroup("region:eu");
check("ticking again clears them", [c.selected, eu(c)], [[], "false"]);

c = inst(TREE, ["de", "city:berlin", "city:paris"]);
check("some countries picked: mixed", eu(c), "mixed");
c.toggleGroup("region:eu");
check("ticking a mixed region completes it, keeping the cities", c.selected.sort(),
      ["city:berlin", "city:paris", "de", "fr"]);
c.toggleGroup("region:eu");
check("unticking removes nested cities too", c.selected, []);

c = inst(TREE, ["city:paris"]);
check("a city alone also reads as mixed", eu(c), "mixed");
c = inst(TREE, ["in"]);
check("another region's pick leaves this one empty", eu(c), "false");
check("a one-country region is ticked by that country", c.groupState(TREE[1]), "true");

c = inst(CATS, ["eng"]);
check("Select all picks every node, parent or not", (c.toggleAll(), c.selected.sort()),
      ["art", "eng", "eng/hw", "eng/sw", "eng/sw/web"]);
check("...then reads as all selected", c.allSelected(), true);
c.toggleAll();
check("Clear all empties it", c.selected, []);
c = inst(CATS, ["eng", "art", "eng/hw", "eng/sw"]);
check("one nested child missing: not all selected", c.allSelected(), false);
c.toggleAll();
check("...so the button fills the gap rather than clearing", c.selected.length, 5);

console.log(failures ? `${failures} failing` : "all cascade-selection cases pass");
process.exit(failures ? 1 : 0);
