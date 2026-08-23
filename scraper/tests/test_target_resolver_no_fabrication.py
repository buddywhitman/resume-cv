"""The resolver must never invent a target it could not verify.

`targets.json` reached 4,962 entries of which only 2,143 were real (ADR 015), and the
mechanism was never a bad list — it was this resolver, running on *every scrape*, so each
cleanup was undone by the next run. Four separate paths produced bad entries:

  * an unconditional `https://{company}.com` hard fallback that required no request;
  * a "first non-generic organic domain" pick off a Yahoo search result;
  * a bare 200 on `{name}.com/careers`, which `next.com` satisfies by redirecting to
    `apple.com` — attributing Apple's entire site to Next plc;
  * an ATS slug lifted from a search result with no identity check, so a misspelt folder
    adopted the correctly-spelt company's real board.

The last one is the nastiest of the four: it produces a target that is live, verified,
and full of genuine jobs — belonging to somebody else. These tests pin all four shut.
"""
import asyncio
import unittest

from target_resolver import (JUNK_FOLDER, host_matches_company, resolve_target,
                             slug_matches_company, stems_match)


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


class TestSearchCannotAdoptAnotherCompanysBoard(unittest.TestCase):
    """A search engine silently corrects a misspelt query, and the corrected company's
    board is real.

    The vault folder `felxport` (a typo for Flexport) resolved, via Yahoo, to Greenhouse
    slug `flexport` — Flexport's genuine board with genuine jobs. The content check that
    stops empty boards passes it happily, so Flexport's roles would have been ingested
    under the company name "Felxport". `golbalfoundries` and `coackroach-labs` are the
    same shape.

    Containment is the right test here precisely because it is *not* fuzzy: it rejects a
    transposition, where edit-distance matching would wave it through.
    """

    def test_typo_folders_do_not_adopt_the_corrected_companys_board(self):
        for slug, folder in [("flexport", "felxport"),
                             ("globalfoundries", "golbalfoundries"),
                             ("cockroachlabs", "coackroach-labs")]:
            self.assertFalse(slug_matches_company(slug, folder, folder.title()),
                             f"{folder!r} must not claim {slug!r}'s board")

    def test_legitimate_slug_variants_still_match(self):
        self.assertTrue(slug_matches_company("abb", "abb-india", "Abb India"))
        self.assertTrue(slug_matches_company("soundcloud71", "soundcloud", "SoundCloud"))
        self.assertTrue(slug_matches_company("canonical", "canonical", "Canonical"))

    def test_unrelated_slug_is_rejected(self):
        self.assertFalse(slug_matches_company("artie", "visajobs.xyz", "VisaJobs"))

    def test_every_search_discovered_slug_is_gated(self):
        """All four ATS branches in the search fallback must check identity — one
        ungated branch is enough to reintroduce the whole bug."""
        import inspect
        import target_resolver
        src = inspect.getsource(target_resolver.resolve_target)
        self.assertEqual(
            src.count("slug_matches_company"), 4,
            "each of the greenhouse/lever/ashby/smartrecruiters search branches must "
            "identity-check its slug")


if __name__ == "__main__":
    unittest.main()
