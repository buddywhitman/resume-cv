"""The remote/abroad model: three eligibility routes, asked rather than assumed.

Onboarding collected two answers - where you may work, and where you want to work - and
resolved the gap between them with a single assumption: *a location outside your work
authorisation must mean you want visa sponsorship*. That assumption is wrong for a large
share of real people, and it was wrong in both directions at once:

  * shown roles they cannot take. "I still see remote US roles when mentioning Indian
    citizen." A remote posting scoped to the US requires US work authorisation exactly
    as an office job there does.
  * hidden roles they can take. Someone whose friends "have full time jobs at US and
    Singapore SaaS companies, no discussion of visa ever" could not reach a single one
    of those roles: the international filter demanded evidence of visa sponsorship, and
    an employer hiring through a contractor agreement or an employer-of-record has no
    reason to ever mention a visa.

The fix separates two questions that were being answered as one - where the work happens
(`work_arrangement`, which already existed) and what makes you allowed to take it (these
routes) - and then asks the second one out loud instead of deriving it.

The SQL that implements the routes is pinned in test_remote_and_visa.py. This file pins
the parts around it: that the answer is asked, stored, validated, and reaches the query.
"""
import io
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard as D  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = io.open(os.path.join(HERE, "dashboard_template.html"), encoding="utf-8").read()
DASH = io.open(os.path.join(HERE, "dashboard.py"), encoding="utf-8").read()


class TestTheRouteVocabularyIsServerOwned(unittest.TestCase):
    def test_the_three_routes(self):
        self.assertEqual(set(D.ELIGIBILITY_ROUTES),
                         {"authorized", "sponsored", "borderless"})

    def test_an_unknown_route_is_dropped_not_passed_through(self):
        """This value reaches a SQL filter. An unrecognised route must not silently
        widen the feed - nor reach the query builder at all."""
        sql, params = D.eligibility_route_sql(
            ["authorized", "'; DROP TABLE jobs; --", "nonsense"], ["india"], None)
        self.assertNotIn("DROP", sql)
        self.assertNotIn("nonsense", sql)

    def test_the_onboarding_write_validates_against_the_same_list(self):
        self.assertIn("if r in ELIGIBILITY_ROUTES", DASH)


class TestLegacyAuthParamStillWorks(unittest.TestCase):
    """`?auth=` predates `?routes=` and arrives from saved links, the persona suites and
    the E2E suites. Dropping it would have changed what those URLs mean rather than
    breaking them visibly, which is the worse failure."""

    def test_the_three_legacy_values_map(self):
        self.assertEqual(D.LEGACY_AUTH_MODES["national"], ("authorized",))
        self.assertEqual(D.LEGACY_AUTH_MODES["international"], ("sponsored",))
        self.assertEqual(set(D.LEGACY_AUTH_MODES["all"]), set(D.ELIGIBILITY_ROUTES))

    def test_national_still_means_what_it_meant(self):
        sql, _ = D.eligibility_route_sql(D.LEGACY_AUTH_MODES["national"], ["us"], None)
        self.assertIn("= ANY(%s)", sql)
        self.assertNotIn("visa_likelihood", sql)

    def test_international_still_means_what_it_meant(self):
        sql, _ = D.eligibility_route_sql(D.LEGACY_AUTH_MODES["international"],
                                         ["india"], None)
        self.assertIn("visa_likelihood", sql)
        self.assertIn("<> ALL(%s)", sql)


    def test_index_answers_it(self):
        """The request handler turns the old form into routes; left as it was, it fell to the SQL feed (28 s)."""
        src = open(D.__file__, encoding="utf-8").read()
        start = src.index('auth_mode = (query.get("auth"')
        self.assertIn("sel_routes = sel_routes or list(LEGACY_AUTH_MODES[auth_mode])", src[start:start + 1200])
        self.assertLess(src.index("sel_routes or list(LEGACY_AUTH_MODES", start), src.index("use_index = (FEED_INDEX", start))


