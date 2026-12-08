"""Clerk Organizations: the role mapping, the no-op without Clerk, event dispatch, and the
suspension checks that decide who gets in. No network: Clerk's API is replaced by a recorder."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)
sys.path.insert(0, SCRAPER_DIR)

import clerk_orgs  # noqa: E402
import organizations  # noqa: E402


class RoleMapping(unittest.TestCase):
    def test_our_admin_is_clerk_admin_everything_else_is_member(self):
        self.assertEqual(clerk_orgs.clerk_role("org_admin"), "org:admin")
        self.assertEqual(clerk_orgs.clerk_role("analyst"), "org:member")
        self.assertEqual(clerk_orgs.clerk_role("viewer"), "org:member")


class WithoutClerk(unittest.TestCase):
    """With no CLERK_SECRET_KEY every call is a no-op: local work and tests never reach Clerk."""

    def setUp(self):
        self._key = clerk_orgs.CLERK_SECRET_KEY
        clerk_orgs.CLERK_SECRET_KEY = ""

    def tearDown(self):
        clerk_orgs.CLERK_SECRET_KEY = self._key

    def test_calls_return_none_and_never_open_a_connection(self):
        with mock.patch("urllib.request.urlopen") as opened:
            self.assertIsNone(clerk_orgs.create_organization("Acme", "acme"))
            self.assertIsNone(clerk_orgs.invite("org_1", "a@x.com", "analyst"))
            self.assertIsNone(clerk_orgs.add_member("org_1", "user_1", "analyst"))
            clerk_orgs.remove_member("org_1", "user_1")
            opened.assert_not_called()


class EventDispatch(unittest.TestCase):
    class Conn:
        def cursor(self):
            return EventDispatch.Cur()

        def commit(self):
            pass

        def rollback(self):
            pass

    class Cur:
        rowcount = 0
        description = []

        def execute(self, sql, params=()):
            self.last = sql

        def fetchone(self):
            return None

        def fetchall(self):
            return []

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def test_unknown_event_types_are_ignored_not_raised(self):
        out = organizations.sync_clerk_event(self.Conn(), "organizationDomain.created", {})
        self.assertEqual(out, {"ignored": "organizationDomain.created"})

    def test_membership_for_an_organisation_we_do_not_hold_is_not_linked(self):
        out = organizations.sync_clerk_event(self.Conn(), "organizationMembership.created",
                                             {"organization": {"id": "org_unknown"}, "id": "om_1",
                                              "role": "org:member",
                                              "public_user_data": {"user_id": "user_1",
                                                                   "identifier": "a@x.com"}})
        self.assertEqual(out, {"membership": "organisation not ours"})


class SuspensionGatesAccess(unittest.TestCase):
    """A suspended seat or organisation must never pass the membership check. The SQL is the
    decision, so it is asserted directly."""

    def test_membership_lookup_excludes_suspended_seats_and_orgs(self):
        import inspect
        src = inspect.getsource(organizations.memberships_for)
        self.assertIn("NOT m.suspended", src)
        self.assertIn("NOT o.suspended", src)

    def test_seat_grant_refuses_suspended_orgs(self):
        import inspect
        src = inspect.getsource(organizations.add_seat)
        self.assertIn("NOT o.suspended", src)


class DashboardWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(SCRAPER_DIR, "dashboard.py"), encoding="utf-8") as f:
            cls.src = f.read()

    def test_clerk_webhook_passes_organisation_events_to_the_sync(self):
        self.assertIn('evt_type.startswith("organization")', self.src)
        # dashboard.py imports the module as `orgs`. This test used to pin the string
        # "organizations.sync_clerk_event(", which is a NameError at runtime - the test
        # passed while every organization webhook failed (Sentry PYTHON-2P).
        self.assertIn("import organizations as orgs", self.src)
        self.assertIn("orgs.sync_clerk_event(", self.src)
        self.assertNotIn(" organizations.sync_clerk_event(", self.src)

    def test_admin_can_suspend_reinstate_and_remove_organisations(self):
        for action in ('action in ("suspend", "reinstate")', 'elif action == "remove":'):
            self.assertIn(action, self.src)
        self.assertIn("orgs.remove_org(conn", self.src)

    def test_admin_can_suspend_a_seat(self):
        self.assertIn('body.get("suspend") is not None', self.src)
        self.assertIn("orgs.set_seat_suspended(conn", self.src)

    def test_deal_reference_is_recorded_on_create(self):
        self.assertIn('deal_ref=body.get("deal_ref", "")', self.src)


if __name__ == "__main__":
    unittest.main()
