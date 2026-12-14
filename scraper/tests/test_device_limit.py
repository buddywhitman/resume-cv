"""Device seat limit: refuses the device, never the account.

`security_engine.enforce_device_session_limit` did this once and was deleted because it
failed in both directions at the same time (risk_engine's docstring records it):

  * too harsh - a third device PERMANENTLY SUSPENDED the account, so buying a laptop cost
    a paying customer their access, with no self-service way back;
  * too weak - the fingerprint hashed the full User-Agent, so a Chrome auto-update minted
    a brand-new device and a one-line header change evaded the limit outright.

These tests exist so a reinstated limit cannot quietly drift back into either failure.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import device_manager as DM

ROOT = Path(__file__).parent.parent


class _Cur:
    """Cursor stand-in over an in-memory device list."""

    def __init__(self, store):
        self.store = store
        self._result = None
        self.rowcount = 0

    def execute(self, sql, params=()):
        s = " ".join(sql.split())
        if s.startswith("SELECT revoked_at IS NULL FROM device_profiles"):
            clerk_id, device_id = params
            hit = [d for d in self.store
                   if d["clerk_id"] == clerk_id and d["device_id"] == device_id]
            self._result = [(not hit[0]["revoked"],)] if hit else []
        elif s.startswith("SELECT COUNT(*) FROM device_profiles"):
            clerk_id = params[0]
            n = len([d for d in self.store
                     if d["clerk_id"] == clerk_id and not d["revoked"] and not d.get("idle")])
            self._result = [(n,)]
        elif s.startswith("SELECT device_id, label"):
            clerk_id = params[1]
            self._result = [(d["device_id"], d.get("label"), d.get("ip", "1.2.3.4"),
                             None, None, d.get("idle", False))
                            for d in self.store
                            if d["clerk_id"] == clerk_id and not d["revoked"]]
        elif s.startswith("UPDATE device_profiles SET revoked_at"):
            clerk_id, device_id = params
            hit = [d for d in self.store
                   if d["clerk_id"] == clerk_id and d["device_id"] == device_id and not d["revoked"]]
            for d in hit:
                d["revoked"] = True
            self.rowcount = len(hit)
            self._result = []
        else:
            self._result = []

    def fetchone(self):
        return self._result[0] if self._result else None

    def fetchall(self):
        return self._result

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


def dev(clerk="u1", device="d1", revoked=False, idle=False):
    return {"clerk_id": clerk, "device_id": device, "revoked": revoked, "idle": idle}


class TestSeatLimit(unittest.TestCase):
    def test_first_devices_are_allowed(self):
        conn = _Conn([])
        self.assertTrue(DM.authorize(conn, "u1", "d1", limit=2)["allowed"])

    def test_a_known_device_is_always_allowed_even_at_the_limit(self):
        """A limit that could evict a device the user is actively on would make the
        product feel randomly broken."""
        conn = _Conn([dev(device="d1"), dev(device="d2")])
        r = DM.authorize(conn, "u1", "d1", limit=2)
        self.assertTrue(r["allowed"])
        self.assertEqual(r["reason"], "known_device")

    def test_a_new_device_beyond_the_limit_is_refused(self):
        conn = _Conn([dev(device="d1"), dev(device="d2")])
        r = DM.authorize(conn, "u1", "d3", limit=2)
        self.assertFalse(r["allowed"])
        self.assertEqual(r["reason"], "device_limit_reached")

    def test_the_refusal_says_how_to_fix_it(self):
        """The predecessor's failure was leaving the user with no recourse. A message
        that only reports a problem is a dead end."""
        conn = _Conn([dev(device="d1"), dev(device="d2")])
        msg = DM.authorize(conn, "u1", "d3", limit=2)["message"].lower()
        self.assertIn("sign out", msg)
        self.assertIn("keep working", msg)

    def test_the_refused_device_still_sees_the_device_list(self):
        """Otherwise the only way to clear the limit is from a device you are already
        locked out of."""
        conn = _Conn([dev(device="d1"), dev(device="d2")])
        r = DM.authorize(conn, "u1", "d3", limit=2)
        self.assertEqual(len(r["devices"]), 2)

    def test_revoking_frees_a_slot(self):
        store = [dev(device="d1"), dev(device="d2")]
        conn = _Conn(store)
        self.assertFalse(DM.authorize(conn, "u1", "d3", limit=2)["allowed"])
        self.assertTrue(DM.revoke(conn, "u1", "d2"))
        self.assertTrue(DM.authorize(conn, "u1", "d3", limit=2)["allowed"])

    def test_idle_devices_do_not_hold_a_slot_for_ever(self):
        """Without this the allowance ratchets towards zero as old laptops accumulate."""
        conn = _Conn([dev(device="d1"), dev(device="d2", idle=True)])
        self.assertTrue(DM.authorize(conn, "u1", "d3", limit=2)["allowed"])

    def test_revoke_is_idempotent(self):
        store = [dev(device="d1")]
        conn = _Conn(store)
        self.assertTrue(DM.revoke(conn, "u1", "d1"))
        self.assertFalse(DM.revoke(conn, "u1", "d1"))


class TestItNeverSuspendsTheAccount(unittest.TestCase):
    def test_nothing_here_suspends_or_disables_an_account(self):
        """THE point of this module. Exceeding the limit must cost the new device access
        and nothing else - the previous implementation set is_suspended and cost paying
        customers their accounts for buying a laptop."""
        # AST, not a line filter: the module docstring legitimately DISCUSSES suspension
        # as the history it exists to avoid, and a naive grep flags its own explanation.
        import ast
        tree = ast.parse((ROOT / "device_manager.py").read_text(encoding="utf-8"))
        docstrings = {ast.get_docstring(n) for n in ast.walk(tree)
                      if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))}
        literals = "\n".join(
            n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and n.value not in docstrings)
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        surface = literals + "\n" + "\n".join(sorted(names))
        for forbidden in ("is_suspended", "DELETE FROM users", "suspension_reason"):
            self.assertNotIn(
                forbidden, surface,
                f"device_manager must never touch {forbidden} - exceeding a device limit "
                f"may cost the NEW DEVICE access and nothing else")

    def test_identity_is_the_stable_fingerprint_not_the_user_agent(self):
        """The old limit hashed the full User-Agent, so a browser update burned a slot
        and a header edit evaded the limit. The id must come from stable_device_id."""
        dash = (ROOT / "dashboard.py").read_text(encoding="utf-8")
        i = dash.index('path == "/api/security/device"')
        self.assertIn("risk_engine.stable_device_id(comps)", dash[i:i + 900])


class AuthorizeRunsBeforeTouch(unittest.TestCase):
    def test_security_device_route_authorizes_before_recording_the_device(self):
        # touch_device inserts the device row and authorize() treats a known device as
        # allowed, so recording first made the limit unreachable.
        src = (ROOT / "dashboard.py").read_text(encoding="utf-8")
        route = src[src.index('risk_engine.stable_device_id(comps)\n            if not device_id'):]
        route = route[:route.index('"device_authorized"')]
        self.assertLess(route.index("device_manager.authorize("), route.index("risk_engine.touch_device("))


if __name__ == "__main__":
    unittest.main()