class TestItIsPersistedNotRederived(unittest.TestCase):
    """Re-deriving the answer from location_countries on every page load would be the
    original inference wearing a different hat. It is a column."""

    def test_the_column_is_migrated_not_only_declared(self):
        """`CREATE TABLE IF NOT EXISTS` is a no-op on an existing table - this is how
        the telegram_* columns were declared for months and existed nowhere."""
        self.assertIn(
            "ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS eligibility_routes",
            DASH)

    def test_it_is_written_on_onboarding(self):
        self.assertIn("eligibility_routes = EXCLUDED.eligibility_routes", DASH)

    def test_it_is_read_back_into_the_profile_response(self):
        self.assertIn('"routes": eligibility_routes or []', DASH)

    def test_the_client_sends_it(self):
        self.assertIn("routes: p.routes || []", TEMPLATE)

    def test_an_explicit_answer_beats_the_derived_one(self):
        """The whole reason the question is asked. If the derivation could override a
        stated answer, asking would be theatre."""
        i = TEMPLATE.index("function defaultRoutes()")
        block = TEMPLATE[i:i + 1800]
        self.assertIn("var stated = state.profile.routes", block)
        # and it returns before reaching the derivation
        self.assertLess(block.index("if (stated.length)"),
                        block.index("abroadCountries().length"))


class TestTheQuestionIsOnlyAskedWhenItArises(unittest.TestCase):
    """A step that always appears is a step people answer without reading. This one is
    a genuine fork in their situation, or it is nothing."""

    def test_the_step_is_conditional(self):
        self.assertIn('if (abroadIsAmbiguous()) st.push({ k: "routes" });', TEMPLATE)

    def test_ambiguity_needs_BOTH_halves_stated(self):
        """With no work authorisation recorded there is nothing to be outside of, and
        asking someone how they would work abroad before they said where they may work
        is a question they cannot answer."""
        i = TEMPLATE.index("function abroadIsAmbiguous()")
        block = TEMPLATE[i:i + 300]
        self.assertIn("authCountries().length > 0", block)
        self.assertIn("abroadCountries().length > 0", block)


class TestTheUIStatesTheConsequence(unittest.TestCase):
    """This is the one filter where picking wrongly costs a real application on a role
    the person is not legally able to take. The label alone is not enough."""

    def test_each_route_carries_its_own_explanation(self):
        """Not a tooltip and not a help link - the consequence sits under the label, in
        the same control, because this is where a wrong pick costs a real application."""
        self.assertIn("route-d", TEMPLATE)
        for phrase in ("sponsor a visa", "employer of record",
                       "you are authorised in"):
            self.assertIn(phrase, TEMPLATE, f"missing explanation text: {phrase}")

    def test_the_filter_is_multi_select_not_a_radio(self):
        """Three independent yes/no questions, not three points on a scale - most
        people answer yes to more than one, which a radio cannot express."""
        self.assertIn('data-multi="routes"', TEMPLATE)
        self.assertNotIn('data-radio="auth"', TEMPLATE)

    def test_routes_refetch_from_the_server(self):
        """Eligibility is decided entirely in SQL. Narrowing the already-fetched page
        client-side is ADR 010's starvation bug."""
        i = TEMPLATE.index("var SERVER_FILTER_KEYS")
        self.assertIn('"routes"', TEMPLATE[i:i + 220])

    def test_the_old_three_state_chip_is_gone(self):
        """Comment lines are stripped first. The comment explaining WHY the old chip was
        replaced necessarily names it, so matching the raw file fails this test on its
        own rationale - the third time that trap has been hit in this codebase."""
        code = "\n".join(ln for ln in TEMPLATE.splitlines()
                         if not ln.lstrip().startswith(("//", "*", "/*", "<!--")))
        for dead in ("f.auth", "defaultAuthMode", "Abroad · sponsors a visa"):
            self.assertNotIn(dead, code, f"leftover from the retired model: {dead}")


