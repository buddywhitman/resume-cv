"""Profile-driven eligibility, the free-tier gate, and the pricing band.

Everything here is a rule that decides what a user is *allowed to see* or *charged*, so
each one is a place where a quiet regression costs either coverage or money.
"""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("ENABLE_DEV_BYPASS", "false")

import dashboard as D
import dodo_payments
import taxonomy
from suitability_scorer import score_job_match


class TestGraduationHorizon(unittest.TestCase):
    """New-grad roles are hidden from students too far out to take one - and only them."""

    def test_a_student_graduating_soon_still_sees_new_grad_roles(self):
        soon = datetime.date.today() + datetime.timedelta(days=200)
        self.assertTrue(D.new_grad_is_plausible(
            {"grad_year": soon.year, "grad_month": soon.month}))

    def test_a_first_year_does_not(self):
        far = datetime.date.today() + datetime.timedelta(days=365 * 3)
        self.assertFalse(D.new_grad_is_plausible(
            {"grad_year": far.year, "grad_month": far.month}))

    def test_an_unknown_graduation_date_widens_rather_than_narrows(self):
        """The governing rule everywhere in this file: absent must never exclude."""
        self.assertTrue(D.new_grad_is_plausible({}))
        self.assertTrue(D.new_grad_is_plausible({"grad_year": None}))
        self.assertTrue(D.new_grad_is_plausible({"grad_year": "not a year"}))

    def test_months_until_handles_a_missing_month(self):
        y = datetime.date.today().year + 1
        self.assertIsNotNone(D.months_until(y, None))
        self.assertIsNone(D.months_until(None, 6))
        self.assertIsNone(D.months_until(1990, 6))


class TestWorkAuthorisation(unittest.TestCase):
    def test_authorised_scopes_use_the_value_the_index_stores(self):
        """location_scope spells India "india" and everything else as its ISO code. A
        country card that pushes down "in" matches zero rows."""
        scopes = D.authorised_scopes({"work_auth": {"in": ["citizen"], "us": ["h1b"]}})
        self.assertEqual(scopes, ["india", "us"])

    def test_needing_sponsorship_is_not_authorisation(self):
        """"I would need sponsorship" is the user telling us this country is their
        international case, not that they can already work there."""
        self.assertEqual(
            D.authorised_scopes({"work_auth": {"us": ["need_sponsorship"]}}), [])
        self.assertEqual(
            D.authorised_scopes({"work_auth": {"us": ["need_sponsorship", "f1_opt"]}}),
            ["us"])

    def test_junk_is_ignored_not_trusted(self):
        self.assertEqual(D.authorised_scopes({"work_auth": "not a dict"}), [])
        self.assertEqual(D.authorised_scopes({"work_auth": {"zz": ["citizen"]}}), [])
        self.assertEqual(D.authorised_scopes({}), [])


class TestCategoryPushdown(unittest.TestCase):
    def test_a_parent_selection_becomes_a_prefix_match(self):
        sql, params = D.category_prefix_conditions(["engineering"])
        self.assertIn("LIKE ANY", sql)
        self.assertEqual(params[0], ["engineering"])
        self.assertEqual(params[1], ["engineering/%"])

    def test_unknown_paths_are_dropped_before_reaching_sql(self):
        """These become a LIKE pattern. An unvalidated value is a wildcard injection."""
        sql, _ = D.category_prefix_conditions(["%", "'; DROP TABLE jobs; --", "nope/nope"])
        self.assertEqual(sql, "")

    def test_no_selection_produces_no_condition(self):
        self.assertEqual(D.category_prefix_conditions([]), ("", []))
        self.assertEqual(D.category_prefix_conditions(None), ("", []))


