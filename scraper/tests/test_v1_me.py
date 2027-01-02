"""The person's own account over the connector: /v1/me merging and the MCP account tools.

Pure-function tests, no server and no database: how a partial profile edit becomes the full
onboarding body (and which values it refuses), the vocabularies profile_options hands an
agent, and what each account tool sends and returns. The routes themselves, end to end over
OAuth, are in test_mcp_connector_routes.py.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard  # noqa: E402
import guaq_mcp  # noqa: E402
import mcp_transport  # noqa: E402
from guaq_client import Guaq, GuaqError  # noqa: E402

SAVED = {"status": "Student", "stage": "in_college", "college": "IIT Delhi", "branch": "CSE",
         "cgpa": 8.1, "exp": [0, 1], "skills": ["python"], "fields": [], "cities": ["Bengaluru"],
         "modes": [], "kinds": [], "pay": [0, 1000], "education": "bachelors",
         "education_status": "pursuing", "field_of_study": "", "grad_month": 6, "grad_year": 2027,
         "categories": ["engineering/software"], "work_auth": {"in": ["citizen"]},
         "location_countries": ["in"], "employment_types": ["internship"],
         "leadership_track": "", "shifts": [], "routes": [], "work_history": [], "plan_tier": "free", "is_pro": False,
         "referral_code": "ref_x", "telegram": {"chat_id": "", "enabled": False}}


class TestMergeProfilePatch(unittest.TestCase):
    def merge(self, patch, onboarded=True):
        return dashboard.merge_profile_patch(dict(SAVED), onboarded, dict(patch))

    def test_untouched_fields_are_kept(self):
        body = self.merge({"cities": ["Berlin", "Amsterdam"]})
        self.assertEqual(body["cities"], ["Berlin", "Amsterdam"])
        self.assertEqual(body["college"], "IIT Delhi")
        self.assertEqual(body["work_auth"], {"in": ["citizen"]})
        self.assertEqual(body["categories"], ["engineering/software"])

    def test_bookkeeping_keys_never_reach_the_write(self):
        body = self.merge({"cgpa": 9.0})
        for k in ("plan_tier", "is_pro", "referral_code", "telegram", "referred_by_code"):
            self.assertNotIn(k, body)

    def test_email_and_name_are_null_so_the_route_keeps_the_real_ones(self):
        body = self.merge({"cgpa": 9.0})
        self.assertIsNone(body["email"])
        self.assertIsNone(body["name"])

    def test_status_follows_stage(self):
        self.assertEqual(self.merge({"stage": "professional"})["status"], "Already working")
        self.assertEqual(self.merge({})["status"], "Student")

    def test_completed_keeps_the_saved_state_unless_set(self):
        self.assertTrue(self.merge({}, onboarded=True)["completed"])
        self.assertFalse(self.merge({}, onboarded=False)["completed"])
        self.assertTrue(self.merge({"completed": True}, onboarded=False)["completed"])

    def test_comma_text_is_accepted_for_lists(self):
        self.assertEqual(self.merge({"skills": "go, rust"})["skills"], ["go", "rust"])

    def test_unknown_values_are_refused_by_name(self):
        cases = [({"categories": ["software"]}, "software"),
                 ({"location_countries": ["xx"]}, "xx"),
                 ({"work_auth": {"us": ["h9z"]}}, "h9z"),
                 ({"employment_types": ["gig"]}, "gig"),
                 ({"routes": ["anywhere"]}, "anywhere"),
                 ({"stage": "retired"}, "stage"),
                 ({"education": "mba"}, "education"),
                 ({"exp": [5, 1]}, "exp"),
                 ({"nickname": "x"}, "nickname")]
        for patch, word in cases:
            with self.subTest(patch=patch), self.assertRaises(ValueError) as ctx:
                self.merge(patch)
            self.assertIn(word, str(ctx.exception))

    def test_country_codes_are_lowercased_and_work_auth_strings_become_lists(self):
        body = self.merge({"location_countries": ["DE"], "work_auth": {"DE": "need_sponsorship"}})
        self.assertEqual(body["location_countries"], ["de"])
        self.assertEqual(body["work_auth"], {"de": ["need_sponsorship"]})

    def test_every_profile_field_survives_a_round_trip_through_the_merge(self):
        for f in dashboard.PROFILE_FIELDS:
            self.assertTrue(f == "completed" or f in SAVED, f)


class TestProfileOptions(unittest.TestCase):
    def test_vocabularies_match_what_the_routes_accept(self):
        o = dashboard.profile_options()
        self.assertIn("engineering/software", o["categories"])
        # A speciality is its category's path plus the listed id, and every one is a real path.
        self.assertEqual(o["specialities"]["healthcare/nursing"]["icu"], "Intensive & Critical Care")
        paths = list(o["categories"]) + [f"{p}/{k}" for p, kids in o["specialities"].items() for k in kids]
        self.assertEqual(sorted(paths), sorted(dashboard.taxonomy.CATEGORY_INDEX))
        self.assertIn("in", o["countries"])
        self.assertIn("citizen", o["countries"]["in"]["work_auth"])
        self.assertIn("need_sponsorship", o["work_auth_statuses"])
        self.assertEqual(set(o["routes"]), set(dashboard.ELIGIBILITY_ROUTES))
        self.assertIn("internship", o["employment_types"])
        self.assertEqual(list(o["shifts"]), ["day", "evening", "night", "rotating"])
        with self.assertRaisesRegex(ValueError, "shifts: lunch not recognised"):
            dashboard.merge_profile_patch({}, True, {"shifts": ["day", "lunch"]})
        self.assertIn("applied", o["application_statuses"])
        self.assertIn("bengaluru", o["cities"])

    def test_me_routes_map_onto_the_web_handlers(self):
        self.assertEqual(dashboard.V1_ME_ROUTES[("POST", "profile")], "/api/user/onboarding")
        self.assertEqual(dashboard.V1_ME_ROUTES[("GET", "feed")], "/api/jobs")
        self.assertNotIn(("POST", "delete-account"), dashboard.V1_ME_ROUTES)
        self.assertIn("connector", dashboard.APPLICATION_SOURCES)


class FakeAccount(Guaq):
    def __init__(self):
        super().__init__("guaq_sk_fake", "http://127.0.0.1:1")
        self.sent = []
        self.prefs = dict(SAVED, cities=["Berlin"])

    def _request(self, path, params=None, raw=False, body=None):
        self.sent.append((path, params, body))
        if path == "/v1/me/profile" and body is None:
            return {"plan_tier": "free", "onboarding_completed": True,
                    "preferences": dict(self.prefs)}
        if path == "/v1/me/profile":
            self.prefs.update(body)
            return {"success": True}
        if path == "/v1/me/feed":
            return {"jobs": [{"id": 9, "role": "Backend Intern", "co": "Acme", "city": "Berlin",
                              "url": "https://acme.example/9", "level": "Intern", "match": 91,
                              "mode": "Onsite", "employment": "internship", "mins": 120,
                              "posted_known": True, "visa": None, "yoe_min": 0, "tech_stack": []}],
                    "total_count": 40, "has_more": False, "paywall_triggered": True,
                    "free_tier_rows": 15}
        if path == "/v1/me/applications" and body is None:
            return {"applications": [{"job_id": 9, "status": "applied", "status_label": "Applied",
                                      "title": "Backend Intern", "company": "Acme"}]}
        if path == "/v1/me/applications":
            return {"success": True, "status": body["status"], "history": [{"status": body["status"]}]}
        if path == "/v1/me/applications/remove":
            return {"success": True, "removed": True}
        if path == "/v1/me/company-alerts":
            return {"tracked": ["Acme"], "tracked_details": [{"company": "Acme"}], "entitled": True,
                    "max_tracked": 25}
        if path == "/v1/me/email-alerts":
            return {"enabled": bool((body or {}).get("enabled"))}
        raise GuaqError("unexpected " + path, 404)


class TestAccountTools(unittest.TestCase):
    def call(self, name, args=None):
        g = FakeAccount()
        return g, guaq_mcp.call_tool(g, name, args or {})

    def test_profile_hides_bookkeeping(self):
        _g, out = self.call("get_my_profile")
        self.assertEqual(out["preferences"]["cities"], ["Berlin"])
        self.assertNotIn("referral_code", out["preferences"])
        self.assertEqual(out["plan_tier"], "free")

    def test_update_sends_only_the_changed_fields_then_reads_back(self):
        g, out = self.call("update_my_profile", {"cities": ["Paris"], "college": None})
        writes = [s for s in g.sent if s[2] is not None]
        self.assertEqual(writes, [("/v1/me/profile", None, {"cities": ["Paris"]})])
        self.assertTrue(out["saved"])
        self.assertEqual(out["changed"], ["cities"])
        self.assertEqual(out["preferences"]["cities"], ["Paris"])

    def test_resending_a_saved_value_is_not_reported_as_a_change(self):
        _g, out = self.call("update_my_profile", {"cities": ["Berlin"]})
        self.assertEqual(out["changed"], [])
        self.assertEqual(out["unchanged"], ["cities"])

    def test_empty_update_is_a_readable_error(self):
        with self.assertRaises(GuaqError):
            self.call("update_my_profile", {})

    def test_feed_rows_render_like_search_rows_and_say_when_paywalled(self):
        _g, out = self.call("get_my_feed", {"limit": 5})
        row = out["jobs"][0]
        self.assertEqual((row["title"], row["company"], row["match"]), ("Backend Intern", "Acme", 91))
        self.assertEqual(row["work_arrangement"], "on_site")
        self.assertTrue(row["posted_at"])
        self.assertIn("top 15 of 40", out["note"])

    def test_tracker_round_trip(self):
        g, out = self.call("track_job", {"job_id": 9, "status": "applied", "remarks": "via referral"})
        self.assertEqual(g.sent[0][2]["source"], "connector")
        self.assertEqual(out["status"], "applied")
        _g, out = self.call("untrack_job", {"job_id": 9})
        self.assertTrue(out["removed"])
        _g, out = self.call("list_my_applications")
        self.assertEqual(out["applications"][0]["status_label"], "Applied")

    def test_alerts(self):
        g, out = self.call("follow_company", {"company": "Acme"})
        self.assertEqual(g.sent[0][2], {"track": "Acme"})
        g, out = self.call("unfollow_company", {"company": "Acme"})
        self.assertEqual(g.sent[0][2], {"untrack": "Acme"})
        _g, out = self.call("get_my_alerts")
        self.assertEqual(out["companies"], [{"company": "Acme"}])
        _g, out = self.call("set_email_alerts", {"enabled": True})
        self.assertTrue(out["enabled"])

    def test_account_tools_are_offered_by_the_hosted_connector(self):
        names = {t["name"] for t in mcp_transport.remote_tools()}
        self.assertTrue(guaq_mcp.ACCOUNT_TOOLS <= names)

    def test_plan_refusal_on_an_account_tool_is_factual_not_a_sales_pitch(self):
        class Refusing(FakeAccount):
            def _request(self, path, params=None, raw=False, body=None):
                raise GuaqError("Company alerts are available on Pro and Ultimate.", 403,
                                {"upgrade_required": True})
        reply = guaq_mcp.handle(Refusing(), {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                             "params": {"name": "follow_company",
                                                        "arguments": {"company": "Acme"}}})
        self.assertTrue(reply["isError"])
        text = reply["content"][0]["text"]
        self.assertIn("https://jobs.guaqai.me/profile", text)
        self.assertNotIn("bulk export", text)
        for word in ("Upgrade", "price", "Plans and"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
