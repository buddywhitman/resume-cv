"""Drift guard for everything the product exposes or promises (the public surface).

Rules, each reading the source of truth in code (scripts/gen_reference.surface):

1. docs/reference/*.md are exactly what scripts/gen_reference.py generates now.
2. Every MCP tool is on every surface that lists tools: /docs (generated), llms-full.txt,
   docs/mcp-connector.md and the plugin skills an agent installs.
3. Every OpenAPI path is documented on /docs, and every endpoint /docs documents is in the spec
   (ChatGPT Actions and client generators read the spec, people read /docs).
4. The API quotas and page sizes in api_keys.CONSUMER_TIERS are the numbers /docs and the
   pricing table's benefit lines state.
5. Every dataset is in docs/datasets.md and on /docs.
6. Every public page is in the sitemap, is a database hub added to it at request time, or is
   listed below as deliberately not indexed, with the reason.
7. Ratchets: a new top-level module must be mentioned in docs/ or CLAUDE.md, and a new
   environment variable in env.example or docs/. tests/surface_baseline.json holds today's
   exceptions; it only shrinks (an entry that is now documented must be removed from it).

The single-domain guards that predate this one stay where they are (test_b2b_docs_sync.py for
the intel endpoints, test_datasets_copy_count.py, test_docs_markdown.py).
"""
import glob
import json
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SKIP_DB_POOL", "true")
SCRAPER = Path(__file__).resolve().parents[1]
REPO = SCRAPER.parent
sys.path.insert(0, str(SCRAPER))
sys.path.insert(0, str(SCRAPER / "scripts"))
import gen_reference  # noqa: E402

# Public routes that are not in the static sitemap on purpose.
NOT_INDEXED = {
    "/jobs/alerts/confirm": "the signed link that starts a weekly email (hub_alerts.py), noindex",
    "/evidence": "noindex: opens only with the private link an employer sends an applicant",
    "/now": "lists roles near the visitor, so there is no one page to index (noindex)",
    "/hiring-intelligence": "same page as /intel with rel=canonical to /intel",
    "/b2b": "301 to /intel",
    "/docs/mcp": "301 to /connectors",
    "/login": "302 to the sign-in modal", "/sign-in": "302 to the sign-in modal",
    "/signin": "302 to the sign-in modal", "/sign-up": "302 to the sign-up modal",
    "/healthz": "health check for the deploy smoke test",
    "/unsubscribe": "one-click email unsubscribe, signed per recipient",
}
# Hubs sitemap_xml() appends from the database at request time.
DB_HUBS = {"/jobs", "/map", "/index"}

BASELINE = Path(__file__).resolve().parent / "surface_baseline.json"


def _docs_text(exclude_reference=True) -> str:
    parts = []
    for p in (REPO / "docs").rglob("*.md"):
        if exclude_reference and gen_reference.OUT in p.parents:
            continue
        parts.append(p.read_text(encoding="utf-8", errors="replace"))
    for extra in (REPO / "CLAUDE.md", REPO / "README.md", SCRAPER / "env.example"):
        if extra.exists():
            parts.append(extra.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts)


def undocumented_modules() -> list:
    text = _docs_text()
    mods = sorted(Path(p).stem for p in glob.glob(str(SCRAPER / "*.py")))
    return [m for m in mods if not re.search(r"\b" + re.escape(m) + r"\b", text)]


def undocumented_env() -> list:
    return [name for name, _d, _f, where in gen_reference.env_vars() if not where]