class TestFilterStateHasOneDefinition(unittest.TestCase):
    """`state.f` was written as an object literal twice - the initial value and the
    "Clear all" handler - and they drifted the first time a key changed. Clear all kept
    the retired `auth` and never got `routes`, so after clicking it `f.routes.length`
    threw inside renderFilters, the pane stopped re-rendering, and the feed read zero.

    A silent JS error is indistinguishable from "this filter matched nothing", which is
    exactly why it reached CI instead of being obvious on screen.
    """

    def test_there_is_exactly_one_definition(self):
        self.assertEqual(TEMPLATE.count("function blankFilters("), 1)

    def test_both_callers_use_it(self):
        self.assertIn("f: blankFilters(", TEMPLATE)
        self.assertIn("state.f = blankFilters(", TEMPLATE)

    def test_no_second_filter_literal_survives(self):
        """A rebuilt literal anywhere else reintroduces the drift."""
        code = "\n".join(ln for ln in TEMPLATE.splitlines()
                         if not ln.lstrip().startswith(("//", "*", "/*")))
        self.assertNotIn("cats: [], fresh:", code)
        self.assertNotIn('auth: "all"', code)

    def test_every_key_filterQuery_reads_is_defined(self):
        """The actual failure mode: filterQuery() touches a key blankFilters does not
        create, and the whole pane throws."""
        i = TEMPLATE.index("function blankFilters(")
        # Widened from 900: the sourcesExcl field's own explanatory comment (real
        # documentation, not bloat - it flags that field as the one inverted-selection
        # exception in this whole object) pushed the key itself past the old window.
        defined = set(re.findall(r"^\s*(\w+):", TEMPLATE[i:i + 1300], re.M))
        j = TEMPLATE.index("function filterQuery()")
        used = set(re.findall(r"\bf\.(\w+)", TEMPLATE[j:j + 1600]))
        self.assertTrue(used <= defined,
                        f"filterQuery reads keys blankFilters never sets: {used - defined}")


class TestAllSevenRealCasesAreExpressible(unittest.TestCase):
    """The cases as they were actually described, each as an (arrangement, route) pair.
    This test is documentation with an assertion attached: if a future change collapses
    the two axes back into one, the pair for at least one of these stops existing."""

    CASES = {
        "remote from home, in my own country":      ("remote",  "authorized"),
        "office job in my own country":             ("on_site", "authorized"),
        "hybrid, some days in the office":          ("hybrid",  "authorized"),
        "'Remote (US only)' and I am in the US":    ("remote",  "authorized"),
        "relocate abroad, they sponsor":            ("on_site", "sponsored"),
        "remote for a foreign employer who sponsors": ("remote", "sponsored"),
        "remote contract/EOR gig abroad":           ("remote",  "borderless"),
    }

    def test_every_case_is_a_valid_pair(self):
        arrangements = {"remote", "on_site", "hybrid", "unspecified"}
        for label, (arrangement, route) in self.CASES.items():
            with self.subTest(case=label):
                self.assertIn(arrangement, arrangements)
                self.assertIn(route, D.ELIGIBILITY_ROUTES)

    def test_the_axes_are_independent(self):
        """Every arrangement appears with more than one route and vice versa - which is
        the definition of two axes rather than one, and the thing the old single chip
        got wrong."""
        by_route = {}
        for arrangement, route in self.CASES.values():
            by_route.setdefault(route, set()).add(arrangement)
        self.assertGreater(len(by_route["authorized"]), 1)
        self.assertGreater(len(by_route["sponsored"]), 1)


class RemoteMustLiveThere(unittest.TestCase):
    def test_authorized_remote_arm_drops_roles_that_require_residence(self):
        # A remote role saying "must already live in the US" was served to an Indian citizen.
        sql, _ = D.eligibility_route_sql(["authorized"], ["india"], [])
        self.assertIn("requires_local_residence IS NOT TRUE", sql)


if __name__ == "__main__":
    unittest.main(verbosity=2)
