"""Organisations, seats and roles - the guards that stop an operator mistake.

Roles were per-user before this, so a fund with five analysts had no way to exist: no
shared entitlement, no seat count, no way to add or remove an analyst, no B2B tier to
bill. The Clerk org switcher in the UI implied all of it and none of it was backed by
anything - /api/org/hiring-intel even took an org_id and ignored it.

The tests below are mostly about refusing things. Every one of them corresponds to a way
an admin could otherwise strip access from people who are working.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import organizations as O

ROOT = Path(__file__).parent.parent
DASH = (ROOT / "dashboard.py").read_text(encoding="utf-8")


class _Cur:
    """In-memory stand-in for the org/member tables."""

    def __init__(self, store):
        self.store = store
        self._res = []
        self.description = []

    def execute(self, sql, params=()):
        q = " ".join(sql.split())
        st = self.store
        if q.startswith("SELECT o.id, o.seats_limit"):
            used = len([m for m in st["members"] if m["is_active"]])
            self._res = [(1, st["org"]["seats_limit"], used, None, st["org"].get("workspaces", []), st["org"].get("audience"))]
        elif q.startswith("SELECT o.id, COUNT(m.id) FILTER"):
            used = len([m for m in st["members"] if m["is_active"]])
            self._res = [(1, used)]
        elif q.startswith("SELECT id, is_active FROM organization_members"):
            hit = [m for m in st["members"] if m["email"] == params[1]]
            self._res = [(1, hit[0]["is_active"])] if hit else []
        elif q.startswith("INSERT INTO organization_members"):
            org_id, email, role, _actor, _token, workspaces = params
            hit = [m for m in st["members"] if m["email"] == email]
            if hit:
                hit[0].update(role=role, is_active=True)
                if workspaces is not None:
                    hit[0]["workspaces"] = workspaces
                workspaces = hit[0].get("workspaces")
            else:
                st["members"].append({"email": email, "role": role, "is_active": True,
                                      "workspaces": workspaces})
            self.description = [("id",), ("email",), ("role",), ("is_active",),
                                ("invite_token",), ("accepted_at",), ("workspaces",)]
            self._res = [(1, email, role, True, "tok", None, workspaces)]
        elif q.startswith("SELECT id FROM organizations"):
            self._res = [(1,)]
        elif q.startswith("SELECT id, clerk_org_id FROM organizations"):
            self._res = [(1, None)]
        elif q.startswith("SELECT role, clerk_id, clerk_membership_id"):
            hit = [m for m in st["members"] if m["email"] == params[1] and m["is_active"]]
            self._res = [(hit[0]["role"], None, None, None)] if hit else []
        elif q.startswith("SELECT role FROM organization_members"):
            hit = [m for m in st["members"] if m["email"] == params[1] and m["is_active"]]
            self._res = [(hit[0]["role"],)] if hit else []
        elif q.startswith("SELECT COUNT(*) FROM organization_members"):
            n = len([m for m in st["members"] if m["is_active"] and m["role"] == "org_admin"])
            self._res = [(n,)]
        elif q.startswith("UPDATE organization_members SET is_active = FALSE"):
            for m in st["members"]:
                if m["email"] == params[1]:
                    m["is_active"] = False
            self._res = []
        elif q.startswith("UPDATE organizations SET tier"):
            st["org"]["tier"], st["org"]["seats_limit"] = params[0], params[1]
            self._res = []
        else:
            self._res = []

    def fetchone(self):
        return self._res[0] if self._res else None

    def fetchall(self):
        return self._res

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Conn:
    def __init__(self, store):
        self.store = store

    def cursor(self):
        return _Cur(self.store)

    def commit(self):
        pass


def store(seats_limit=2, members=None):
    return {"org": {"seats_limit": seats_limit, "tier": "trial"},
            "members": members or []}


class TestSeatLimit(unittest.TestCase):
    def test_seats_can_be_granted_up_to_the_limit(self):
        st = store(2)
        c = _Conn(st)
        O.add_seat(c, "org_x", "a@f.com")
        O.add_seat(c, "org_x", "b@f.com")
        self.assertEqual(len([m for m in st["members"] if m["is_active"]]), 2)

    def test_the_limit_is_enforced_where_the_seat_is_granted(self):
        """Not at read time. A limit checked on every request is one you will eventually
        forget to check on some new endpoint."""
        st = store(2, [{"email": "a@f.com", "role": "analyst", "is_active": True},
                       {"email": "b@f.com", "role": "analyst", "is_active": True}])
        with self.assertRaises(ValueError) as e:
            O.add_seat(_Conn(st), "org_x", "c@f.com")
        self.assertIn("seat limit reached", str(e.exception))

    def test_the_refusal_tells_the_operator_what_to_do(self):
        st = store(2, [{"email": "a@f.com", "role": "analyst", "is_active": True},
                       {"email": "b@f.com", "role": "analyst", "is_active": True}])
        with self.assertRaises(ValueError) as e:
            O.add_seat(_Conn(st), "org_x", "c@f.com")
        msg = str(e.exception).lower()
        self.assertTrue("upgrade" in msg or "remove a seat" in msg)

    def test_reactivating_a_removed_person_reuses_their_seat(self):
        """They are the same person coming back, not a new hire."""
        st = store(2, [{"email": "a@f.com", "role": "analyst", "is_active": True},
                       {"email": "b@f.com", "role": "analyst", "is_active": False}])
        O.add_seat(_Conn(st), "org_x", "b@f.com")
        self.assertTrue([m for m in st["members"] if m["email"] == "b@f.com"][0]["is_active"])


class TestRemovalGuards(unittest.TestCase):
    def test_seats_are_deactivated_not_deleted(self):
        """An accidental removal should be one click back, and who-had-access-when is
        exactly what an enterprise security review asks."""
        st = store(5, [{"email": "a@f.com", "role": "org_admin", "is_active": True},
                       {"email": "b@f.com", "role": "analyst", "is_active": True}])
        O.remove_seat(_Conn(st), "org_x", "b@f.com")
        row = [m for m in st["members"] if m["email"] == "b@f.com"][0]
        self.assertFalse(row["is_active"])
        self.assertEqual(len(st["members"]), 2, "the row must survive removal")

    def test_the_last_admin_cannot_remove_themselves(self):
        """An org with no admin is one nobody can administer - a mistake that turns into
        a support ticket."""
        st = store(5, [{"email": "a@f.com", "role": "org_admin", "is_active": True}])
        with self.assertRaises(ValueError) as e:
            O.remove_seat(_Conn(st), "org_x", "a@f.com")
        self.assertIn("last admin", str(e.exception))

    def test_an_admin_can_be_removed_when_another_remains(self):
        st = store(5, [{"email": "a@f.com", "role": "org_admin", "is_active": True},
                       {"email": "b@f.com", "role": "org_admin", "is_active": True}])
        self.assertTrue(O.remove_seat(_Conn(st), "org_x", "a@f.com"))


class TestTierChanges(unittest.TestCase):
    def test_downgrading_below_seats_in_use_is_refused(self):
        """Silently stripping access from people who are working means the operator finds
        out from them rather than from us."""
        st = store(5, [{"email": f"{i}@f.com", "role": "analyst", "is_active": True}
                       for i in range(5)])
        with self.assertRaises(ValueError) as e:
            O.set_tier(_Conn(st), "org_x", "trial")
        self.assertIn("seats are in use", str(e.exception))

    def test_upgrading_raises_the_seat_limit(self):
        st = store(2, [{"email": "a@f.com", "role": "analyst", "is_active": True}])
        self.assertTrue(O.set_tier(_Conn(st), "org_x", "enterprise"))
        self.assertEqual(st["org"]["seats_limit"], O.TIERS["enterprise"]["seats"])

    def test_unknown_tiers_are_rejected(self):
        self.assertFalse(O.set_tier(_Conn(store()), "org_x", "platinum_unlimited"))


class TestApiSurface(unittest.TestCase):
    def test_org_endpoints_are_behind_admin_auth(self):
        """Every one of these changes an entitlement."""
        i = DASH.index('path.startswith("/api/admin/orgs")')
        self.assertIn("self.require_admin_auth()", DASH[i:i + 400])

    def test_operator_errors_come_back_as_400_not_500(self):
        """A seat limit is something the operator can act on; a 500 makes them read logs."""
        i = DASH.index('path.startswith("/api/admin/orgs")')
        self.assertIn("except ValueError", DASH[i:i + 6000])

    def test_send_json_serialises_db_types_globally(self):
        """Decimal and datetime broke three separate endpoints, each fixed locally. The
        fourth is prevented by handling it where every response goes through."""
        self.assertIn("_json_default", DASH)
        i = DASH.index("def _json_default")
        block = DASH[i:i + 1200]
        self.assertIn("Decimal", block)
        self.assertIn("isoformat", block)


class TestRolesAreSmall(unittest.TestCase):
    def test_three_roles_only(self):
        """Every extra role is a new question at every permission check."""
        self.assertEqual(set(O.ROLES), {"org_admin", "analyst", "viewer"})

    def test_every_tier_declares_its_entitlements(self):
        for tier, ent in O.TIERS.items():
            for key in ("seats", "api_calls_per_day", "bulk_export"):
                self.assertIn(key, ent, f"{tier} missing {key}")


if __name__ == "__main__":
    unittest.main()



def test_legacy_audience_does_not_grant_other_workspaces():
    assert O.effective_workspaces([], "university") == ["edu"]
    assert O.effective_workspaces([], None) == []
    assert O.effective_workspaces(["employers", "gov"], "university") == ["employers", "gov"]
