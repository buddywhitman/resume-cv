"""The probabilistic layer, and the rule that keeps it honest.

`inference.py` exists because the explicit extractors answer "what does this posting say",
and for sponsorship the answer is almost always "nothing" - measured, `visa_supported` was
non-null on 88 of 333,362 live rows. That is not an extraction bug; it is how postings are
written. A feed gated on the literal statement showed a candidate three roles.

Every test here is about one of two things: that the inference reflects how a labour
market actually works, and that an inferred value can never be mistaken for a stated one.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import inference
from suitability_scorer import score_job_match


class TestSponsorshipReflectsRealMarkets(unittest.TestCase):
    def p(self, scope, text="", **kw):
        return inference.sponsorship_likelihood(None, scope, text, **kw)[0]

    def test_a_stated_answer_is_never_overridden(self):
        self.assertEqual(inference.sponsorship_likelihood(True, "india"),
                         (1.0, "explicit_yes"))
        self.assertEqual(inference.sponsorship_likelihood(False, "sg"),
                         (0.0, "explicit_no"))

    def test_hubs_rank_above_eu_ranks_above_the_us(self):
        """Singapore and Hong Kong run whole regions from one city and hire across them;
        the EU has named skilled-migration routes; the US has a lottery that makes
        sponsorship a real cost decision, so silence there leans negative."""
        self.assertGreater(self.p("sg"), self.p("de"))
        self.assertGreater(self.p("hk"), self.p("de"))
        self.assertGreater(self.p("de"), self.p("us"))
        self.assertGreater(self.p("uk"), self.p("us"))

    def test_a_large_domestic_market_has_the_lowest_prior(self):
        """An Indian role advertised to Indian candidates has no reason to sponsor anyone
        - the talent pool is local and deep. The question is usually moot."""
        self.assertLess(self.p("india"), self.p("us"))
        self.assertLess(self.p("india"), 0.2)

    def test_relocation_language_is_almost_as_good_as_saying_yes(self):
        """An employer does not offer to move someone it cannot hire."""
        odds, basis = inference.sponsorship_likelihood(
            None, "us", "Relocation assistance provided.")
        self.assertGreaterEqual(odds, 0.8)
        self.assertEqual(basis, "relocation")

    def test_a_scarce_specialism_lifts_a_low_prior(self):
        """Quant and silicon roles get sponsored where an ordinary one would not."""
        self.assertGreater(
            self.p("us", "Quantitative Researcher, low-latency trading."),
            self.p("us", "Software Engineer building internal web tools."))

    def test_clearance_and_right_to_work_close_the_door_entirely(self):
        """These are not low probabilities. They are impossibilities, and they must
        override even the highest country prior."""
        self.assertEqual(self.p("sg", "Requires an active TS/SCI security clearance."), 0.0)
        self.assertEqual(self.p("us", "Must be a US citizen."), 0.0)
        self.assertLessEqual(
            self.p("de", "You must already have the right to work in Germany."), 0.05)
        self.assertLessEqual(
            self.p("nl", "We are unable to sponsor visas for this position."), 0.05)

    def test_interns_are_sponsored_less_often_than_seniors(self):
        """Same cost, shorter commitment."""
        self.assertLess(self.p("de", role_type="internship"),
                        self.p("de", role_type="senior"))

    def test_an_unknown_country_gets_a_middling_prior_not_a_zero(self):
        """A country we have no prior for is unknown, not hostile - returning 0 would
        silently delete a whole market from every international feed."""
        odds = self.p("zz")
        self.assertGreater(odds, 0.1)
        self.assertLess(odds, 0.5)

    def test_every_probability_is_a_probability(self):
        for scope in list(inference.COUNTRY_SPONSOR_PRIOR) + ["zz", "", None]:
            for rt in ("internship", "senior", ""):
                for org in ("startup", "mnc", ""):
                    odds, basis = inference.sponsorship_likelihood(
                        None, scope, "", role_type=rt, org_type=org)
                    self.assertGreaterEqual(odds, 0.0)
                    self.assertLessEqual(odds, 1.0)
                    self.assertIn(basis, inference.BASIS_LABELS)


class TestEducationInference(unittest.TestCase):
    def test_a_stated_requirement_always_wins(self):
        self.assertEqual(
            inference.education_likelihood("masters", "trades/electrical_trade")[:2],
            ("masters", 1.0))

    def test_a_field_that_never_asks_is_left_open(self):
        """"No degree required" roles are exactly who an education filter is for -
        inventing a requirement would hide them from the people who need them."""
        for cat in ("trades/cleaning", "hospitality/fnb",
                    "operations/supply_chain/warehouse"):
            self.assertEqual(inference.education_likelihood("unspecified", cat)[0],
                             "unspecified", cat)

    def test_trades_rank_on_a_vocational_floor_but_never_exclude(self):
        """A skilled trade wants ITI / trade school / Cert III; inferred to rank on, but
        not the field gate - apprentices and helpers get in without it."""
        lvl, _c, basis = inference.education_likelihood("unspecified", "trades/electrical_trade",
                                                        "Electrician")
        self.assertEqual((lvl, basis), ("diploma", "field_usually_requires_one"))
        self.assertEqual(inference.education_likelihood(
            "unspecified", "trades/electrical_trade", "Electrical Apprentice")[0], "unspecified")

    def test_engineering_is_a_field_gate(self):
        """Engineering roles need a degree even when silent: the one inference allowed to
        exclude, so a school leaver looking for sales roles is not shown them."""
        for cat, title in (("engineering/core_eng/civil", "Site Engineer"),
                           ("engineering/software/backend", "Backend Engineer"),
                           ("data_ai/ai_ml", "ML Engineer")):
            lvl, _c, basis = inference.education_likelihood("unspecified", cat, title)
            self.assertEqual((lvl, basis), ("bachelors", inference.FIELD_GATE_BASIS), cat)

    def test_explicitly_open_beats_the_field_prior(self):
        level, conf, _ = inference.education_likelihood(
            "unspecified", "healthcare/physician", "or equivalent practical experience")
        self.assertEqual(level, "unspecified")

    def test_a_field_that_always_asks_gets_a_degree(self):
        for cat in ("healthcare/physician/cardio", "legal/counsel/ip", "finance/ib"):
            level, conf, _ = inference.education_likelihood("unspecified", cat)
            self.assertEqual(level, "bachelors", cat)
            self.assertLess(conf, 1.0, "an inferred requirement must not claim certainty")


class TestStatedFactsOutrankDeductions(unittest.TestCase):
    """The rule that makes the whole probabilistic layer safe to ship: the rows appear,
    they just sort underneath the certain ones."""

    def score(self, **meta):
        m = {"title": "Engineer"}
        m.update(meta)
        return score_job_match("", "Engineer", "", [], m, {"needs_sponsorship": True})

    def test_ranking_is_strictly_by_certainty_then_odds(self):
        ordered = [
            self.score(visa_supported=True, visa_likelihood=1.0, inferred_signals=[]),
            self.score(visa_supported=None, visa_likelihood=0.85, inferred_signals=["visa"]),
            self.score(visa_supported=None, visa_likelihood=0.65, inferred_signals=["visa"]),
            self.score(visa_supported=None, visa_likelihood=0.20, inferred_signals=["visa"]),
            self.score(visa_supported=False, visa_likelihood=0.0, inferred_signals=[]),
        ]
        self.assertEqual(ordered, sorted(ordered, reverse=True),
                         f"sponsorship ranking is not strictly descending: {ordered}")

    def test_a_stated_refusal_is_a_closed_door_not_a_long_shot(self):
        refused = self.score(visa_supported=False, visa_likelihood=0.0, inferred_signals=[])
        longshot = self.score(visa_supported=None, visa_likelihood=0.1, inferred_signals=["visa"])
        self.assertLess(refused, longshot - 10,
                        "a refusal must be far below the weakest genuine possibility")

    def test_inference_is_ignored_when_the_user_is_not_looking_abroad(self):
        """Someone searching at home should not have their ranking moved by a visa
        estimate that is irrelevant to them."""
        a = score_job_match("", "Engineer", "", [],
                            {"visa_supported": None, "visa_likelihood": 0.9}, {})
        b = score_job_match("", "Engineer", "", [],
                            {"visa_supported": None, "visa_likelihood": 0.1}, {})
        self.assertEqual(a, b)


class TestFeedThreshold(unittest.TestCase):
    def test_the_threshold_admits_hubs_and_the_eu_but_not_a_silent_us_role(self):
        """Where a candidate's time is better spent applying than not."""
        t = inference.SPONSOR_FEED_THRESHOLD
        for scope in ("sg", "hk", "ae", "nl", "de", "ie", "uk", "ca"):
            self.assertGreaterEqual(
                inference.sponsorship_likelihood(None, scope)[0], t,
                f"{scope} should clear the sponsorship feed threshold")
        for scope in ("us", "india", "br", "pk"):
            self.assertLess(
                inference.sponsorship_likelihood(None, scope)[0], t,
                f"{scope} should not clear it on the country prior alone")

    def test_a_us_role_can_still_clear_it_on_its_own_merits(self):
        """The prior is a starting point, not a verdict - a quant role or one offering
        relocation gets in regardless of country."""
        self.assertGreaterEqual(
            inference.sponsorship_likelihood(
                None, "us", "Relocation assistance provided.")[0],
            inference.SPONSOR_FEED_THRESHOLD)