class SurfaceSync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import dashboard
        cls.d = dashboard
        cls.s = gen_reference.surface()

    def test_1_generated_reference_is_current(self):
        for path, text in gen_reference.outputs().items():
            self.assertTrue(path.exists(), f"{path} missing: run python scripts/gen_reference.py")
            self.assertEqual(path.read_text(encoding="utf-8"), text,
                             f"{path.relative_to(REPO)} is stale: run python scripts/gen_reference.py from scraper/ "
                             "and commit the result")

    def test_2_every_mcp_tool_on_every_surface(self):
        surfaces = {
            "/docs": self.d.DOCS_HTML,
            "llms-full.txt": self.d.llms_full_markdown(),
            "docs/mcp-connector.md": (REPO / "docs" / "mcp-connector.md").read_text(encoding="utf-8"),
            "plugins/": "\n".join(Path(p).read_text(encoding="utf-8", errors="replace")
                                  for p in glob.glob(str(REPO / "plugins" / "**" / "*.md"), recursive=True)),
        }
        for t in self.s["mcp_tools"]:
            for where, text in surfaces.items():
                self.assertRegex(text, r"\b" + t["name"] + r"\b", f"MCP tool {t['name']} is not on {where}")

    def test_3_openapi_and_docs_list_the_same_endpoints(self):
        documented = set(re.findall(r'endpoint-path">(/v1/[^<]+)<', self.d.DOCS_HTML))
        # /docs writes the dataset routes as one optional-segment pattern.
        expanded = set()
        for p in documented:
            if "[" in p:
                base = p.split("[")[0]
                expanded |= {base, base + "/{name}", base + "/{name}/{file}"}
            else:
                expanded.add(p)
        spec = set(self.s["openapi_paths"])
        index_only = {"/v1/intel"}  # the parameter index for /v1/intel/{name}, linked from that section
        self.assertFalse(expanded - spec, f"documented on /docs but missing from openapi.json: {sorted(expanded - spec)}")
        self.assertFalse(spec - expanded - index_only,
                         f"in openapi.json but not documented on /docs: {sorted(spec - expanded - index_only)}")

    def test_4_quotas_on_docs_and_pricing_copy(self):
        plans = self.d.DOCS_HTML[self.d.DOCS_HTML.index('<section id="plans">'):]
        plans = plans[:plans.index("</section>")]
        for tier, p in self.s["plans"].items():
            calls = f"{p['api_calls_per_day']:,}"
            self.assertIn(f">{calls}<", plans, f"/docs plan card for {tier} does not say {calls} calls/day")
            self.assertIn(f"Max {p['max_page_size']:,} rows per page", plans, f"/docs page size for {tier}")
            self.assertTrue(any(f"({calls} calls a day)" in line for line in p["features"]),
                            f"pricing benefit lines for {tier} do not state {calls} calls a day")

    def test_5_every_dataset_documented(self):
        md = (REPO / "docs" / "datasets.md").read_text(encoding="utf-8")
        for name in self.s["datasets"]:
            self.assertRegex(md, r"\b" + name + r"\b", f"{name} missing from docs/datasets.md")
            self.assertIn(f'<td class="f">{name}</td>', self.d.DOCS_HTML, f"{name} missing from the /docs datasets table")

    def test_6_every_public_page_is_indexed_or_says_why_not(self):
        for p in self.s["pages"]:
            path = p["path"]
            if p["in_sitemap"] or path in DB_HUBS:
                continue
            self.assertIn(path, NOT_INDEXED, f"{path} is a public page outside the sitemap: add it to "
                                             "generate_sitemap_xml() or to NOT_INDEXED with the reason")
        stale = set(NOT_INDEXED) - {p["path"] for p in self.s["pages"]}
        self.assertFalse(stale, f"NOT_INDEXED names routes that no longer exist: {sorted(stale)}")

    def test_7_new_modules_and_settings_are_documented(self):
        base = json.loads(BASELINE.read_text())
        mods, envs = undocumented_modules(), undocumented_env()
        new_mods = sorted(set(mods) - set(base["undocumented_modules"]))
        new_envs = sorted(set(envs) - set(base["undocumented_env"]))
        self.assertFalse(new_mods, f"new modules no doc mentions (docs/*.md or CLAUDE.md): {new_mods}")
        self.assertFalse(new_envs, f"new environment variables explained nowhere (env.example or docs/): {new_envs}")
        fixed_m = sorted(set(base["undocumented_modules"]) - set(mods))
        fixed_e = sorted(set(base["undocumented_env"]) - set(envs))
        self.assertFalse(fixed_m or fixed_e, "now documented, remove from tests/surface_baseline.json: "
                                            f"{fixed_m + fixed_e}")


if __name__ == "__main__":
    unittest.main()
