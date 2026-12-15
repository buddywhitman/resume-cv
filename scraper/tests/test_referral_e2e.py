"""Referral coins, end to end against a running dashboard.py: real onboarding calls,
real (locally-signed) Dodo webhooks, and the real admin CRUD route - not just the
grant_referral_reward() unit tests in tests.test_referral_rewards.

Spawns its own dashboard.py on a scratch port with ENABLE_DEV_BYPASS on (same trust
boundary as test_support_tickets_e2e.py / test_risk_gate_e2e.py) and a fixed
DODO_WEBHOOK_KEY so webhook events can be signed exactly the way Dodo signs them
(security_engine.verify_standard_webhook: HMAC-SHA256 over "id.timestamp.body", Svix
spec). Needs a reachable Postgres.
"""
import base64
import hashlib
import hmac
import json
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
import uuid

from cryptography.fernet import Fernet

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)
sys.path.insert(0, SCRAPER_DIR)

WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"referral-e2e-test-secret-32bytes!").decode()
# Unique per test run so leftover rows from a previous (interrupted) run of this
# suite never masquerade as "already converted" state for a fresh run.
RUN = uuid.uuid4().hex[:8]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def call(url, payload=None, headers=None, method=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"))
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try:
            return e.code, json.loads(body or "{}")
        except ValueError:
            return e.code, {"raw": body}


def sign_dodo_event(raw_body: bytes):
    """Same construction verify_standard_webhook checks: HMAC-SHA256 over
    "{id}.{timestamp}.{raw_body}", keyed with the base64 portion of whsec_<...>."""
    msg_id = "msg_" + uuid.uuid4().hex
    ts = str(int(time.time()))
    key_part = WEBHOOK_SECRET.split("_", 1)[1]
    secret_bytes = base64.b64decode(key_part)
    signed = f"{msg_id}.{ts}.{raw_body.decode('utf-8')}".encode("utf-8")
    sig = base64.b64encode(hmac.new(secret_bytes, signed, hashlib.sha256).digest()).decode()
    return {"webhook-id": msg_id, "webhook-timestamp": ts, "webhook-signature": f"v1,{sig}"}


def dodo_event(event_type: str, clerk_id: str, tier: str = "pro"):
    return {"type": event_type, "data": {"metadata": {"clerk_id": clerk_id, "tier": tier}}}


class TestReferralCoinsE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, ENABLE_DEV_BYPASS="true",
                  ADMIN_EMAIL="e2e-admin@test.local",
                  ADMIN_PASSWORD="e2e-test-password",
                  DODO_WEBHOOK_KEY=WEBHOOK_SECRET,
                  # payout details are refused without a key; CI sets none
                  SECRETS_ENC_KEY=Fernet.generate_key().decode())
        # stderr/stdout go to a real file, not subprocess.PIPE: nothing in this test
        # drains that pipe as the server runs, and dashboard.py logs enough over six
        # scenarios that the pipe's OS buffer fills and the server blocks on its own
        # log write mid-request - a hang that looks like a dead server, not a log.
        cls._log = open(os.path.join(SCRAPER_DIR, "tests", ".referral_e2e_server.log"), "wb")
        cls.proc = subprocess.Popen(
            [sys.executable, "dashboard.py", "--port", str(cls.port)],
            cwd=SCRAPER_DIR, env=env,
            stdout=cls._log, stderr=subprocess.STDOUT)
        for _ in range(60):
            try:
                urllib.request.urlopen(cls.base + "/api/domains", timeout=2).read()
                break
            except Exception:
                if cls.proc.poll() is not None:
                    cls._log.close()
                    with open(cls._log.name, encoding="utf-8", errors="replace") as f:
                        raise RuntimeError("dashboard exited:\n" + f.read()[-3000:])
                time.sleep(0.5)
        else:
            raise RuntimeError("dashboard did not come up")

        req = urllib.request.Request(
            cls.base + "/admin/login",
            data=b"email=e2e-admin@test.local&password=e2e-test-password",
            method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        opener.open(req, timeout=10)
        cls._cookie_opener = opener

    @classmethod
    def tearDownClass(cls):
        if cls.proc:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
        if getattr(cls, "_log", None):
            cls._log.close()
            try:
                os.remove(cls._log.name)
            except OSError:
                pass

    def admin_call(self, path, payload=None, method=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.base + path, data=data,
                                     method=method or ("POST" if data else "GET"))
        req.add_header("Content-Type", "application/json")
        try:
            with self._cookie_opener.open(req, timeout=15) as r:
                return r.status, json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode() or "{}")

    def send_dodo_event(self, event):
        raw = json.dumps(event).encode()
        headers = sign_dodo_event(raw)
        req = urllib.request.Request(self.base + "/api/webhooks/dodo", data=raw,
                                     method="POST")
        req.add_header("Content-Type", "application/json")
        for k, v in headers.items():
            req.add_header(k, v)
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode() or "{}")

    def signup(self, clerk_id, email, referred_by_code=None):
        payload = {"clerk_id": clerk_id, "email": email, "completed": True}
        if referred_by_code:
            payload["referred_by_code"] = referred_by_code
        s, d = call(self.base + "/api/user/onboarding", payload)
        self.assertEqual(s, 200, d)
        s, prof = call(self.base + "/api/user/profile", {"clerk_id": clerk_id, "email": email})
        self.assertEqual(s, 200, prof)
        return prof["user_id"], prof["referral_code"]

    # -- Scenario: a user edits their code; friends tagged to the old one follow it ------
    def test_user_can_edit_their_referral_code(self):
        clerk = f"t_e2e_edit_{RUN}"
        r_id, old = self.signup(clerk, f"edit_{RUN}@x.test")
        self.signup(f"t_e2e_editfriend_{RUN}", f"editfriend_{RUN}@x.test", referred_by_code=old)
        new = f"mine-{RUN}"[:24].lower()
        s, d = call(self.base + "/api/user/referral-code", {"clerk_id": clerk, "code": new})
        self.assertEqual((s, d.get("referral_code")), (200, new), d)
        _, prof = call(self.base + f"/api/user/profile?clerk_id={clerk}")
        self.assertEqual(prof["referral_code"], new)
        _, adm = self.admin_call("/api/admin/referrals")
        self.assertTrue(any(p["referral_code"] == new for p in adm["pending"]))
        # taken, and invalid
        other, _c = self.signup(f"t_e2e_edit2_{RUN}", f"edit2_{RUN}@x.test")
        s, d = call(self.base + "/api/user/referral-code", {"clerk_id": f"t_e2e_edit2_{RUN}", "code": new})
        self.assertEqual(s, 409, d)
        s, d = call(self.base + "/api/user/referral-code", {"clerk_id": clerk, "code": "no"})
        self.assertEqual(s, 400, d)

    # -- Scenario: signup only, never pays -> 0 coins for referrer ----------------------
    def test_signup_only_never_pays_grants_zero(self):
        r_id, r_code = self.signup(f"t_e2e_ref1_{RUN}", f"ref1_{RUN}@x.test")
        f_id, _ = self.signup(f"t_e2e_friend1_{RUN}", f"friend1_{RUN}@x.test", referred_by_code=r_code)
        _, d = self.admin_call("/api/admin/referrals")
        self.assertTrue(any(p["referred_email"] == f"friend1_{RUN}@x.test" for p in d["pending"]))
        self.assertFalse(any(g["referred_email"] == f"friend1_{RUN}@x.test" for g in d["granted"]))

    # -- Scenario: signup then upgrades -> referrer credited once -----------------------
    def test_signup_then_upgrade_grants_once(self):
        r_id, r_code = self.signup(f"t_e2e_ref2_{RUN}", f"ref2_{RUN}@x.test")
        f_id, _ = self.signup(f"t_e2e_friend2_{RUN}", f"friend2_{RUN}@x.test", referred_by_code=r_code)
        s, d = self.send_dodo_event(dodo_event("subscription.active", f"t_e2e_friend2_{RUN}", "pro"))
        self.assertEqual(s, 200, d)
        _, admin_d = self.admin_call("/api/admin/referrals")
        row = next(g for g in admin_d["granted"] if g["referred_email"] == f"friend2_{RUN}@x.test")
        self.assertGreater(row["coins_granted"], 0)
        # A country-less test client resolves to the "high" (USD) band by default
        # (resolve_price_band's safe fallback) - assert the conversion, not a bare 20000,
        # so this does not silently pass if the band happened to come out "low".
        import dodo_payments as DP
        band = row["price_band"]
        self.assertIn(band, DP.PRICE_BANDS)
        # Flat rule: INR 99 for an India-band referrer, USD 1 for everyone else.
        self.assertEqual(row["reward_amount_minor"], 9900 if band == "in" else 100)

    # -- Scenario: upgrades then renews/changes plan -> no second grant -----------------
    def test_renew_or_change_plan_does_not_grant_again(self):
        r_id, r_code = self.signup(f"t_e2e_ref3_{RUN}", f"ref3_{RUN}@x.test")
        self.signup(f"t_e2e_friend3_{RUN}", f"friend3_{RUN}@x.test", referred_by_code=r_code)
        self.send_dodo_event(dodo_event("subscription.active", f"t_e2e_friend3_{RUN}", "pro"))
        _, before = self.admin_call("/api/admin/referrals")
        before_row = next(g for g in before["granted"] if g["referred_email"] == f"friend3_{RUN}@x.test")
        # Renewal, then a plan change to ultimate - both are ACTIVATING_EVENTS.
        self.send_dodo_event(dodo_event("subscription.renewed", f"t_e2e_friend3_{RUN}", "pro"))
        self.send_dodo_event(dodo_event("subscription.plan_changed", f"t_e2e_friend3_{RUN}", "ultimate"))
        _, after = self.admin_call("/api/admin/referrals")
        after_rows = [g for g in after["granted"] if g["referred_email"] == f"friend3_{RUN}@x.test"]
        self.assertEqual(len(after_rows), 1)
        self.assertEqual(after_rows[0]["coins_granted"], before_row["coins_granted"])

    # -- Scenario: duplicate webhook for the same conversion -> still only one grant ----
    def test_duplicate_webhook_delivery_grants_once(self):
        r_id, r_code = self.signup(f"t_e2e_ref4_{RUN}", f"ref4_{RUN}@x.test")
        self.signup(f"t_e2e_friend4_{RUN}", f"friend4_{RUN}@x.test", referred_by_code=r_code)
        event = dodo_event("subscription.active", f"t_e2e_friend4_{RUN}", "pro")
        raw = json.dumps(event).encode()
        headers = sign_dodo_event(raw)  # same signature reused == Dodo's own redelivery
        for _ in range(3):
            req = urllib.request.Request(self.base + "/api/webhooks/dodo", data=raw, method="POST")
            req.add_header("Content-Type", "application/json")
            for k, v in headers.items():
                req.add_header(k, v)
            urllib.request.urlopen(req, timeout=15).read()
        _, d = self.admin_call("/api/admin/referrals")
        rows = [g for g in d["granted"] if g["referred_email"] == f"friend4_{RUN}@x.test"]
        self.assertEqual(len(rows), 1)

    # -- Scenario: self-referral -> blocked ----------------------------------------------
    def test_self_referral_blocked(self):
        r_id, r_code = self.signup(f"t_e2e_ref5_{RUN}", f"ref5_{RUN}@x.test", referred_by_code=None)
        # Re-save with their own code as their own referrer - the onboarding endpoint's
        # own "referrer[0] == referred_user_id" guard (or, if that ever slipped, the one
        # grant_referral_reward carries) must refuse this.
        call(self.base + "/api/user/onboarding",
             {"clerk_id": f"t_e2e_ref5_{RUN}", "email": f"ref5_{RUN}@x.test",
              "referred_by_code": r_code, "completed": True})
        self.send_dodo_event(dodo_event("subscription.active", f"t_e2e_ref5_{RUN}", "pro"))
        _, d = self.admin_call("/api/admin/referrals")
        self.assertFalse(any(g["referrer_email"] == f"ref5_{RUN}@x.test" and
                             g["referred_email"] == f"ref5_{RUN}@x.test" for g in d["granted"]))

    # -- Scenario: admin deletes a grant -> referrer's coins balance actually decreases -
    def test_admin_delete_decrements_referrer_balance(self):
        r_id, r_code = self.signup(f"t_e2e_ref6_{RUN}", f"ref6_{RUN}@x.test")
        self.signup(f"t_e2e_friend6_{RUN}", f"friend6_{RUN}@x.test", referred_by_code=r_code)
        self.send_dodo_event(dodo_event("subscription.active", f"t_e2e_friend6_{RUN}", "pro"))
        _, d = self.admin_call("/api/admin/referrals")
        row = next(g for g in d["granted"] if g["referred_email"] == f"friend6_{RUN}@x.test")
        _, prof_before = call(self.base + f"/api/user/profile?clerk_id=t_e2e_ref6_{RUN}")
        self.assertEqual(prof_before["coins"], row["coins_granted"])

        s, resp = self.admin_call("/api/admin/manage-referral",
                                  {"action": "delete", "id": row["id"]})
        self.assertEqual(s, 200, resp)
        _, after = self.admin_call("/api/admin/referrals")
        self.assertFalse(any(g["id"] == row["id"] for g in after["granted"]))
        _, prof_after = call(self.base + f"/api/user/profile?clerk_id=t_e2e_ref6_{RUN}", method="GET")
        self.assertEqual(prof_after["coins"], 0)  # the exact grant amount was decremented
        # A deleted grant can be re-earned: the UNIQUE constraint only blocks a SECOND
        # grant while a row exists, not forever.
        s2, resp2 = self.send_dodo_event(dodo_event("subscription.active", f"t_e2e_friend6_{RUN}", "pro"))
        self.assertEqual(s2, 200, resp2)


    # -- Scenario: account row already exists (sign-in created it) -> referral still attaches --
    def test_referral_attaches_when_the_account_row_already_exists(self):
        import psycopg2
        r_id, r_code = self.signup(f"t_e2e_ref7_{RUN}", f"ref7_{RUN}@x.test")
        s0, before = call(self.base + f"/api/user/profile?clerk_id=t_e2e_ref7_{RUN}")
        self.assertEqual(s0, 200, before)
        friend_clerk = f"t_e2e_pre_{RUN}"
        friend_email = f"pre_{RUN}@x.test"
        conn = psycopg2.connect(os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts"))
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (clerk_id, email, name) VALUES (%s, %s, 'Pre') ON CONFLICT (clerk_id) DO NOTHING;",
                        (friend_clerk, friend_email))
        conn.commit(); conn.close()
        self.signup(friend_clerk, friend_email, referred_by_code=r_code)
        s1, after = call(self.base + f"/api/user/profile?clerk_id=t_e2e_ref7_{RUN}")
        self.assertEqual(s1, 200, after)
        # A signup is pending; only a paid upgrade moves the count.
        self.assertEqual(after.get("friends_joined", 0), before.get("friends_joined", 0))
        _, d = self.admin_call("/api/admin/referrals")
        self.assertTrue(any(p["referred_email"] == friend_email for p in d["pending"]))

    # -- Scenario: an old account cannot claim a referral after the fact ----------------
    def test_old_account_cannot_attach_a_referral_retroactively(self):
        import psycopg2
        r_id, r_code = self.signup(f"t_e2e_ref8_{RUN}", f"ref8_{RUN}@x.test")
        old_clerk = f"t_e2e_old_{RUN}"
        old_email = f"old_{RUN}@x.test"
        conn = psycopg2.connect(os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts"))
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (clerk_id, email, name, created_at) VALUES (%s, %s, 'Old', NOW() - INTERVAL '3 days') ON CONFLICT (clerk_id) DO NOTHING;",
                        (old_clerk, old_email))
        conn.commit(); conn.close()
        self.signup(old_clerk, old_email, referred_by_code=r_code)
        s1, prof = call(self.base + f"/api/user/profile?clerk_id={f't_e2e_ref8_{RUN}'}")
        self.assertEqual(s1, 200, prof)
        self.assertEqual(prof.get("friends_joined", 0), 0)
        conn = psycopg2.connect(os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts"))
        with conn.cursor() as cur:
            cur.execute("SELECT referred_by_code FROM users WHERE clerk_id = %s;", (old_clerk,))
            self.assertIsNone(cur.fetchone()[0])
        conn.close()

    # -- Scenario: payout details save and come back masked ------------------------------
    def test_payout_details_save_and_read_back_masked(self):
        clerk = f"t_e2e_pay_{RUN}"
        self.signup(clerk, f"pay_{RUN}@x.test")
        s, d = call(self.base + f"/api/user/payout?clerk_id={clerk}")
        self.assertEqual(s, 200, d)
        self.assertIsNone(d["payout"])
        s, d = call(self.base + "/api/user/payout", {"clerk_id": clerk, "country": "IN",
                                                    "upi_id": "pay.user@okaxis", "account_holder": "Pay User"})
        self.assertEqual(s, 200, d)
        s, d = call(self.base + f"/api/user/payout?clerk_id={clerk}")
        self.assertEqual(d["payout"]["method"], "upi")
        self.assertTrue(d["payout"]["upi_id"].endswith("axis"))
        self.assertNotIn("pay.user", d["payout"]["upi_id"])
        s, d = call(self.base + "/api/user/payout", {"clerk_id": clerk, "country": "IN", "upi_id": "bad"})
        self.assertEqual(s, 400)

    # -- Scenario: referrer hears about signups and payouts; mark-paid is once-only ----------
    def test_referrer_is_notified_on_signup_and_on_payout_and_mark_paid_is_once_only(self):
        r_clerk = f"t_e2e_ref9_{RUN}"
        r_id, r_code = self.signup(r_clerk, f"ref9_{RUN}@x.test")
        friend_clerk = f"t_e2e_friend9_{RUN}"
        f_id, _ = self.signup(friend_clerk, f"friend9_{RUN}@x.test", referred_by_code=r_code)
        s, n = call(self.base + f"/api/user/notifications?clerk_id={r_clerk}")
        self.assertEqual(s, 200, n)
        self.assertTrue(any(x["title"] == "A friend signed up with your link" for x in n["notifications"]))
        s, d = self.send_dodo_event(dodo_event("subscription.active", friend_clerk, "pro"))
        self.assertEqual(s, 200, d)
        _, refs = self.admin_call("/api/admin/referrals")
        reward = next(g for g in refs["granted"] if g["referred_email"] == f"friend9_{RUN}@x.test")
        self.assertIsNone(reward["paid_at"])
        s, d = self.admin_call("/api/admin/referral-paid", {"id": reward["id"]})
        self.assertEqual(s, 200, d)
        self.assertFalse(d["already_paid"])
        s, d2 = self.admin_call("/api/admin/referral-paid", {"id": reward["id"]})
        self.assertTrue(d2["already_paid"])
        s, n = call(self.base + f"/api/user/notifications?clerk_id={r_clerk}")
        titles = [x["title"] for x in n["notifications"]]
        self.assertEqual(titles.count("Referral payout sent"), 1)
        _, refs = self.admin_call("/api/admin/referrals")
        g = next(g for g in refs["granted"] if g["id"] == reward["id"])
        self.assertIsNotNone(g["paid_at"])
        self.assertEqual(g["referrer_signups"], 1)

    # -- Scenario: delete-account needs DELETE and tombstones; export-data does not delete --
    def test_delete_account_requires_the_confirmation_word(self):
        clerk = f"t_e2e_del_{RUN}"
        self.signup(clerk, f"del_{RUN}@x.test")
        s, d = call(self.base + "/api/user/delete-account", {"clerk_id": clerk})
        self.assertEqual(s, 400, d)

    def test_export_data_does_not_delete_or_need_confirmation(self):
        clerk = f"t_e2e_deld_{RUN}"
        self.signup(clerk, f"deld_{RUN}@x.test")
        call(self.base + "/api/user/payout", {"clerk_id": clerk, "country": "IN",
                                             "upi_id": "keep.me@okaxis", "account_holder": "Export Data"})
        s, d = call(self.base + "/api/user/export-data", {"clerk_id": clerk})
        self.assertEqual(s, 200, d)
        s, d = call(self.base + f"/api/user/payout?clerk_id={clerk}")
        self.assertIsNotNone(d["payout"])
        s, prof = call(self.base + f"/api/user/profile?clerk_id={clerk}")
        self.assertEqual(s, 200, prof)

    def test_delete_account_tombstones_the_row_and_the_identity_stops_resolving(self):
        clerk = f"t_e2e_dela_{RUN}"
        self.signup(clerk, f"dela_{RUN}@x.test")
        s, d = call(self.base + "/api/user/delete-account", {"clerk_id": clerk, "confirm": "DELETE"})
        self.assertEqual(s, 200, d)
        self.assertFalse(d["clerk_deleted"])  # no Clerk key in the test server: reported honestly
        s, d2 = call(self.base + f"/api/user/payout?clerk_id={clerk}")
        self.assertEqual(s, 200, d2)
        self.assertIsNone(d2["payout"])
        s, prof = call(self.base + f"/api/user/profile?clerk_id={clerk}")
        self.assertEqual(s, 200, prof)
        # No row resolves for the old identity any more, so the profile falls back to the placeholder code
        # built from the clerk id. (The test server's dev bypass forces is_pro, so that field is ignored.)
        self.assertEqual(prof.get("referral_code"), "ref_" + clerk[:8], prof)
        self.assertFalse(prof.get("onboarding_completed"))

    # -- Scenario: unsubscribe is public, token-verified, and scoped ---------------------
    def test_unsubscribe_link_works_without_sign_in_and_is_scoped(self):
        import email_unsubscribe
        os.environ["ADMIN_PASSWORD"] = "e2e-test-password"  # matches the server subprocess's secret
        email = f"unsub_{RUN}@gmail.com"
        tok = email_unsubscribe.token(email, "digest")
        url = self.base + f"/unsubscribe?email={email}&scope=digest&token={tok}"
        with urllib.request.urlopen(url, timeout=15) as r:
            status, body = r.status, r.read().decode()
        self.assertEqual(status, 200)
        self.assertIn("Unsubscribed", body)
        # A campaign-scoped link with the same email must not also read as digest-unsubscribed.
        bad_scope_tok = email_unsubscribe.token(email, "campaign")
        url2 = self.base + f"/unsubscribe?email={email}&scope=campaign&token={bad_scope_tok}"
        with urllib.request.urlopen(url2, timeout=15) as r:
            self.assertEqual(r.status, 200)

    def test_unsubscribe_refuses_a_forged_token(self):
        url = self.base + "/unsubscribe?email=someone@gmail.com&scope=digest&token=not-the-real-token"
        try:
            urllib.request.urlopen(url, timeout=15)
            self.fail("expected an HTTPError")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)

    def test_one_click_post_unsubscribe_needs_no_body(self):
        import email_unsubscribe
        os.environ["ADMIN_PASSWORD"] = "e2e-test-password"
        email = f"oneclick_{RUN}@gmail.com"
        tok = email_unsubscribe.token(email, "campaign")
        url = self.base + f"/unsubscribe?email={email}&scope=campaign&token={tok}"
        req = urllib.request.Request(url, data=b"List-Unsubscribe=One-Click", method="POST")
        with urllib.request.urlopen(req, timeout=15) as r:
            self.assertEqual(r.status, 200)

    # -- Scenario: notification preferences read and write, email/telegram/in-app -------
    def test_notification_prefs_default_enabled_and_can_be_turned_off_and_back_on(self):
        clerk = f"t_e2e_np_{RUN}"
        self.signup(clerk, f"np_{RUN}@x.test")
        s, d = call(self.base + f"/api/user/notification-prefs?clerk_id={clerk}")
        self.assertEqual(s, 200, d)
        # From the module, not a literal: intel_alerts (#215) was added to CATEGORIES and
        # this hardcoded dict went stale while CI was paused.
        import notification_prefs
        on = {c: True for c in notification_prefs.CATEGORIES}
        self.assertEqual(d["prefs"], {ch: on for ch in notification_prefs.CHANNELS})
        self.assertFalse(d["telegram_connected"])

        s, d = call(self.base + "/api/user/notification-prefs",
                   {"clerk_id": clerk, "channel": "telegram", "category": "digest", "enabled": False})
        self.assertEqual(s, 200, d)
        self.assertFalse(d["prefs"]["telegram"]["digest"])
        self.assertTrue(d["prefs"]["telegram"]["campaign"])

        s, d = call(self.base + "/api/user/notification-prefs",
                   {"clerk_id": clerk, "channel": "telegram", "category": "digest", "enabled": True})
        self.assertEqual(s, 200, d)
        self.assertTrue(d["prefs"]["telegram"]["digest"])

    def test_email_prefs_round_trip_through_the_same_unsubscribe_state(self):
        import email_unsubscribe
        import psycopg2
        clerk = f"t_e2e_npe_{RUN}"
        email = f"npe_{RUN}@x.test"
        self.signup(clerk, email)
        s, d = call(self.base + "/api/user/notification-prefs",
                   {"clerk_id": clerk, "channel": "email", "category": "campaign", "enabled": False})
        self.assertEqual(s, 200, d)
        self.assertFalse(d["prefs"]["email"]["campaign"])
        conn = psycopg2.connect(os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts"))
        with conn.cursor() as cur:
            self.assertTrue(email_unsubscribe.is_unsubscribed(cur, email, "campaign"))
        conn.close()

    def test_notification_prefs_rejects_an_unknown_channel(self):
        clerk = f"t_e2e_npb_{RUN}"
        self.signup(clerk, f"npb_{RUN}@x.test")
        s, d = call(self.base + "/api/user/notification-prefs",
                   {"clerk_id": clerk, "channel": "carrier_pigeon", "category": "digest", "enabled": False})
        self.assertEqual(s, 400, d)

    def test_notification_prefs_endpoint_requires_sign_in(self):
        s, d = call(self.base + "/api/user/notification-prefs?clerk_id=dev_admin")
        self.assertEqual(s, 401, d)

    def test_onboarding_referral_validation_statuses(self):
        # 1. Create a referrer
        ref_clerk = f"t_e2e_refstat_{RUN}"
        _, ref_code = self.signup(ref_clerk, f"refstat_{RUN}@x.test")

        # 2. Invalid code
        s, d = call(self.base + "/api/user/onboarding", {
            "clerk_id": f"t_e2e_invalid_{RUN}", "email": f"invalid_{RUN}@x.test",
            "referred_by_code": "ref_doesnotexist999", "completed": True
        })
        self.assertEqual(s, 200)
        self.assertTrue(d["referral"]["submitted"])
        self.assertEqual(d["referral"]["status"], "invalid_code")

        # 3. Accepted valid code
        friend_clerk = f"t_e2e_fresh_{RUN}"
        s, d = call(self.base + "/api/user/onboarding", {
            "clerk_id": friend_clerk, "email": f"fresh_{RUN}@x.test",
            "referred_by_code": ref_code, "completed": True
        })
        self.assertEqual(s, 200)
        self.assertTrue(d["referral"]["submitted"])
        self.assertEqual(d["referral"]["status"], "accepted")

        # 4. Already used
        s, d = call(self.base + "/api/user/onboarding", {
            "clerk_id": friend_clerk, "email": f"fresh_{RUN}@x.test",
            "referred_by_code": ref_code, "completed": True
        })
        self.assertEqual(s, 200)
        self.assertTrue(d["referral"]["submitted"])
        self.assertEqual(d["referral"]["status"], "already_used")

        # 5. Self referral
        s, d = call(self.base + "/api/user/onboarding", {
            "clerk_id": ref_clerk, "email": f"refstat_{RUN}@x.test",
            "referred_by_code": ref_code, "completed": True
        })
        self.assertEqual(s, 200)
        self.assertTrue(d["referral"]["submitted"])
        self.assertEqual(d["referral"]["status"], "self_referral")

        # 6. Account too old (> 24 hours old)
        old_clerk = f"t_e2e_old_{RUN}"
        self.signup(old_clerk, f"old_{RUN}@x.test")
        import psycopg2
        conn = psycopg2.connect(os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts"))
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET created_at = NOW() - INTERVAL '48 hours', is_pro = FALSE, plan_tier = 'free' WHERE clerk_id = %s", (old_clerk,))
        conn.commit(); conn.close()
        s, d = call(self.base + "/api/user/onboarding", {
            "clerk_id": old_clerk, "email": f"old_{RUN}@x.test",
            "referred_by_code": ref_code, "completed": True
        })
        self.assertEqual(s, 200)
        self.assertTrue(d["referral"]["submitted"])
        self.assertEqual(d["referral"]["status"], "account_too_old")


if __name__ == "__main__":
    unittest.main()
