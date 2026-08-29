"""Remote arrangement and visa sponsorship tagging.

Both were effectively unusable as filters before this:

* `work_arrangement` was 90.4% "unspecified" — the pattern didn't know "home based",
  "home office" or "telecommute", which is how 796 live rows state remote working.
* `location_scope` flattened region-restricted remote: "Remote - EMEA" and "USA (home
  based)" both returned "remote", so a role nobody outside EMEA (or outside the US) can
  take was published as location-independent. 429 live rows state a region.
* `visa_supported` was NULL on 186,236 of 186,250 rows. Sponsorship is stated in the
  description, and the tagger only saw `description[:8000]` — while "we are unable to
  offer sponsorship" is closing boilerplate that sits past that cap.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sector_adapters import classify_market_location_scope as scope
from hierarchical_tagger import tag_job_hierarchical


def tag(title="Software Engineer", location="", desc=""):
    return tag_job_hierarchical(title, location, desc)


class TestRegionRestrictedRemote(unittest.TestCase):
    def test_remote_with_a_region_is_not_globally_remote(self):
        """The reported gap: an SF user was shown "Home based - EMEA"."""
        for loc in ["Remote - EMEA", "Remote (EMEA)", "APAC (Remote)",
                    "Home based - EMEA", "Remote - LATAM", "Remote, APJ"]:
            with self.subTest(loc=loc):
                self.assertEqual(scope(loc), "multiple")

    def test_remote_with_a_country_resolves_to_that_country(self):
        for loc, want in [("USA (home based)", "us"), ("China (home based)", "cn"),
                          ("Remote - US", "us"), ("Germany - Remote", "de")]:
            with self.subTest(loc=loc):
                self.assertEqual(scope(loc), want)

    def test_unqualified_remote_is_still_remote(self):
        for loc in ["Remote", "Work from home", "Fully Remote", "Anywhere"]:
            with self.subTest(loc=loc):
                self.assertEqual(scope(loc), "remote")

    def test_worldwide_and_global_widen_rather_than_restrict(self):
        """These name a region word but mean the opposite of a restriction."""
        for loc in ["Remote - Worldwide", "Remote - Global", "Remote (Global)"]:
            with self.subTest(loc=loc):
                self.assertEqual(scope(loc), "remote")


class TestWorkArrangement(unittest.TestCase):
    def test_previously_missed_remote_phrasings(self):
        for loc in ["USA (home based)", "GBR, Home Office", "Telecommute",
                    "Home-based", "Teletrabajo"]:
            with self.subTest(loc=loc):
                self.assertEqual(tag(location=loc)["work_arrangement"], "remote")

    def test_hybrid_wins_over_remote_when_both_are_stated(self):
        """"Hybrid or Remote" is a hybrid role that allows remote days; calling it fully
        remote overstates the flexibility the employer offered."""
        for loc in ["Hybrid or Remote", "San Francisco, CA (Hybrid) (Remote)"]:
            with self.subTest(loc=loc):
                self.assertEqual(tag(location=loc)["work_arrangement"], "hybrid")

    def test_silence_stays_unspecified(self):
        """Most postings never say. Guessing on_site is what made this filter useless."""
        self.assertEqual(tag(location="Bangalore, India")["work_arrangement"], "unspecified")


class TestVisaSponsorship(unittest.TestCase):
    SPONSORS = [
        "We offer visa sponsorship for exceptional candidates.",
        "H1B transfers welcome. We will sponsor the right person.",
        "Sponsorship is available for this role.",
        "Tier 2 visa sponsorship offered.",
        "We are able to sponsor a skilled worker visa.",
    ]
    REFUSES = [
        "We are unable to offer visa sponsorship for this position.",
        "Unfortunately we cannot sponsor visas at this time.",
        "Applicants must have the right to work in the UK.",
        "No sponsorship available.",
        "US citizens only.",
        "Please note that visa sponsorship is not available for this role.",
        "Applicants must be legally authorized to work in the United States "
        "for any employer without requiring current or future sponsorship.",
    ]
    SILENT = [
        "Great team, competitive salary, hybrid working.",
        "You will own the roadmap and work with design and engineering.",
    ]

    def test_sponsors(self):
        for d in self.SPONSORS:
            with self.subTest(d=d[:40]):
                self.assertIs(tag(desc=d)["visa_supported"], True)

    def test_refuses(self):
        for d in self.REFUSES:
            with self.subTest(d=d[:40]):
                self.assertIs(tag(desc=d)["visa_supported"], False)

    def test_silence_is_none_not_false(self):
        """Tri-state matters: reporting "not mentioned" as False tells every international
        seeker that no job sponsors."""
        for d in self.SILENT:
            with self.subTest(d=d[:40]):
                self.assertIsNone(tag(desc=d)["visa_supported"])

    def test_a_split_refusal_is_not_read_as_an_offer(self):
        """Live false positive: "Designer (AutoCAD) (No OPT or Sponsorship Available)"
        matched the positive "sponsorship available" and was published as sponsoring — the
        "no" and the "sponsorship" sit three words apart."""
        for d in ["Designer (AutoCAD) (No OPT or Sponsorship Available)",
                  "No visa or sponsorship provided",
                  "No H1B or sponsorship offered"]:
            with self.subTest(d=d[:40]):
                self.assertIs(tag(title=d)["visa_supported"], False)

    def test_a_refusal_containing_the_positive_phrase_reads_as_refusal(self):
        """"unable to offer visa sponsorship" contains "visa sponsorship" — the negative
        list has to be checked first or every refusal reads as an offer."""
        self.assertIs(
            tag(desc="We are unable to offer visa sponsorship.")["visa_supported"], False)


class TestDescriptionTailIsScanned(unittest.TestCase):
    """Sponsorship is closing boilerplate. A head-only cap cut off exactly the signal the
    visa filter needs — which is why 186,236 rows had no value at all."""

    def test_sponsorship_at_the_end_of_a_long_description_is_found(self):
        import scraper as S
        filler = "We are building great products. " * 900        # ~28k chars
        desc = filler + " We are unable to offer visa sponsorship for this role."
        p = S.JobPosting(target_id="t", company="C", title="Software Engineer",
                         url="https://boards.greenhouse.io/c/jobs/1",
                         location="London", description=desc)
        self.assertIs(p.visa_supported, False)

    def test_front_loaded_signal_still_works(self):
        import scraper as S
        desc = "We offer visa sponsorship. " + ("Details follow. " * 900)
        p = S.JobPosting(target_id="t", company="C", title="Software Engineer",
                         url="https://boards.greenhouse.io/c/jobs/2",
                         location="London", description=desc)
        self.assertIs(p.visa_supported, True)


def _sql_only(block: str) -> str:
    """Drop `#` comment lines. These assertions are about the SQL a clause emits, and the
    comment above it necessarily names the very thing the clause must not contain."""
    return "\n".join(ln for ln in block.splitlines() if not ln.lstrip().startswith("#"))


class TestRemoteInclusiveOrDoesNotReadmitRestrictedRemote(unittest.TestCase):
    """The onboarding-city pushdown ORs remote roles back in so a location-constrained
    user still sees jobs they can take. It must key on location_scope, not
    work_arrangement: a region-restricted remote role keeps work_arrangement='remote'
    while scoping to its region, so ORing on the arrangement let exactly the roles that
    restriction identifies straight back in — 17 EMEA-only rows reached an SF profile."""

    def test_pushdown_keys_on_location_scope_only(self):
        import inspect
        import dashboard
        src = inspect.getsource(dashboard.build_scored_jobs)
        # Anchored on the onboarding-city pushdown itself (`pref_pats`), not on the first
        # `" OR LOWER(COALESCE(` in the function — the work-authorisation filter is
        # another remote-inclusive OR and now appears earlier, which silently moved this
        # assertion onto the wrong clause.
        i = src.find("pref_pats = city_like_patterns")
        self.assertGreater(i, -1, "onboarding-city pushdown not found")
        clause = _sql_only(src[i:i + 900])
        self.assertIn("location_scope, '')) = 'remote'", clause)
        self.assertNotIn("work_arrangement", clause)

    def test_the_work_auth_filter_does_not_readmit_region_restricted_remote_either(self):
        """Same trap, new filter. "Where I can work" ORs remote roles in — it must do so
        on location_scope, because a "Remote - EMEA" posting keeps
        work_arrangement='remote' while scoping to 'multiple'."""
        import inspect
        import dashboard
        src = inspect.getsource(dashboard.build_scored_jobs)
        i = src.find('auth_mode == "national"')
        self.assertGreater(i, -1)
        clause = _sql_only(src[i:i + 500])
        self.assertIn("location_scope", clause)
        self.assertNotIn("work_arrangement", clause)


if __name__ == "__main__":
    unittest.main(verbosity=2)
