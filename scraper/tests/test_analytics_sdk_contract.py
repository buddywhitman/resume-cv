"""analytics.py against the posthog SDK that is actually installed.

From 13 Oct to 15 Dec 2026 every server-side PostHog event was lost: analytics.capture
called `_client.capture(event, distinct_id=...)`, which binds on posthog 4+ but raises
"got multiple values for argument 'distinct_id'" on the pinned 3.7.4 (its signature is
capture(distinct_id=None, event=None, ...)), and the exception was logged at debug. The
mocks in the other analytics tests accepted any call shape, so nothing failed.

These tests build a real SDK client (no network: send=False / a fake consumer queue) and
check that what analytics.py sends binds to that client's signature and lands in its queue
with the right event, distinct id, uuid and properties. CI installs requirements.txt, so
this runs against the pinned version; locally it runs against whatever is installed.
"""
import inspect
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

try:
    import posthog as _ph
    from posthog import Posthog
except ImportError:          # pragma: no cover - requirements.txt installs it
    Posthog = None

import analytics


def _client():
    """A real client whose queue we can read. `send=False` keeps it off the network on
    every version that has it; the queue is where capture() puts the message."""
    kwargs = {"project_api_key": "phc_test", "host": "http://127.0.0.1:9"}
    params = inspect.signature(Posthog.__init__).parameters
    if "send" in params:
        kwargs["send"] = False
    if "sync_mode" in params:
        kwargs["sync_mode"] = False
    if "super_properties" in params:
        kwargs["super_properties"] = {"component": "test"}
    c = Posthog(**kwargs)
    return c


def _drain(c):
    out = []
    q = getattr(c, "queue", None)
    while q is not None and not q.empty():
        out.append(q.get_nowait())
    return out


@unittest.skipIf(Posthog is None, "posthog not installed")
class SdkContract(unittest.TestCase):
    def setUp(self):
        self.c = _client()
        self._p = [mock.patch.object(analytics, "_client", self.c),
                   mock.patch.object(analytics, "_initialised", True)]
        for p in self._p:
            p.start()
        # Record what reaches the SDK without depending on its queue internals.
        self.calls = []
        real = self.c.capture
        sig = inspect.signature(real)

        def spy(*a, **kw):
            sig.bind(*a, **kw)          # raises TypeError exactly as the SDK would
            self.calls.append(kw)
            return real(*a, **kw)
        self._spy = mock.patch.object(self.c, "capture", side_effect=spy)
        self._spy.start()

    def tearDown(self):
        self._spy.stop()
        for p in self._p:
            p.stop()

    def test_capture_binds_and_reaches_the_sdk(self):
        with self.assertNoLogs("job_scraper.analytics", level="WARNING"):
            analytics.capture("plan_changed", "user_1", plan_tier="pro")
        self.assertEqual(len(self.calls), 1, f"posthog {getattr(_ph, 'VERSION', '?')}")
        kw = self.calls[0]
        self.assertEqual(kw["event"], "plan_changed")
        self.assertEqual(kw["distinct_id"], "user_1")
        self.assertEqual(kw["properties"]["plan_tier"], "pro")

    def test_insert_id_becomes_a_stable_uuid(self):
        import datetime
        ts = datetime.datetime(2026, 12, 15, 10, 0, tzinfo=datetime.timezone.utc)
        analytics.capture("payment_succeeded", "u", insert_id="wh_1", timestamp=ts, revenue=9.0)
        analytics.capture("payment_succeeded", "u", insert_id="wh_1", timestamp=ts, revenue=9.0)
        uuids = {kw.get("uuid") for kw in self.calls}
        self.assertEqual(len(uuids), 1)
        self.assertTrue(next(iter(uuids)))
        self.assertEqual(self.calls[0]["timestamp"], ts)
        self.assertNotIn("insert_id", self.calls[0]["properties"])

    def test_identify_sets_and_sets_once(self):
        analytics.identify("u", plan_tier="pro", set_once={"first_paid_at": "2026-12-15"})
        kw = self.calls[0]
        self.assertEqual(kw["event"], "$identify")
        self.assertEqual(kw["properties"]["$set"], {"plan_tier": "pro"})
        self.assertEqual(kw["properties"]["$set_once"], {"first_paid_at": "2026-12-15"})

    def test_a_failing_sdk_warns_once_not_silently(self):
        analytics._WARNED.clear()
        with mock.patch.object(self.c, "capture", side_effect=TypeError("boom")):
            with self.assertLogs("job_scraper.analytics", level="WARNING") as cm:
                analytics.capture("x", "u")
                analytics.capture("x", "u")
        self.assertEqual(len([r for r in cm.records if r.levelname == "WARNING"]), 1)

    def test_init_kwargs_bind_to_this_sdk(self):
        """init() passes these keywords; an unknown one would make init fail closed."""
        params = inspect.signature(Posthog.__init__).parameters
        for name in ("project_api_key", "host", "flush_at", "flush_interval", "max_retries",
                     "enable_exception_autocapture", "super_properties"):
            self.assertIn(name, params, f"posthog {getattr(_ph, 'VERSION', '?')} has no {name}")


if __name__ == "__main__":
    unittest.main()