class TestTierGates(unittest.TestCase):
    def test_free_tier_row_cap_is_a_real_number(self):
        self.assertGreater(D.FREE_TIER_ROWS, 0)
        self.assertLessEqual(D.FREE_TIER_ROWS, 50)

    def test_feature_gates(self):
        self.assertFalse(D.tier_allows("free", "unlimited_feed"))
        self.assertTrue(D.tier_allows("pro", "unlimited_feed"))
        self.assertTrue(D.tier_allows("ultimate", "unlimited_feed"))
        # Referral contacts are the Ultimate benefit; Pro does not include them.
        self.assertFalse(D.tier_allows("free", "referrals"))
        self.assertFalse(D.tier_allows("pro", "referrals"))
        self.assertTrue(D.tier_allows("ultimate", "referrals"))

    def test_unknown_tier_grants_nothing(self):
        for tier in ("", None, "enterprise", "PRO_PLUS"):
            self.assertFalse(D.tier_allows(tier, "unlimited_feed"), repr(tier))

    def test_the_paywall_is_enforced_by_not_sending_rows(self):
        """Pinned on the source. The feed used to ship every row and hide the tail with
        `list.slice(0, 8)` in the browser, so the paid product was one devtools Network
        tab away. If this assertion ever needs relaxing, check why."""
        import inspect
        src = inspect.getsource(D.DashboardHandler._do_GET)  # _do_GET is the real
        # handler; do_GET is the thin wrapper that guarantees pooled
        # connections are returned even when a request raises.
        self.assertIn("jobs=jobs[:FREE_TIER_ROWS]", src.replace(" ", ""))


class TestPriceBand(unittest.TestCase):
    def test_low_and_high_bands(self):
        # Each country is its own band now: its currency and its PPP-adjusted price (see
        # TestMultiCurrencyBandResolution in test_billing_intervals_and_mandates.py).
        self.assertEqual(dodo_payments.resolve_price_band("IN"), "in")
        self.assertEqual(dodo_payments.resolve_price_band("BR"), "br")
        self.assertEqual(dodo_payments.resolve_price_band("US"), "us")
        # A country with no entry in the price table is the one that falls to "high".
        self.assertEqual(dodo_payments.resolve_price_band("ZZ"), "high")

    def test_unknown_country_falls_back_to_the_higher_band(self):
        """Charging too little because we guessed is the expensive mistake."""
        self.assertEqual(dodo_payments.resolve_price_band(""), "high")
        self.assertEqual(dodo_payments.resolve_price_band(None), "high")
        self.assertEqual(dodo_payments.resolve_price_band("ZZ"), "high")

    def test_a_hosting_network_never_gets_the_discount(self):
        """A datacentre IP says where a server is, not where a person lives - which is
        exactly the hole a VPN is bought to exploit."""
        self.assertEqual(dodo_payments.resolve_price_band("IN", is_datacenter=True), "high")

    def test_the_advertised_prices_are_the_agreed_ones(self):
        low = dodo_payments.pricing_table("low")
        high = dodo_payments.pricing_table("high")
        self.assertEqual([p["display"] for p in low["plans"]], ["Free", "₹199", "₹799"])
        self.assertEqual([p["display"] for p in high["plans"]], ["Free", "$19", "$79"])

    def test_the_client_cannot_name_a_product_or_an_amount(self):
        """create_checkout takes a tier name only. If the browser could name a product id
        or a price, it could name a cheaper one."""
        import inspect
        sig = inspect.signature(dodo_payments.create_checkout)
        for forbidden in ("amount", "price", "product_id", "currency"):
            self.assertNotIn(forbidden, sig.parameters)

    def test_an_unknown_tier_is_refused(self):
        self.assertIn("error", dodo_payments.create_checkout("enterprise", "u1"))
        self.assertIn("error", dodo_payments.create_checkout("", "u1"))


