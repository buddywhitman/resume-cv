"""Remote arrangement and visa sponsorship tagging.

Both were effectively unusable as filters before this:

* `work_arrangement` was 90.4% "unspecified" - the pattern didn't know "home based",
  "home office" or "telecommute", which is how 796 live rows state remote working.
* `location_scope` flattened region-restricted remote: "Remote - EMEA" and "USA (home
  based)" both returned "remote", so a role nobody outside EMEA (or outside the US) can
  take was published as location-independent. 429 live rows state a region.
* `visa_supported` was NULL on 186,236 of 186,250 rows. Sponsorship is stated in the
  description, and the tagger only saw `description[:8000]` - while "we are unable to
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
        matched the positive "sponsorship available" and was published as sponsoring - the
        "no" and the "sponsorship" sit three words apart."""
        for d in ["Designer (AutoCAD) (No OPT or Sponsorship Available)",
                  "No visa or sponsorship provided",
                  "No H1B or sponsorship offered"]:
            with self.subTest(d=d[:40]):
                self.assertIs(tag(title=d)["visa_supported"], False)

    def test_a_refusal_containing_the_positive_phrase_reads_as_refusal(self):
        """"unable to offer visa sponsorship" contains "visa sponsorship" - the negative
        list has to be checked first or every refusal reads as an offer."""
        self.assertIs(
            tag(desc="We are unable to offer visa sponsorship.")["visa_supported"], False)


class TestDescriptionTailIsScanned(unittest.TestCase):
    """Sponsorship is closing boilerplate. A head-only cap cut off exactly the signal the
    visa filter needs - which is why 186,236 rows had no value at all."""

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


class _RouteSQL(unittest.TestCase):
    """Base: these assert on the SQL `eligibility_route_sql` actually emits, not on the
    source text around it.

    The predecessors of these tests searched dashboard.py for `auth_mode == "national"`
    and sliced a fixed number of characters after it. That broke twice on comment growth
    alone, and broke again the moment the clause moved into its own function - failing on
    the shape of the code while the behaviour they exist to protect was intact. Reading
    the emitted string tests the thing that actually reaches Postgres.
    """

    IN = ["india"]

    def sql(self, *routes, cities=None):
        import dashboard as D
        out, _params = D.eligibility_route_sql(list(routes), self.IN, cities)
        return out or ""


class TestRemoteInclusiveOrDoesNotReadmitRestrictedRemote(_RouteSQL):
    """Every remote-inclusive OR in the feed must key on `location_scope`, never on
    `work_arrangement`. A region-restricted posting ("Remote - EMEA") keeps
    work_arrangement='remote' while scoping to 'multiple', so ORing on the arrangement
    lets exactly the roles that restriction identifies straight back in - measured, 17
    EMEA-only rows reached a San Francisco profile."""

    def test_no_route_keys_on_work_arrangement(self):
        for r in ("authorized", "sponsored", "borderless"):
            with self.subTest(route=r):
                self.assertNotIn("work_arrangement", self.sql(r))

    def test_the_city_pushdown_widens_on_location_scope(self):
        clause = self.sql("authorized", cities=["%bangalore%"])
        self.assertIn("location_scope,'')) = 'remote'", clause)
        self.assertNotIn("work_arrangement", clause)


class TestRemoteDoesNotBypassWorkAuthorisation(_RouteSQL):
    """Reported: "chose remote, but on clicking apply a lot of the requirements were
    needs to be us citizen/resident and they weren't".

    The gate included every remote/unspecified row unconditionally, reasoning that "a
    remote role is one this person can take from home". But "Remote" overwhelmingly means
    *remote within this country* - measured, 4,434 remote/unspecified rows carry an
    EXPLICIT sponsorship refusal, reading exactly like Webflow's "U.S. Remote" and "CA
    Remote (BC & ON only)".

    The fix keys on `visa_supported IS FALSE` - a stated refusal - and never on absence.
    That distinction is the whole safety property: visa_supported is unknown on 409,298
    of 449,734 active rows, so excluding on silence would delete most of the index for
    exactly the people this gate protects."""

    def test_the_remote_widening_excludes_a_stated_refusal(self):
        self.assertIn("visa_supported IS NOT FALSE", self.sql("authorized"))

    def test_it_does_not_exclude_on_absence(self):
        for r in ("authorized", "sponsored", "borderless"):
            with self.subTest(route=r):
                self.assertNotIn("visa_supported IS NULL", self.sql(r))

    def test_remote_is_still_included_when_sponsorship_is_merely_unstated(self):
        self.assertIn("'remote','unspecified'",
                      self.sql("authorized").replace(", ", ","))


