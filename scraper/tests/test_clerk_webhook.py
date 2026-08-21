"""Verifies security_engine.verify_clerk_webhook — the signature check gating
POST /api/webhooks/clerk, the only path that syncs Clerk Billing upgrades/downgrades
into Postgres. A forged or unsigned request must never be accepted as a real billing
event (that's a free-upgrade vector); a correctly-signed one must be.
"""
import base64
import hashlib
import hmac
import json
import os
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

SECRET = "whsec_" + base64.b64encode(b"test-signing-secret-bytes-32b!!!").decode()
os.environ["CLERK_WEBHOOK_SIGNING_SECRET"] = SECRET

import security_engine  # noqa: E402


def sign(svix_id, svix_timestamp, body: bytes) -> str:
    secret_bytes = base64.b64decode(SECRET.split("_", 1)[1])
    signed_content = f"{svix_id}.{svix_timestamp}.{body.decode()}".encode()
    sig = base64.b64encode(hmac.new(secret_bytes, signed_content, hashlib.sha256).digest()).decode()
    return f"v1,{sig}"


class TestClerkWebhookVerification(unittest.TestCase):
    def setUp(self):
        self.body = json.dumps({"type": "subscription.active", "data": {"id": "sub_1"}}).encode()
        self.svix_id = "msg_test123"
        self.svix_timestamp = str(int(time.time()))

    def test_valid_signature_accepted(self):
        headers = {
            "svix-id": self.svix_id,
            "svix-timestamp": self.svix_timestamp,
            "svix-signature": sign(self.svix_id, self.svix_timestamp, self.body),
        }
        evt = security_engine.verify_clerk_webhook(self.body, headers)
        self.assertIsNotNone(evt)
        self.assertEqual(evt["type"], "subscription.active")

    def test_forged_signature_rejected(self):
        headers = {
            "svix-id": self.svix_id,
            "svix-timestamp": self.svix_timestamp,
            "svix-signature": "v1," + base64.b64encode(b"garbage").decode(),
        }
        self.assertIsNone(security_engine.verify_clerk_webhook(self.body, headers))

    def test_missing_headers_rejected(self):
        self.assertIsNone(security_engine.verify_clerk_webhook(self.body, {}))

    def test_stale_timestamp_rejected(self):
        old_ts = str(int(time.time()) - 3600)
        headers = {
            "svix-id": self.svix_id,
            "svix-timestamp": old_ts,
            "svix-signature": sign(self.svix_id, old_ts, self.body),
        }
        self.assertIsNone(security_engine.verify_clerk_webhook(self.body, headers))

    def test_tampered_body_rejected(self):
        headers = {
            "svix-id": self.svix_id,
            "svix-timestamp": self.svix_timestamp,
            "svix-signature": sign(self.svix_id, self.svix_timestamp, self.body),
        }
        tampered = self.body.replace(b"subscription.active", b"subscription.pastDue")
        self.assertIsNone(security_engine.verify_clerk_webhook(tampered, headers))

    def test_no_secret_configured_rejects_everything(self):
        os.environ["CLERK_WEBHOOK_SIGNING_SECRET"] = ""
        security_engine.CLERK_WEBHOOK_SIGNING_SECRET = ""
        try:
            headers = {
                "svix-id": self.svix_id,
                "svix-timestamp": self.svix_timestamp,
                "svix-signature": sign(self.svix_id, self.svix_timestamp, self.body),
            }
            self.assertIsNone(security_engine.verify_clerk_webhook(self.body, headers))
        finally:
            security_engine.CLERK_WEBHOOK_SIGNING_SECRET = SECRET


if __name__ == "__main__":
    unittest.main()
