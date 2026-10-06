"""Production is the default everywhere. Dev and test values must be set on purpose.

Guards the defaults that shipped as dev/test for months: the Clerk development instance and
Dodo's test host. A regression here serves the dev sign-in to real users or sends real
checkouts to the test API, so it fails the build rather than waiting for a report.
"""
import base64
import os
import pathlib
import unittest
from unittest import mock

SCRAPER = pathlib.Path(__file__).resolve().parent.parent
PROD_HOST = "clerk.guaqai.me"
DEV_MARKERS = ("exciting-blowfish", "clerk.accounts.dev", "pk_test_")


def _pk_for(host: str, prefix: str = "pk_live") -> str:
    return f"{prefix}_" + base64.b64encode((host + "$").encode()).decode().rstrip("=")


class ClerkDefaults(unittest.TestCase):
    def test_publishable_key_decodes_to_the_frontend_host(self):
        # pk_<env>_ + base64("<host>$") is how Clerk encodes the host, so the key and the host
        # cannot silently disagree.
        import dashboard
        self.assertEqual(dashboard.CLERK_FRONTEND_API, PROD_HOST)
        self.assertEqual(dashboard.CLERK_PUBLISHABLE_KEY, _pk_for(PROD_HOST))
        self.assertTrue(dashboard.CLERK_PUBLISHABLE_KEY.startswith("pk_live_"))

    def test_security_engine_verifies_against_the_production_jwks(self):
        import security_engine
        self.assertEqual(security_engine.CLERK_FRONTEND_API, PROD_HOST)
        self.assertEqual(security_engine._CLERK_JWKS_URL,
                         f"https://{PROD_HOST}/.well-known/jwks.json")


class DodoDefaults(unittest.TestCase):
    def test_unset_environment_means_live_mode(self):
        import dodo_payments
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DODO_ENVIRONMENT", None)
            import importlib
            importlib.reload(dodo_payments)
            self.assertEqual(dodo_payments.ENVIRONMENT, "live_mode")
            self.assertEqual(dodo_payments.API_BASE, "https://live.dodopayments.com")
        importlib.reload(dodo_payments)

    def test_a_typo_falls_back_to_live_not_test(self):
        import dodo_payments
        with mock.patch.dict(os.environ, {"DODO_ENVIRONMENT": "production"}):
            import importlib
            importlib.reload(dodo_payments)
            self.assertEqual(dodo_payments.ENVIRONMENT, "live_mode")
        importlib.reload(dodo_payments)


class NoDevRemnantsInDefaults(unittest.TestCase):
    """Only the default values are checked. Comments and env.example may describe dev."""

    FILES = ["dashboard.py", "security_engine.py", "legal_pages.py", "dodo_payments.py",
             "deployment/docker-compose.yml"]

    def test_default_values_carry_no_dev_or_test_marker(self):
        for name in self.FILES:
            text = (SCRAPER / name).read_text(encoding="utf-8")
            for lineno, line in enumerate(text.splitlines(), 1):
                if line.lstrip().startswith("#"):
                    continue
                for marker in DEV_MARKERS:
                    with self.subTest(file=name, line=lineno, marker=marker):
                        self.assertNotIn(marker, line)

    def test_legal_source_names_the_production_host(self):
        for html in (SCRAPER / "legal").glob("*.html"):
            with self.subTest(file=html.name):
                self.assertNotIn("exciting-blowfish", html.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()


class LegacyProductIds(unittest.TestCase):
    """Subscriptions on products replaced in the 2026-10 rebuild must still resolve to a tier."""

    def test_pre_rebuild_products_resolve_to_their_tier(self):
        import dodo_payments
        self.assertEqual(dodo_payments.tier_for_product("pdt_0NmTMnKftZFVZ9OdcI4yd"), "pro")
        self.assertEqual(dodo_payments.tier_for_product("pdt_0NmTMnO6yXe9dgN1c7OwP"), "ultimate")
        self.assertEqual(dodo_payments.tier_for_product("pdt_0NoB9EXtwG1sGNVsv0iDe"), "ultimate")

    def test_active_legacy_subscription_is_entitled(self):
        import dodo_payments
        tier, sub = dodo_payments.entitlement_from_subscriptions(
            [{"subscription_id": "sub_x", "status": "active", "product_id": "pdt_0NmTMnO6yXe9dgN1c7OwP"}])
        self.assertEqual((tier, sub), ("ultimate", "sub_x"))