class TestTheThreeRoutesAreOredNotAnded(_RouteSQL):
    """No single row is simultaneously in my country and abroad, so ANDing the routes
    would return nothing. This is the one place in the feed where OR is correct."""

    def test_multiple_routes_are_ored(self):
        self.assertIn(" OR ", self.sql("authorized", "sponsored"))

    def test_selecting_all_three_is_not_a_short_circuit(self):
        """"No eligibility restriction" is not the same as "no filter": a role abroad
        that states it will not sponsor is reachable by none of the three routes, and
        must stay excluded even with everything ticked."""
        clause = self.sql("authorized", "sponsored", "borderless")
        self.assertIn("visa_supported IS NOT FALSE", clause)

    def test_no_stated_authorisation_means_no_restriction(self):
        """Nothing to compare against. Guessing a nationality would hide roles rather
        than protect anyone - the same rule authorised_scopes already follows."""
        import dashboard as D
        self.assertEqual(D.eligibility_route_sql(["authorized"], [], None), (None, []))


class TestBorderlessIsNarrowOnPurpose(_RouteSQL):
    """The route that lets a role be taken from another country with NO permission at
    all. A false positive here tells someone they can take a job they legally cannot, so
    it admits only two things: the employer scoped the role to the whole world, or the
    posting states it hires internationally (`hires_globally`)."""

    def test_it_requires_a_stated_basis(self):
        clause = self.sql("borderless")
        self.assertIn("hires_globally IS TRUE", clause)
        self.assertIn("location_scope,'')) = 'remote'", clause)

    def test_employment_type_is_not_a_basis(self):
        """"remote + contract" is NOT sufficient and must never be added: a W2 staffing
        contract in Ohio is a remote contract role that still requires US work
        authorisation, and there are 49,773 contract rows to get wrong."""
        self.assertNotIn("employment_type", self.sql("borderless"))

    def test_a_stated_refusal_still_wins(self):
        self.assertIn("visa_supported IS NOT FALSE", self.sql("borderless"))


class TestHiresGloballyIsStatedNeverInferred(unittest.TestCase):
    def test_a_global_statement_is_read(self):
        from hierarchical_tagger import detect_hires_globally as d
        for text in ("We hire from anywhere in the world.",
                     "We employ through Deel.",
                     "Employer of record for international staff."):
            with self.subTest(t=text):
                self.assertIs(d(text), True)

    def test_a_country_scoped_anywhere_is_not_global(self):
        """"work from anywhere in the US" contains "work from anywhere". Reading that as
        borderless is precisely the error that shows someone a role they cannot take."""
        from hierarchical_tagger import detect_hires_globally as d
        for text in ("Remote - work from anywhere in the US.",
                     "Work from anywhere within Canada.",
                     "Anywhere in EMEA."):
            with self.subTest(t=text):
                self.assertIsNone(d(text))

    def test_silence_is_none_never_false(self):
        """Same tri-state discipline as visa_supported: a posting that does not say it
        hires globally has not said that it does not."""
        from hierarchical_tagger import detect_hires_globally as d
        # A team spread over offices is not an offer to hire anywhere: on real postings "globally distributed" was wrong every time.
        for text in ("", "Globally distributed team.", "Fully remote contract position.", "Onsite in Bengaluru."):
            with self.subTest(t=text):
                self.assertIsNone(d(text))

    def test_it_reaches_the_tagger_output(self):
        self.assertIs(tag(desc="We are globally distributed and hire anywhere.")
                      ["hires_globally"], True)


class TestAbroadIsNotNarrowedByHomeCities(_RouteSQL):
    """Reported: "on choosing the abroad · sponsors a visa filter I get 0 jobs - are you
    telling me there are 0 jobs sponsoring visas abroad in tech".

    No: 8,462 active rows STATE sponsorship and 95,119 clear the likelihood threshold,
    across ca (13,974), de (11,106), uk (9,591), us (8,803), sg (8,236). The filter was
    contradicting itself - the account's saved cities (Bangalore, Hyderabad) were ANDed
    with "NOT in India, and sponsors", and a role in Zurich is not in Bangalore.

    Fixed structurally rather than by special-casing one mode: the city preference lives
    INSIDE the authorized arm, so it constrains only the roles it can meaningfully
    describe. "Cities I want to live in" says nothing about a role I would relocate for
    or invoice from home."""

    PATS = ["%bangalore%", "%hyderabad%"]

    def test_the_sponsored_route_is_not_narrowed_by_home_cities(self):
        self.assertNotIn("COALESCE(location, '')) LIKE", self.sql("sponsored", cities=self.PATS))

    def test_the_borderless_route_is_not_either(self):
        self.assertNotIn("COALESCE(location, '')) LIKE", self.sql("borderless", cities=self.PATS))

    def test_it_still_applies_to_roles_you_would_take_locally(self):
        self.assertIn("COALESCE(location, '')) LIKE", self.sql("authorized", cities=self.PATS))

    def test_mixing_routes_narrows_only_the_local_arm(self):
        """The bug in one line: with both selected, the city preference must reduce the
        local roles and leave the sponsored ones alone. ANDing it across the whole query
        is what emptied the feed."""
        clause = self.sql("authorized", "sponsored", cities=self.PATS)
        self.assertEqual(clause.count("COALESCE(location, '')) LIKE"), 1)


