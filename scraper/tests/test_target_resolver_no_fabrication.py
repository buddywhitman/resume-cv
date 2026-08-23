"""The resolver must never invent a target it could not verify.

`targets.json` reached 4,962 entries of which only 2,143 were real (ADR 015), and the
mechanism was never a bad list — it was this resolver, running on *every scrape*, so each
cleanup was undone by the next run. Three separate paths produced fabrications:

  * an unconditional `https://{company}.com` hard fallback that required no request;
  * a "first non-generic organic domain" pick off a Yahoo search result;
  * a bare 200 on `{name}.com/careers`, which `next.com` satisfies by redirecting to
    `apple.com` — attributing Apple's entire site to Next plc.

These tests pin all three shut.
"""
import asyncio
import unittest

from target_resolver import JUNK_FOLDER, host_matches_company, resolve_target


class _NeverResolves:
    """An httpx-shaped client where nothing exists, so only fabrication could return."""

    async def head(self, url, **kw):
        raise ConnectionError("no such host")

    async def get(self, url, **kw):
        raise ConnectionError("no such host")


class TestNoFabrication(unittest.TestCase):
    def test_unresolvable_company_yields_no_target(self):
        """The whole point: nothing verifiable in, nothing invented out."""
        got = asyncio.run(resolve_target(
            _NeverResolves(), asyncio.Semaphore(4),
            "definitely-not-a-real-company-xyz", asyncio.Semaphore(1)))
        self.assertIsNone(got, "resolver fabricated a target for an unresolvable company")


class TestHostIdentity(unittest.TestCase):
    def test_cross_domain_redirect_is_rejected(self):
        # The real regression: next.com/careers 200s by landing on apple.com.
        self.assertFalse(host_matches_company(
            "https://www.apple.com/?cid=oas-us-domains-next.com", "next"))

    def test_same_host_is_accepted(self):
        self.assertTrue(host_matches_company("https://www.revolut.com/careers/", "revolut"))

    def test_region_suffixed_id_matches_parent_host(self):
        self.assertTrue(host_matches_company("https://www.abb.com/careers", "abb-india"))

    def test_unrelated_host_is_rejected(self):
        self.assertFalse(host_matches_company("https://www.yahoo.com", "new folder (4)"))

    def test_empty_inputs_do_not_match(self):
        self.assertFalse(host_matches_company("", "acme"))
        self.assertFalse(host_matches_company("https://acme.com", ""))


class TestJunkFolders(unittest.TestCase):
    def test_windows_scratch_directories_are_not_companies(self):
        for name in ["new folder", "New Folder (3)", "untitled", "tmp", "test", "1234",
                     "copy of nvidia", "archive"]:
            self.assertTrue(JUNK_FOLDER.match(name.lower()), f"{name!r} should be skipped")

    def test_real_companies_are_kept(self):
        for name in ["nvidia", "abb-india", "atlas-copco", "10x-genomics", "icon-plc"]:
            self.assertFalse(JUNK_FOLDER.match(name), f"{name!r} should be kept")


if __name__ == "__main__":
    unittest.main()