class OfficialShortageLists(unittest.TestCase):
    def odds(self, scope, category, **kw):
        return inference.sponsorship_likelihood(None, scope, "", category_path=category, **kw)

    def test_every_field_named_exists(self):
        import taxonomy
        for scope, lists in inference.SHORTAGE_OCCUPATIONS.items():
            self.assertIn(scope, taxonomy.SCOPE_TO_COUNTRY)
            for path in lists[0] + lists[1]:
                self.assertIn(path, taxonomy.CATEGORY_INDEX, scope)

    def test_listed_jobs_say_why(self):
        for scope, category in (("de", "healthcare/nursing/icu"), ("de", "engineering/software/backend"), ("ie", "engineering/infra/cloud"),
                                ("au", "trades/electrical_trade/electricians"), ("ca", "healthcare/nursing/care_assistant"),
                                ("ca", "engineering/core_eng/civil")):
            odds, basis = self.odds(scope, category)
            self.assertEqual(basis, "shortage_occupation", (scope, category))
            self.assertGreaterEqual(odds, 0.75)

    def test_jobs_not_on_the_list_keep_the_countrys_estimate(self):
        for scope, category in (("ca", "engineering/software/backend"), ("ie", "healthcare/physician/dental"), ("de", "business/sales/ae"),
                                ("de", "healthcare/nursing/care_assistant"), ("nl", "healthcare/nursing/icu"), ("de", "")):
            self.assertEqual(self.odds(scope, category), inference.sponsorship_likelihood(None, scope), (scope, category))

    def test_a_guess_is_never_certain(self):
        for scope in inference.COUNTRY_SPONSOR_PRIOR:
            odds, _ = inference.sponsorship_likelihood(None, scope, "Principal Security Engineer, relocation assistance",
                                                       org_type="startup", category_path="engineering/security")
            self.assertLessEqual(odds, 0.95, scope)
        self.assertEqual(inference.sponsorship_likelihood(True, "de")[0], 1.0)

    def test_what_still_outranks_it(self):
        nurse = "healthcare/nursing/icu"
        self.assertEqual(inference.sponsorship_likelihood(False, "de", "", category_path=nurse), (0.0, "explicit_no"))
        self.assertEqual(self.odds("de", nurse, citizenship_req="citizen"), (0.0, "blocked"))
        # The shortage list must not lift a multinational that hires at home into the sponsored feed.
        odds, basis = self.odds("de", "engineering/software/backend", company="Accenture")
        self.assertEqual(basis, "mnc_local_hiring")
        self.assertLess(odds, inference.SPONSOR_FEED_THRESHOLD)
        junior = self.odds("de", nurse, role_type="junior")[0]
        self.assertTrue(inference.SPONSOR_FEED_THRESHOLD < junior < 0.75, junior)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestAnInferenceNeverExcludes(unittest.TestCase):
    """The direction that matters. Filling silence with a guess makes a filter usable;
    letting that guess *hide* a job makes the product lie.

    Measured after the inference layer landed: 31,218 rows carry an inferred education
    requirement against roughly 2,700 that state one. If the deduced ones excluded, a
    candidate without a degree would lose ten times more roles to our guess than to any
    employer's actual requirement.
    """

    def test_education_pushdown_admits_inferred_rows(self):
        import inspect
        import dashboard
        src = inspect.getsource(dashboard.build_scored_jobs)
        i = src.find("allowed_edu = education_reqs_allowed")
        self.assertGreater(i, -1)
        clause = src[i:i + 1200]
        self.assertIn("'education' = ANY(COALESCE(inferred_signals", clause,
                      "an inferred education requirement must not exclude a row")

    def test_a_stated_requirement_outranks_an_inferred_one(self):
        prefs = {"education": "bachelors"}
        stated = score_job_match("", "Engineer", "", [],
                                 {"education_req": "bachelors", "inferred_signals": []},
                                 prefs)
        guessed = score_job_match("", "Engineer", "", [],
                                  {"education_req": "bachelors",
                                   "inferred_signals": ["education"]}, prefs)
        self.assertGreater(stated, guessed)

    def test_sponsorship_pushdown_admits_likely_rows(self):
        """Reads the SQL the sponsored route actually emits, rather than slicing 900
        characters after an `auth_mode == "international"` anchor. The anchor moved when
        the three-state chip became three eligibility routes, and the slice then landed
        on the scorer's sponsorship hint instead of on the query."""
        import dashboard
        clause, _params = dashboard.eligibility_route_sql(["sponsored"], ["india"], None)
        self.assertIn("visa_likelihood", clause,
                      "the sponsored feed must rank on likelihood, not just the "
                      "stated value - that is set on under 2% of the index")
        self.assertIn("visa_supported IS NOT FALSE", clause,
                      "a stated refusal must still be excluded")

    def test_the_scorer_is_told_sponsorship_is_wanted(self):
        """The SQL admits rows by likelihood; this hint is what then ranks the stated
        ones above them. It was keyed on the retired `auth_mode`, where it would have
        silently stopped firing for every user of the new chip - the sponsored feed
        would have come back in arbitrary order with nothing to show it had broken."""
        import inspect
        import dashboard
        # The card builder is shared by the SQL feed and the in-memory index (_card).
        src = inspect.getsource(dashboard._card)
        i = src.index("needs_sponsorship=True")
        self.assertIn('"sponsored" in routes', src[max(0, i - 900):i])