class TestMissingWorkAuthIsSurfacedRatherThanGuessed(unittest.TestCase):
    """With no countries recorded, `authorised_scopes()` returns [] and the entire work
    authorisation gate is skipped - the one onboarding answer whose absence disables a
    legal safeguard rather than just weakening ranking. 14 of 42 onboarded accounts are in
    that state, including the account that filed the report above.

    We cannot guess a nationality, and defaulting to one would hide roles from the people
    the filter exists to help. So the feed reports the gap and the UI asks - the same rule
    this codebase already applies to "when it is not known whether someone has onboarded"."""

    def test_authorised_scopes_is_empty_without_work_auth(self):
        import dashboard as D
        self.assertEqual(D.authorised_scopes({}), [])
        self.assertEqual(D.authorised_scopes({"work_auth": {}}), [])

    def test_needing_sponsorship_is_not_authorisation(self):
        import dashboard as D
        self.assertEqual(D.authorised_scopes({"work_auth": {"us": ["need_sponsorship"]}}), [])

    def test_a_real_authorisation_is_picked_up(self):
        import dashboard as D
        self.assertEqual(D.authorised_scopes({"work_auth": {"us": ["citizen"]}}), ["us"])

    def test_the_feed_reports_the_gap(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "dashboard.py"), encoding="utf-8").read()
        self.assertIn('"work_auth_missing"', src)

    def test_malformed_prefs_do_not_break_the_feed(self):
        import dashboard as D
        for bad in ("{oops", "[1,2]", "", None, "null"):
            self.assertEqual(D._safe_prefs(bad), {})


class TestRemoteThatNamesACountryIsNotGlobal(unittest.TestCase):
    """Reported: "I still see remote US roles when mentioning Indian citizen".

    `location_scope='remote'` is treated by the work-authorisation gate as a role anyone
    can take from home. That is only true when "remote" really means remote-from-anywhere.
    Measured on the live index, 2,239 rows said otherwise - they named a country or an
    unambiguous city right next to the word.

    Step 1 missed them because its suffix widening only adds TRAILING words of a segment,
    and this whole family puts the country first."""

    def _s(self, loc):
        from sector_adapters import classify_market_location_scope
        return classify_market_location_scope(loc)

    def test_a_leading_country_beside_remote_wins(self):
        for loc, want in [("US Remote", "us"), ("U.S. Remote", "us"), ("USA Remote", "us"),
                          ("India Remote", "india"), ("GB Remote", "uk"),
                          ("Australia Remote", "au"), ("Brazil Remote", "br")]:
            self.assertEqual(self._s(loc), want, loc)

    def test_a_country_right_after_the_remote_marker_wins(self):
        self.assertEqual(self._s("Remote - US: Select locations"), "us")

    def test_an_unambiguous_city_pins_a_remote_role(self):
        """'San Francisco (Remote)' is a US role you may work remotely from, not one open
        to anyone on earth. 676 rows read exactly that; 153 read 'London (Remote)'."""
        for loc, want in [("San Francisco (Remote)", "us"), ("London (Remote)", "uk"),
                          ("Munich (Remote)", "de"), ("Jaipur (Remote)", "india")]:
            self.assertEqual(self._s(loc), want, loc)

    def test_genuinely_global_remote_is_untouched(self):
        for loc in ("Remote", "Any Location / Remote", "Home based - Worldwide",
                    "Distributed", "Remote Nationwide", "Remote (Any State)"):
            self.assertEqual(self._s(loc), "remote", loc)

    def test_a_region_restriction_still_wins_over_a_city(self):
        self.assertEqual(self._s("Remote - EMEA"), "multiple")

    def test_the_preposition_in_is_not_india(self):
        """The exact regression this introduced and then fixed: 13 'Remote in EMEA' rows
        became India, because `in` is India's country alias and the word-level check lost
        step 1's whole-segment protection."""
        self.assertEqual(self._s("Remote in EMEA"), "multiple")
        self.assertEqual(self._s("Remote in India"), "india")


if __name__ == "__main__":
    unittest.main(verbosity=2)
