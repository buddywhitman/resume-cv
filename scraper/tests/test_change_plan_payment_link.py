"""Pro -> Ultimate upgrades go through a hosted payment link (the saved mandate is capped at
the Pro price, so a direct charge fails with LIMIT_EXCEEDED), falling back to the saved method
only when Dodo rejects the link option."""
import io
import unittest
import urllib.error
from unittest import mock

import dodo_payments as dp


def _422():
    return urllib.error.HTTPError("u", 422, "x", {}, io.BytesIO(b'{"code":"UNPROCESSABLE"}'))


class ChangePlanLink(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(dp.PRODUCT_IDS, {"ultimate": "pdt_u", "pro": "pdt_p"})
        p.start()
        self.addCleanup(p.stop)

    def test_link_first(self):
        with mock.patch.object(dp, "_api", return_value={"payment_link": "https://pay/x"}) as api:
            out = dp.change_plan("sub_1", "ultimate", return_url="https://r")
        sent = api.call_args[0][2]
        self.assertTrue(sent["collect_via_payment_link"])
        self.assertEqual(sent["return_url"], "https://r")
        self.assertEqual(out, {"changed": True, "payment_link": "https://pay/x"})

    def test_falls_back_when_link_capability_off(self):
        calls = []

        def fake(method, path, body=None, **kw):
            calls.append(body)
            if body.get("collect_via_payment_link"):
                raise _422()
            return {}
        with mock.patch.object(dp, "_api", side_effect=fake):
            out = dp.change_plan("sub_1", "ultimate")
        self.assertEqual(len(calls), 2)
        self.assertNotIn("collect_via_payment_link", calls[1])
        self.assertEqual(out, {"changed": True, "payment_link": ""})

    def test_in_progress_409_is_explained(self):
        e = urllib.error.HTTPError("u", 409, "x", {}, io.BytesIO(
            b'{"code":"PLAN_CHANGE_PAYMENT_IN_PROGRESS"}'))
        with mock.patch.object(dp, "_api", side_effect=e):
            out = dp.change_plan("sub_1", "ultimate")
        self.assertEqual(out["code"], "plan_change_in_progress")
        self.assertNotIn("Could not change", out["error"])


if __name__ == "__main__":
    unittest.main()
