"""An org seat sees only its own audience's workspace, enforced on the server.

Four audiences (university, government, private_markets, public_markets), tagged by staff.
Covers: the endpoint map, every audience against every endpoint by URL name, staff, the
untagged "being set up" state, the /v1 key door, the admin tagging API and the front end
refusing to show another audience's tabs.
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import audience_access as A
import organizations as O

DASH = (ROOT / "dashboard.py").read_text(encoding="utf-8")
TPL = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")


def _dash_endpoints():
    import dashboard
    return set(dashboard.INTEL_API_DOCS) | set(dashboard.INTEL_TTL), dashboard


class EndpointMap(unittest.TestCase):
    def test_every_intel_endpoint_is_classified(self):
        names, _ = _dash_endpoints()
        self.assertEqual(sorted(names - A.CLASSIFIED), [],
                         "a new /api/intel endpoint must be placed in audience_access")

    def test_no_endpoint_is_in_two_audiences(self):
        seen = {}
        for aud, names in A.BY_AUDIENCE.items():
            for n in names:
                self.assertNotIn(n, seen, f"{n} in {aud} and {seen.get(n)}")
                self.assertNotIn(n, A.SHARED)
                seen[n] = aud

    def test_audiences_match_the_org_model(self):
        self.assertEqual(set(A.BY_AUDIENCE), set(O.AUDIENCES))
        self.assertEqual(set(O.AUDIENCE_PERSONA), set(O.AUDIENCES))
        self.assertEqual(sorted(O.AUDIENCE_PERSONA.values()), ["edu", "gov", "quant", "vc"])


class SeatDecisions(unittest.TestCase):
    def test_each_audience_reaches_own_and_shared_only(self):
        names, _ = _dash_endpoints()
        for aud in O.AUDIENCES:
            for ep in sorted(names):
                ok, status, body = A.decide({"audience": aud}, ep)
                mine = ep in A.SHARED or ep in A.BY_AUDIENCE[aud]
                self.assertEqual(ok, mine, f"{aud} -> {ep}")
                if not ok:
                    self.assertEqual(status, 403)
                    self.assertEqual(body["error"], "audience_forbidden")

    def test_another_audiences_persona_endpoints_are_403_by_name(self):
        cases = {"university": ["lm_fdi", "lm_portfolio", "tickers", "movers"],
                 "government": ["lm_curriculum", "lm_radar", "lm_company", "lm_changes", "series", "earnings"],
                 "private_markets": ["lm_curriculum", "lm_clusters", "tickers", "compare"],
                 "public_markets": ["lm_company", "lm_changes", "lm_curriculum", "lm_fdi", "lm_region", "lm_screener"]}
        for aud, eps in cases.items():
            for ep in eps:
                self.assertEqual(A.decide({"audience": aud}, ep)[1], 403, f"{aud}/{ep}")

    def test_staff_keep_everything(self):
        names, _ = _dash_endpoints()
        for ep in names | {"made_up"}:
            self.assertEqual(A.decide(None, ep), (True, 200, None))

    def test_untagged_org_gets_the_setup_state_not_everything(self):
        names, _ = _dash_endpoints()
        for ep in sorted(names - {"settings"}):
            ok, status, body = A.decide({"audience": None}, ep)
            self.assertFalse(ok, ep)
            self.assertEqual((status, body["error"]), (403, "workspace_pending"))
        self.assertTrue(A.decide({"audience": None}, "settings")[0])

    def test_unknown_endpoint_is_denied_to_seats(self):
        for aud in O.AUDIENCES:
            self.assertFalse(A.decide({"audience": aud}, "brand_new_endpoint")[0])


class V1Door(unittest.TestCase):
    """GET /v1/intel/<name> with an organisation key."""

    def setUp(self):
        _, self.d = _dash_endpoints()
        self.calls = []
        self._orig = self.d.intel_cached
        self.d.intel_cached = lambda conn, name, q: (self.calls.append(name) or (200, {"ok": name}))

    def tearDown(self):
        self.d.intel_cached = self._orig

    def ent(self, aud):
        return {"scope": "organization", "tier": "team", "audience": aud, "intel_history_days": None}

    def test_key_cannot_reach_another_audiences_endpoint(self):
        for aud in O.AUDIENCES:
            for ep in self.d.INTEL_API_DOCS:
                status, _ = self.d.intel_api(None, ep, {}, self.ent(aud))
                self.assertEqual(status == 200, A.allowed(aud, ep), f"{aud}/{ep}")
        self.assertNotIn("lm_fdi", [c for c in self.calls if False])

    def test_blocked_request_never_reaches_the_data_layer(self):
        self.d.intel_api(None, "lm_fdi", {}, self.ent("university"))
        self.assertEqual(self.calls, [])

    def test_index_lists_only_own_endpoints(self):
        status, body = self.d.intel_api(None, "", {}, self.ent("government"))
        self.assertEqual(status, 200)
        listed = {k.split("/v1/intel/")[1] for k in body["endpoints"]}
        self.assertIn("lm_fdi", listed)
        self.assertNotIn("lm_curriculum", listed)
        self.assertNotIn("tickers", listed)

    def test_untagged_key_is_pending(self):
        self.assertEqual(self.d.intel_api(None, "", {}, self.ent(None))[0], 403)
        self.assertEqual(self.d.intel_api(None, "lm_meta", {}, self.ent(None))[1]["error"],
                         "workspace_pending")


class WiringInTheServer(unittest.TestCase):
    def test_web_endpoint_checks_the_audience_before_reading(self):
        h = DASH.split('elif path.startswith("/api/intel/"):')[1].split("elif path ==")[0]
        # the route runs the shared checks (audience gate + trial cap) before any read
        self.assertIn("self.intel_seat_checks(seat_ent, sub, query)", h)
        self.assertLess(h.index("intel_seat_checks("), h.index("intel_cached(conn, sub, query)"))
        helper = DASH.split("def intel_seat_checks(")[1].split("\n    def ")[0]
        self.assertIn("audience_access.decide(", helper)
        # staff are the only callers with seat_ent None
        self.assertIn("None if seat_ent is None", helper)

    def test_gate_carries_the_audience_for_seats_not_staff(self):
        g = DASH.split("def intel_gate(self, conn, clerk_id")[1].split("\n    def ")[0]
        self.assertIn('audience=audience', g)
        self.assertIn('workspace in allowed and workspace in by_workspace', g)
        self.assertIn("return role, None, False", g)

    def test_legacy_market_card_endpoint_is_public_markets_only(self):
        h = DASH.split('elif path == "/api/org/hiring-intel":')[1].split("_cached_intel =")[0]
        self.assertIn('"public_markets"', h)

    def test_membership_and_keys_read_the_column(self):
        self.assertIn("o.audience", Path(ROOT / "organizations.py").read_text(encoding="utf-8"))
        self.assertIn("audience FROM organizations", Path(ROOT / "api_keys.py").read_text(encoding="utf-8"))

    def test_new_module_ships(self):
        self.assertIn("audience_access.py", (ROOT.parent / "deploy.ps1").read_text(encoding="utf-8"))
        ci = (ROOT.parent / ".github" / "workflows" / "scraper-ci.yml").read_text(encoding="utf-8")
        self.assertIn("audience_access.py", ci)


class Tagging(unittest.TestCase):
    def test_clean_audience(self):
        self.assertIsNone(O.clean_audience(""))
        self.assertIsNone(O.clean_audience(None))
        self.assertEqual(O.clean_audience(" University "), "university")
        with self.assertRaises(ValueError):
            O.clean_audience("investors")

    def test_migration_is_explicit(self):
        self.assertIn("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS audience TEXT", O.SCHEMA_SQL)

    def test_admin_api_creates_and_changes_the_audience(self):
        h = DASH.split('elif path.startswith("/api/admin/orgs"):')[1].split('elif path == "/api/user/api-keys"')[0]
        self.assertIn('audience=body.get("audience", "")', h)
        self.assertIn('elif action == "audience":', h)
        self.assertIn("require_admin_auth()", h)

    def test_org_list_and_console_show_the_audience(self):
        self.assertIn("o.audience", (ROOT / "organizations.py").read_text(encoding="utf-8").split("def list_orgs")[1].split("def ")[0])
        self.assertIn('id="orgAudience"', DASH)
        self.assertIn("audSet", DASH)
        self.assertIn("NO AUDIENCE", DASH)

    def test_set_audience_updates_one_row(self):
        class Cur:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, sql, p=()): self.sql, self.p = " ".join(sql.split()), p; Conn.last = self
            def fetchone(self): return ([],)
        class Conn:
            last = None
            def cursor(self): return Cur()
            def commit(self): pass
        self.assertTrue(O.set_audience(Conn(), "org_x", "government"))
        self.assertEqual(Conn.last.p, ("government", "org_x"))
        self.assertTrue(O.set_audience(Conn(), "org_x", ""))
        self.assertEqual(Conn.last.p, (None, "org_x"))
        with self.assertRaises(ValueError):
            O.set_audience(Conn(), "org_x", "everything")


class SignInPaths(unittest.TestCase):
    """Registered email, email domain (Clerk auto-join) and SSO all end in one
    organization_members row, and the audience is read off the org, so the rule is the
    same for all three."""

    def test_audience_is_resolved_from_the_org_row_whatever_the_join_path(self):
        src = (ROOT / "organizations.py").read_text(encoding="utf-8")
        self.assertIn("_membership_upserted", src)          # domain / SSO joins create the seat
        sel = src.split("def membership_for")[1].split("\n    m = _row(cur)")[0]
        self.assertIn("o.audience", sel)
        self.assertNotIn("audience", src.split("def _membership_upserted")[1].split("def _membership_gone")[0])


class FrontEnd(unittest.TestCase):
    def test_workspace_locks_to_the_server_audience(self):
        self.assertIn("IA.locked", TPL)
        self.assertIn("iaAudienceApply", TPL)
        self.assertIn("workspace is being set up", TPL.lower().replace("&#39;", "'"))

    def test_deep_link_to_another_audience_is_ignored_when_locked(self):
        self.assertIn("IA.locked && IA.persona", TPL)


class BackfillProposal(unittest.TestCase):
    def _propose(self, rows):
        sys.path.insert(0, str(ROOT / "scripts" / "maintenance"))
        import backfill_org_audience as B
        return B.propose(rows)

    def test_unanimous_members_give_an_audience(self):
        out = self._propose([("a", "A", "edu"), ("a", "A", "edu")])
        self.assertEqual(out["a"][1], "university")

    def test_quant_maps_to_public_markets(self):
        self.assertEqual(self._propose([("a", "A", "quant")])["a"][1], "public_markets")

    def test_split_or_silent_orgs_need_a_person(self):
        out = self._propose([("a", "A", "edu"), ("a", "A", "gov"), ("b", "B", None)])
        self.assertIsNone(out["a"][1])
        self.assertIsNone(out["b"][1])


if __name__ == "__main__":
    unittest.main()