class TestWebhookIsTheOnlyWayToChangeAPlan(unittest.TestCase):
    def test_activation_and_cancellation_map_to_tiers(self):
        act = {"type": "subscription.active",
               "data": {"metadata": {"clerk_id": "u_1", "tier": "ultimate"}}}
        self.assertEqual(dodo_payments.plan_change_from_event(act), ("u_1", "ultimate"))
        cancel = {"type": "subscription.cancelled",
                  "data": {"metadata": {"clerk_id": "u_1", "tier": "ultimate"}}}
        self.assertEqual(dodo_payments.plan_change_from_event(cancel), ("u_1", "free"))

    def test_an_event_without_our_metadata_changes_nothing(self):
        """The tier comes from metadata we set, not from a product name - renaming a
        product in the Dodo dashboard must not silently change who gets what."""
        self.assertIsNone(dodo_payments.plan_change_from_event(
            {"type": "subscription.active", "data": {}}))
        self.assertIsNone(dodo_payments.plan_change_from_event({"type": "payment.succeeded"}))
        self.assertIsNone(dodo_payments.plan_change_from_event(None))

    def test_an_unrecognised_tier_in_metadata_does_not_grant_ultimate(self):
        evt = {"type": "subscription.active",
               "data": {"metadata": {"clerk_id": "u_1", "tier": "godmode"}}}
        self.assertEqual(dodo_payments.plan_change_from_event(evt), ("u_1", "pro"))

    def test_unsigned_webhooks_are_rejected(self):
        from security_engine import verify_standard_webhook
        self.assertIsNone(verify_standard_webhook(b"{}", {}, "", prefix="webhook"))
        self.assertIsNone(verify_standard_webhook(
            b"{}", {"webhook-id": "a", "webhook-timestamp": "1", "webhook-signature": "v1,x"},
            "whsec_aGVsbG8=", prefix="webhook"))


class TestScorerReadsTheNewProfile(unittest.TestCase):
    """A preference nothing reads is worse than no preference - that is exactly what
    happened to `kinds`, which had a scorer bonus and no pushdown for months."""

    def _score(self, meta, prefs):
        return score_job_match("", meta.get("title", "Engineer"), "", [], meta, prefs)

    def test_category_match_beats_category_mismatch(self):
        prefs = {"categories": ["engineering/software/backend"]}
        hit = self._score({"title": "Backend Engineer",
                           "category_path": "engineering/software/backend"}, prefs)
        miss = self._score({"title": "Backend Engineer",
                            "category_path": "healthcare/nursing"}, prefs)
        self.assertGreater(hit, miss)

    def test_the_generic_parent_ranks_between_exact_and_unrelated(self):
        prefs = {"categories": ["engineering/software/backend"]}
        exact = self._score({"category_path": "engineering/software/backend"}, prefs)
        parent = self._score({"category_path": "engineering/software"}, prefs)
        other = self._score({"category_path": "finance/ib"}, prefs)
        self.assertGreater(exact, parent)
        self.assertGreater(parent, other)

    def test_own_graduation_cohort_outranks_a_generic_early_career_role(self):
        prefs = {"grad_year": 2026}
        mine = self._score({"grad_years": [2026]}, prefs)
        generic = self._score({"grad_years": []}, prefs)
        theirs = self._score({"grad_years": [2024]}, prefs)
        self.assertGreater(mine, generic)
        self.assertGreater(generic, theirs)

    def test_ic_versus_manager_only_scores_when_the_posting_says(self):
        prefs = {"leadership_track": "ic"}
        unknown = self._score({"leadership": ""}, prefs)
        match = self._score({"leadership": "ic"}, prefs)
        mismatch = self._score({"leadership": "manager"}, prefs)
        self.assertGreater(match, unknown)
        self.assertGreater(unknown, mismatch)

    def test_a_named_city_outranks_the_same_country_elsewhere(self):
        """"Parent country roles still visible, ranked lower" - matching city and country
        with the same weight collapses exactly that requirement."""
        prefs = {"cities": ["bengaluru"], "location_countries": ["in"]}
        city = self._score({"location": "Bengaluru, Karnataka, India",
                            "location_scope": "india"}, prefs)
        country = self._score({"location": "Jaipur, Rajasthan, India",
                               "location_scope": "india"}, prefs)
        abroad = self._score({"location": "Warsaw, Poland", "location_scope": "pl"}, prefs)
        self.assertGreater(city, country)
        self.assertGreater(country, abroad)

    def test_a_city_spelt_the_other_way_still_matches(self):
        prefs = {"cities": ["bengaluru"]}
        a = self._score({"location": "Bangalore, India"}, prefs)
        b = self._score({"location": "Bengaluru, India"}, prefs)
        self.assertEqual(a, b)


