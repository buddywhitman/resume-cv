"""An organisation's audience tag decides which workspace its members land in.

A member signs in with the address the organisation registered, and gets the hiring-intelligence
workspace in the audience the operator tagged (university, government, private_markets, public_markets, mapped to the edu/gov/vc/quant workspaces) - not the consumer job feed,
and not an audience picker. A viewer seat reads the workspace too.
"""
import os
import unittest

import organizations as orgs

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "..", "dashboard.py"), encoding="utf-8").read()
TPL = open(os.path.join(HERE, "..", "dashboard_template.html"), encoding="utf-8").read()


class AudienceTag(unittest.TestCase):
    def test_only_the_four_workspaces_are_valid(self):
        self.assertEqual(orgs.AUDIENCES, ("university", "government", "private_markets", "public_markets"))
        self.assertEqual(sorted(orgs.AUDIENCE_PERSONA.values()), ["edu", "gov", "quant", "vc"])
        for ok in ("university", "GOVERNMENT", " private_markets ", "public_markets"):
            self.assertIn(orgs.clean_audience(ok), orgs.AUDIENCES)
        for blank in ("", None):
            self.assertIsNone(orgs.clean_audience(blank))
        for bad in ("admin", "markets", "edu", "edu;drop", 5):
            with self.assertRaises(ValueError):
                orgs.clean_audience(bad)

    def test_it_is_stored_returned_and_migrated(self):
        self.assertIn("ADD COLUMN IF NOT EXISTS audience TEXT", orgs.SCHEMA_SQL)
        src = open(orgs.__file__, encoding="utf-8").read()
        self.assertIn("o.audience", src.split("def membership_for")[1])
        self.assertIn("o.audience", src.split("def list_orgs")[1])

    def test_operator_can_set_it_at_creation_and_later(self):
        self.assertIn('audience=body.get("audience", "")', SRC)
        self.assertIn('action == "audience"', SRC)
        self.assertIn('id="orgAudience"', SRC)


class MemberLandsInTheWorkspace(unittest.TestCase):
    def test_profile_carries_the_audience(self):
        block = SRC.split('user_info["organization"] = {')[1].split("}")[0]
        self.assertIn('"audience": orgs.clean_audience(', block)

    def test_any_seat_routes_to_the_workspace(self):
        member_route = 'else if (state.role === "analyst" || (prof.organization && prof.organization.org_key))'
        route = TPL.split(member_route, 1)[1].split("} else if (!prof.onboarding_completed)", 1)[0]
        self.assertIn("window.ORG_AUDIENCE", route)
        self.assertIn("enterIntel()", route)

    def test_the_tag_is_the_default_audience_and_skips_the_picker(self):
        self.assertIn('iaX("persona") || window.ORG_AUDIENCE', TPL)
        # the server's audience names are mapped to the workspace keys before they are used
        self.assertIn('university:"edu", government:"gov", private_markets:"vc", public_markets:"quant"', TPL)
        self.assertIn("window.ORG_AUDIENCE = orgPersona(prof.organization)", TPL)

    def test_a_viewer_seat_reads_the_workspace(self):
        gate = SRC.split("def intel_gate(self, conn, clerk_id")[1].split("\n    def ")[0]
        self.assertIn('"viewer"', gate)


if __name__ == "__main__":
    unittest.main()