class TestTaxonomyPayloadMatchesWhatTheIndexStores(unittest.TestCase):
    def test_every_offered_country_maps_to_a_real_scope(self):
        for region in taxonomy.REGIONS:
            for c in region["countries"]:
                self.assertIn(c["code"], taxonomy.COUNTRY_TO_SCOPE)

    def test_employment_types_offered_are_the_ones_validated_on_save(self):
        """A value the onboarding offers but the save path drops is a silently lost
        answer - the user picks it, it never lands, and nothing says so."""
        import inspect
        src = inspect.getsource(D.DashboardHandler._do_POST)  # _do_POST is the real
        # handler; do_POST is the thin wrapper that guarantees pooled
        # connections are returned even when a request raises.
        self.assertIn("_valid_emp", src)
        self.assertIn("taxonomy.EMPLOYMENT_TYPES", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestRetagNeverDowngrades(unittest.TestCase):
    """retag_jobs.py has only a title and a location. Every description-derived signal it
    computes is therefore weaker than what the ingest path produced, and a first
    production run proved what happens when it writes anyway: **29,722 rows' domain**
    changed (3,971 operations -> unspecified alone) and **15,214 rows' seniority**, almost
    all of the latter to the tagger's "mid" fallback - a title naming no level defaults to
    mid, while a real description had said otherwise.

    The rule is now: a computed value wins only when it is more informative than the
    stored one. These tests pin it, because the failure is silent and only visible by
    diffing the catalogue afterwards.
    """

    RICH = {
        "industry_domain": "life_sciences", "role_type": "senior", "yoe_min": 8,
        "education_req": "masters", "clearance_req": "secret", "citizenship_req": "citizen",
        "employment_type": "contract", "work_arrangement": "remote",
        "visa_supported": True, "tech_stack": ["python"], "relocation_supported": True,
    }

    def _retag(self, title, existing, **kw):
        import retag_jobs
        v = retag_jobs.classify(title, "Remote", "https://example.com/jobs/1",
                                existing, **kw)
        keys = ["industry_domain", "role_type", "yoe_min", "grad_year", "tech_stack",
                "education_req", "clearance_req", "citizenship_req", "employment_type", "certifications",
                "location_scope", "work_arrangement", "visa_supported",
                "relocation_supported", "category_path", "seniority_label",
                "leadership", "org_type", "is_campus", "grad_years"]
        return dict(zip(keys, v))

    def test_a_title_naming_no_level_keeps_the_stored_one(self):
        got = self._retag("Specialist", self.RICH)
        self.assertEqual(got["role_type"], "senior")
        self.assertEqual(got["yoe_min"], 8)

    def test_a_kept_new_grad_keeps_its_zero_years(self):
        """0 is a stored value, not a missing one. Reading it as falsy kept new_grad but took
        the fallback's 2, which put 4,424 "new grad, 2+ yrs" rows in front of freshers."""
        got = self._retag("Specialist", dict(self.RICH, role_type="new_grad", yoe_min=0))
        self.assertEqual((got["role_type"], got["yoe_min"]), ("new_grad", 0))

    def test_a_title_that_does_name_a_level_wins(self):
        got = self._retag("Senior Backend Engineer", dict(self.RICH, role_type="junior"))
        self.assertEqual(got["role_type"], "senior")

    def test_one_specific_domain_is_never_swapped_for_another(self):
        """"Specialist" reads as business and would have overwritten life_sciences."""
        self.assertEqual(self._retag("Specialist", self.RICH)["industry_domain"],
                         "life_sciences")

    def test_a_missing_domain_is_filled_in(self):
        got = self._retag("Registered Nurse", dict(self.RICH, industry_domain="unspecified"))
        self.assertNotEqual(got["industry_domain"], "unspecified")

    def test_description_derived_signals_survive(self):
        got = self._retag("Specialist", self.RICH)
        self.assertEqual(got["education_req"], "masters")
        self.assertEqual(got["clearance_req"], "secret")
        self.assertEqual(got["citizenship_req"], "citizen")
        self.assertEqual(got["employment_type"], "contract")
        self.assertEqual(got["work_arrangement"], "remote")
        self.assertIs(got["visa_supported"], True)
        self.assertEqual(got["tech_stack"], ["python"])
        self.assertIs(got["relocation_supported"], True)

    def test_an_empty_row_gets_the_full_computed_classification(self):
        """Gap-filling must not become a no-op: a row with nothing stored still gets
        everything the title can produce, including the taxonomy columns."""
        got = self._retag("Senior Backend Engineer", {})
        self.assertEqual(got["role_type"], "senior")
        self.assertEqual(got["category_path"], "engineering/software/backend")
        self.assertEqual(got["seniority_label"], "senior")

    def test_force_reclassifies_everything(self):
        """The escape hatch for a deliberate matcher change."""
        got = self._retag("Specialist", self.RICH, force=True)
        self.assertEqual(got["role_type"], "mid")
        self.assertNotEqual(got["industry_domain"], "life_sciences")


class TestAccountMerging(unittest.TestCase):
    """One person with two Clerk identities. Found in production: an email with two
    clerk_ids, so a plan bought on one left the other on the free tier."""

    def test_the_highest_plan_wins(self):
        """Merging must never demote anyone."""
        self.assertEqual(D.best_tier(["free", "pro"]), "pro")
        self.assertEqual(D.best_tier(["ultimate", "pro", "free"]), "ultimate")
        self.assertEqual(D.best_tier(["free", "free"]), "free")
        self.assertEqual(D.best_tier([]), "free")

    def test_an_unknown_tier_does_not_win(self):
        """A junk value must not out-rank a real paid plan just by being unrecognised."""
        self.assertEqual(D.best_tier(["pro", "enterprise_plus"]), "pro")
        self.assertEqual(D.best_tier([None, "ultimate"]), "ultimate")

    def test_only_a_verified_email_can_merge(self):
        """An unverified address is a claim, not an identity - merging on one would let
        anyone take over an account by signing up with someone else's email and never
        confirming it."""
        verified = {
            "primary_email_address_id": "idn_1",
            "email_addresses": [
                {"id": "idn_1", "email_address": "A@Example.com",
                 "verification": {"status": "verified"}}],
        }
        self.assertEqual(D.verified_primary_email(verified), "a@example.com")

        unverified = {
            "primary_email_address_id": "idn_1",
            "email_addresses": [
                {"id": "idn_1", "email_address": "a@example.com",
                 "verification": {"status": "unverified"}}],
        }
        self.assertEqual(D.verified_primary_email(unverified), "")

    def test_a_verified_secondary_address_is_not_the_identity(self):
        """Only the primary. A verified alias someone added is not who the account is."""
        payload = {
            "primary_email_address_id": "idn_1",
            "email_addresses": [
                {"id": "idn_1", "email_address": "primary@example.com",
                 "verification": {"status": "unverified"}},
                {"id": "idn_2", "email_address": "other@example.com",
                 "verification": {"status": "verified"}}],
        }
        self.assertEqual(D.verified_primary_email(payload), "")

    def test_malformed_payloads_merge_nothing(self):
        for payload in (None, {}, {"email_addresses": None},
                        {"email_addresses": ["not-a-dict"]},
                        {"email_addresses": [{"email_address": "x@y.com"}]}):
            self.assertEqual(D.verified_primary_email(payload), "", repr(payload))

    def test_merge_needs_a_real_email(self):
        self.assertIsNone(D.merge_accounts_by_email(None, ""))
        self.assertIsNone(D.merge_accounts_by_email(None, "not-an-email"))

    def test_merge_carries_the_tracker_and_followed_companies(self):
        """Reads resolve to the canonical row, so anything left on a merged account would
        silently vanish from the person's tracker."""
        ran = []

        class Cur:
            def __init__(s): s.last = ""; s.n = 0
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def execute(s, sql, params=None):
                s.last = sql; ran.append((sql, params))
            def fetchall(s):
                return [(1, "paid_u", "pro", True, True, None, 5, 1),
                        (2, "free_u", "free", False, False, None, 0, 0)]
            def fetchone(s): return (True,)

        class Conn:
            def cursor(s): return Cur()
            def commit(s): pass

        out = D.merge_accounts_by_email(Conn(), "a@b.co")
        self.assertEqual(out["canonical"], "paid_u")
        sqls = " ".join(q for q, _ in ran)
        self.assertIn("UPDATE user_job_applications", sqls)
        self.assertIn("UPDATE tracked_companies", sqls)
        mv = next(p for q, p in ran if q.startswith("UPDATE user_job_applications"))
        self.assertEqual(mv, (1, [2], 1))

    def test_the_paid_identity_is_canonical(self):
        """Pinned on the source. Dodo's subscription metadata names a specific clerk_id,
        so making the free identity canonical would leave the next renewal webhook
        upgrading a row nothing reads."""
        import inspect
        src = inspect.getsource(D.merge_accounts_by_email)
        self.assertIn("_TIER_RANK.get(r[2], 0)", src)

    def test_synthetic_identities_are_never_merged(self):
        """`dev_admin` is the fallback every unauthenticated request resolves to and the
        identity ?e2e_bypass=1 browses as, so it carries whatever email the last request
        sent. Merging it folded the E2E identity into a real customer's account - anyone
        hitting the bypass would have been shown that person's saved profile."""
        self.assertIn("dev_admin", D.SYNTHETIC_IDENTITIES)
        import inspect
        src = inspect.getsource(D.merge_accounts_by_email)
        self.assertIn("SYNTHETIC_IDENTITIES", src)


class TestNewGradIsNotJustTheLabel(unittest.TestCase):
    """A posting titled "Software Engineer I" that asks for no experience *is* a new-grad
    role. The classifier files it as `junior` because that is what the title says, and it
    is right to - but a graduating student asking for new-grad roles wants those.

    Measured on the live index: Hyderabad holds 10 rows classified `new_grad` and 118
    classified `junior` with yoe_min <= 1. Filtering on the label alone hid 92% of what
    that student could actually apply to, which is how the feed came to show two roles for
    a city where a human finds a hundred.
    """

    def test_asking_for_new_grad_admits_zero_experience_juniors(self):
        sql = D.role_type_condition(["new_grad"])
        self.assertIn("'junior'", sql)
        self.assertIn("yoe_min", sql)

    def test_the_widening_is_bounded_by_stated_experience(self):
        """Junior roles wanting real experience must stay out - otherwise "new grad"
        quietly becomes "anything below senior"."""
        self.assertIn("<= 1", D.role_type_condition(["new_grad"]))

    def test_no_widening_for_any_other_rung(self):
        for rungs in (["internship"], ["senior"], ["mid", "senior"], []):
            sql = D.role_type_condition(rungs)
            self.assertNotIn("junior", sql, rungs)

    def test_the_widening_survives_case_and_whitespace(self):
        self.assertIn("junior", D.role_type_condition([" New_Grad "]))


class TestExperiencedPeopleDoNotSeeInternships(unittest.TestCase):
    """The mirror of "no senior roles in a student's feed", and the direction nobody
    checks. An internship has yoe_min = 0, so it passes the "asks for no more years than
    I have" gate every time - a person three to eight years into a career was being shown
    "VLSI Design Internship"."""

    def test_the_exclusion_exists_and_is_keyed_on_the_range_minimum(self):
        import inspect
        src = inspect.getsource(D.build_scored_jobs)
        i = src.find("<> 'internship'")
        self.assertGreater(i, -1, "nothing excludes internships from an experienced feed")
        clause = src[max(0, i - 700):i]
        # Anyone past study, however they described themselves (it once keyed on stage ==
        # "professional" alone, so "Already working" with five years still saw internships).
        self.assertIn("not still_studying(_p)", clause)
        self.assertIn("_exp_lo >= 1", clause)

    def test_a_career_switcher_still_sees_them(self):
        """Someone whose stated range starts at zero may be changing field, and an
        internship is a real option for them - so the gate is the minimum, not the stage
        alone."""
        import inspect
        src = inspect.getsource(D.build_scored_jobs)
        i = src.find("<> 'internship'")
        self.assertIn("_exp[0]", src[max(0, i - 700):i])

    def test_an_explicit_request_still_wins(self):
        """Someone who ticks Internship gets internships, whatever their experience."""
        import inspect
        src = inspect.getsource(D.build_scored_jobs)
        i = src.find("<> 'internship'")
        self.assertIn('"internship" not in asked', src[max(0, i - 700):i])
