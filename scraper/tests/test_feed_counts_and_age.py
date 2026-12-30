"""The two numbers on a job card and above the feed, and which clock each one is on.

Both were reported by testers as bugs and both were the same kind of mistake - a value
that was easy to reach standing in for the value that was actually meant.

  * The age badge read `scraped_at`, so "7d ago" meant "we crawled this a week ago".
    It made the badge meaningless, made "fresh" count zero against a full feed, and made
    two rows of the same role differ purely by which scrape batch caught them.
  * The feed header read `len(scored_rows)`, which the SQL `LIMIT 1500` caps, so every
    broad filter reported exactly "1500 jobs" next to city chips reading 12,669.
"""
import datetime
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DASH = os.path.join(HERE, "dashboard.py")
TPL = os.path.join(HERE, "dashboard_template.html")


def dashboard_src():
    with open(DASH, encoding="utf-8") as fh:
        return fh.read()


def template_src():
    with open(TPL, encoding="utf-8") as fh:
        return fh.read()


class TestAgeClock(unittest.TestCase):
    """`posted_at` when the employer told us, `scraped_at` only as a fallback."""

    def setUp(self):
        self.src = dashboard_src()
        start = self.src.index("scraped_dt = scraped_at if scraped_at.tzinfo")
        self.block = self.src[start:start + 1400]

    def test_posted_at_is_preferred_over_scraped_at(self):
        self.assertIn("posted_dt = parse_posted_at(posted_at)", self.block)
        self.assertIn("posted_known = posted_dt is not None", self.block)
        self.assertIn("mins_ago = max(1, int(delta / 60))", self.block)

    def test_scrape_time_is_still_reported_separately(self):
        """"verified live · checked 2h ago" is a different fact from the posting date and
        must not be told from the same number."""
        self.assertIn("checked_mins", self.block)
        self.assertIn('"checked_mins": checked_mins', self.src)

    def test_the_two_clocks_are_distinguishable_by_the_client(self):
        """A fallback must never be presented as a posting date. The flag is what lets
        the card say "seen" instead of "posted"."""
        self.assertIn('"posted_known": posted_known', self.src)

    def test_an_impossible_posted_date_falls_back(self):
        """A posting dated in the future is a parsing artefact, not a fact. Rendering it
        would produce a negative age."""
        self.assertIn("400 * 86400", self.block)
        self.assertIn("posted_known = False", self.block)

    def test_the_arithmetic(self):
        """The rule itself, run rather than grepped: given both timestamps, age comes
        from posted_at and the checked figure from scraped_at."""
        now = datetime.datetime(2026, 9, 3, 12, 0, tzinfo=datetime.timezone.utc)
        posted = now - datetime.timedelta(days=10)
        scraped = now - datetime.timedelta(hours=2)

        checked_mins = max(1, int((now - scraped).total_seconds() / 60))
        delta = (now - posted).total_seconds()
        posted_known = 0 <= delta <= 400 * 86400
        mins = max(1, int(delta / 60)) if posted_known else checked_mins

        self.assertTrue(posted_known)
        self.assertEqual(mins, 10 * 24 * 60)      # 10 days, the employer's clock
        self.assertEqual(checked_mins, 120)        # 2 hours, ours
        self.assertNotEqual(mins, checked_mins)

    def test_future_posted_date_is_rejected_by_the_same_arithmetic(self):
        now = datetime.datetime(2026, 9, 3, 12, 0, tzinfo=datetime.timezone.utc)
        posted = now + datetime.timedelta(days=3)
        delta = (now - posted).total_seconds()
        self.assertFalse(0 <= delta <= 400 * 86400)


class TestPostedAtParsing(unittest.TestCase):
    """`jobs.posted_at` is a TEXT column and every source writes its own format.

    Measured on the live index: 98% of rows carry a value, and the values are a mix of
    ISO dates and epoch stamps in two different units. One parser has to take all of it,
    and must return None rather than guess - the caller falls back to the scrape time and
    labels the card "seen" instead of "posted", which is honest. A wrong date is worse
    than no date, because "posted 3 days ago" is a claim someone acts on.
    """

    def setUp(self):
        import dashboard
        self.parse = dashboard.parse_posted_at

    def test_iso_date(self):
        got = self.parse("2026-08-21")
        self.assertEqual((got.year, got.month, got.day), (2026, 8, 21))
        self.assertIsNotNone(got.tzinfo)

    def test_iso_datetime_with_zulu(self):
        got = self.parse("2026-08-21T10:30:00Z")
        self.assertEqual((got.hour, got.minute), (10, 30))
        self.assertIsNotNone(got.tzinfo)

    def test_iso_datetime_keeps_its_offset(self):
        got = self.parse("2026-08-21T10:30:00+05:30")
        self.assertIsNotNone(got.tzinfo)
        self.assertEqual(got.utcoffset(), datetime.timedelta(hours=5, minutes=30))

    def test_epoch_milliseconds(self):
        """Workday and some Greenhouse rows store ms. Read as seconds this lands in 2026
        + 54,000 years, which would render as a wildly future posting."""
        got = self.parse("1781507031822")
        self.assertEqual(got.year, 2026)

    def test_epoch_seconds(self):
        got = self.parse("1781507031")
        self.assertEqual(got.year, 2026)

    def test_seconds_and_millis_agree_on_the_same_instant(self):
        self.assertEqual(self.parse("1781507031").date(),
                         self.parse("1781507031822").date())

    def test_unusable_values_return_none_rather_than_a_guess(self):
        for bad in (None, "", "   ", "not a date", "99999999999999999999", "0"):
            self.assertIsNone(self.parse(bad), bad)

    def test_already_a_datetime_is_passed_through_and_made_aware(self):
        naive = datetime.datetime(2026, 8, 21, 9, 0)
        got = self.parse(naive)
        self.assertIsNotNone(got.tzinfo)
        self.assertEqual(got.hour, 9)


class TestSortUsesTheScrapeClockNotThePostedClock(unittest.TestCase):
    """"Freshest" and the match-score tiebreak both have to sort on `checked_mins`
    (scraped_at), never on `mins` (posted_at-preferred).

    Reported by a real user: "Freshest" showed a 3-day-old posting as the top result
    despite the scraper having ingested 40,000+ rows in the previous 24 hours, and the
    match-sorted feed "looked very random". Root cause was the same substitution in two
    places: the SQL pool for both sort modes is already `ORDER BY scraped_at DESC LIMIT
    1500` - "the rows we most recently discovered" - and re-sorting that pool by `mins`
    resorts it by a *different* clock (the employer's claimed posting date) that happens
    to be missing or stale on an arbitrary subset of rows. Two clocks blended under one
    sort key is indistinguishable from random to whoever is looking at the result.

    For a sparse or un-onboarded profile, where most rows tie on match score, the
    tiebreak *is* the visible order - so this bug's effect was far bigger under "Best
    match" than the "Freshest" toggle where it was first noticed.
    """

    def setUp(self):
        self.src = dashboard_src()

    def test_freshest_sort_key_is_checked_mins(self):
        # Freshest is ordered in SQL now, over the whole eligible set: tier, then the scrape clock.
        i = self.src.index('"fresh": "tier ASC, scraped_at DESC, id DESC"')
        self.assertGreater(i, 0)
        self.assertNotIn('jobs.sort(key=lambda x: x["mins"])', self.src)

    def test_match_tiebreak_is_checked_mins(self):
        self.assertIn('"tier ASC, is_exact DESC, loose ASC, rank DESC, scraped_at DESC, id DESC"', self.src)
        self.assertIn('j["checked_mins"], j))', self.src)
        self.assertNotIn('x["mins"]))', self.src)
        self.assertNotIn('n, j["mins"], j))', self.src)


class TestMatchCount(unittest.TestCase):
    """The header counts what matched, not what fitted in the scoring window."""

    def setUp(self):
        self.src = dashboard_src()

    def test_a_count_query_runs_against_the_same_predicate(self):
        self.assertIn('f" FROM jobs_now {where_clause}", exact_params + tier_params + params)', self.src)

    def test_the_count_travels_with_the_rows(self):
        """A plain list cannot carry it, and changing the return type would touch every
        caller - hence the list subclass."""
        self.assertIn("class ScoredJobs(list)", self.src)
        self.assertIn("jobs.match_total = match_total", self.src)

    def test_total_count_is_the_match_total_not_the_row_count(self):
        self.assertIn('total_eligible = getattr(scored_jobs, "match_total", len(jobs))', self.src)
        # The old bug, in one line. If this reappears the header silently caps at 1500.
        self.assertNotIn("total_eligible = len(jobs)", self.src)

    def test_saturation_is_reported_so_the_ui_need_not_overclaim(self):
        self.assertIn("window_saturated", self.src)

    def test_scored_count_is_captured_before_the_free_tier_slice(self):
        """After the slice it would just repeat shown_count and tell the UI nothing."""
        i_capture = self.src.index("scored_count = len(jobs)")
        i_slice = self.src.index("jobs = jobs[:FREE_TIER_ROWS]")
        self.assertLess(i_capture, i_slice)


class TestTemplateReadsBothClocks(unittest.TestCase):
    def setUp(self):
        self.tpl = template_src()

    def test_the_badge_says_which_clock_it_is_on(self):
        self.assertIn("posted_known ?", self.tpl.replace("j.posted_known ?", "posted_known ?"))
        # Translated now: the two clocks are two dictionary keys.
        self.assertIn('t(j.posted_known ? "b_posted" : "b_seen")', self.tpl)
        # One word on the badge for both (owner, 24 Dec 2026: "seen", "verified" and "posted" side
        # by side confused people); the tooltip says which date it is.
        self.assertIn('b_posted: "Listed {ago}"', self.tpl)
        self.assertIn('b_seen: "Listed {ago}"', self.tpl)
        self.assertIn('(j.posted_known ? "Posted " : "First seen by us ")', self.tpl)

    def test_checked_uses_the_scrape_clock(self):
        """Both "verified live · checked" strings must read checked_mins, or they claim
        we re-verified the row on the day it was posted."""
        for m in re.finditer(r"checked ' \+ ago\(([^)]*)\)", self.tpl):
            self.assertIn("checked_mins", m.group(1))

    def test_freshness_has_one_definition(self):
        """The badge and the header count must agree on what "new" means."""
        self.assertIn("function isFresh(j)", self.tpl)
        self.assertNotIn("mins <= 240", self.tpl)

    def test_header_count_prefers_the_server_total(self):
        self.assertIn("(state.totalCount || list.length + skippedN)", self.tpl)

    def test_landing_counts_are_not_hardcoded(self):
        """Every user-facing figure comes from /api/stats/live. Hardcoding one is how
        "92,000+" once sat on the page against a 42k index."""
        for stale in ("40,000+ new listings", "4,962+ global company",
                      # Seen on production 2026-12-08: placeholders the footer showed on
                      # every static page (/demo, legal) that never runs the stats fetch,
                      # and the marquee's frozen board count.
                      ">42,000+<", ">4,000+<", "'4,962+ career pages'",
                      # Lakh grouping ("7,26,411+") on the English page.
                      "toLocaleString('en-IN')"):
            self.assertNotIn(stale, self.tpl)
        self.assertIn("live-dailycount", self.tpl)
        self.assertIn("live-targetcount", self.tpl)
        # Every "N open positions across M career pages" line stays hidden until both
        # live numbers arrive, so the page never shows a number nobody measured.
        lines = re.findall(r'<[^>]*class="[^"]*live-only[^"]*"[^>]*>', self.tpl)
        self.assertEqual(len(lines), 2, lines)
        for tag in lines:
            self.assertIn('display:none', tag)
        # Each count means what its label says (public_numbers.build, read by _build_stats_live):
        # boards with a live posting, not distinct employer names; postings confirmed in 24 h.
        src = (Path(__file__).parent.parent / "public_numbers.py").read_text(encoding="utf-8")
        self.assertIn("COUNT(DISTINCT target_id) FILTER (WHERE is_aggregator IS NOT TRUE)", src)
        self.assertIn("COALESCE(last_seen_at, scraped_at) >= NOW() - INTERVAL '24 hours'", src)

    def test_mcp_and_connector_copy_has_no_frozen_employer_count(self):
        """Directories cache the MCP instructions and tool descriptions, so they carry no
        board count at all (it read "about 5,000" while the index had ~13,900)."""
        for name in ("guaq_mcp.py", "connector_pages.py"):
            with open(os.path.join(HERE, name), encoding="utf-8") as fh:
                src = fh.read()
            for stale in ("5,000 employer", "~5,000"):
                self.assertNotIn(stale, src, name)


class TestResponsiveSpecificity(unittest.TestCase):
    """A `display` rule for a mobile-only control has to outrank `.btn.wide`.

    `.btn.wide{display:block}` is specificity (0,2,0). A bare `.filters-toggle-btn` is
    (0,1,0), so its `display:none` lost at every width and the mobile Filters button
    rendered as a full-width bar across the desktop layout. Media queries add no
    specificity, so nothing about the media block saves it - and the same trap had
    already been found and fixed once in this file for `width`, on the same element.
    """

    def setUp(self):
        self.tpl = template_src()

    def test_the_base_hidden_rule_outranks_btn_wide(self):
        self.assertIn(".btn.wide.filters-toggle-btn{display:none}", self.tpl)
        self.assertNotIn("\n.filters-toggle-btn{display:none}", self.tpl)

    def test_the_shown_rule_carries_the_same_weight(self):
        """The rule that reveals it below the breakpoint has always been written
        correctly; keep both halves matched so one cannot drift."""
        self.assertIn(".btn.wide.filters-toggle-btn{display:block", self.tpl)

    def test_dark_shadow_is_not_a_near_opaque_light_block(self):
        """A light mark on a dark ground advances much harder than the reverse. At .85
        alpha, behind every shadowed element, that is what read as "night mode is very
        overstimulating".

        Asserts the PROPERTY (every dark-mode shadow alpha stays low), not one literal
        value. It used to pin `.22` exactly, and a later calm pass that lowered it to
        `.13` - strictly more compliant with what this test is protecting - failed it.
        A threshold survives the next tuning pass; a magic number does not.
        """
        import re
        i = self.tpl.index(':root[data-theme="dark"]')
        block = self.tpl[i:i + 1600]
        alphas = [float(a) for a in
                  re.findall(r"--sh(?:-lg)?:[^;]*rgba\(255,\s*249,\s*236,\s*([.\d]+)\)", block)]
        self.assertTrue(alphas, "no dark-mode shadow alpha found - did the token move?")
        for a in alphas:
            self.assertLessEqual(a, 0.30, f"dark-mode shadow alpha {a} is back in "
                                          f"'bright block' territory")


class TestCityAliasesResolveBothWays(unittest.TestCase):
    """Asking for a city by any of its names must find rows spelled with any other.

    `CITY_ALIASES` is keyed on the canonical name - "bengaluru" -> [bengaluru, bangalore,
    bangaluru] - and the lookup used to be forward-only. So a request for "Bangalore",
    which is what the onboarding stores and what most people type, missed the map
    entirely and searched a bare `%bangalore%`, matching none of the rows spelled
    "Bengaluru". On the live index that is roughly 3,050 rows invisible to someone
    filtering on the city they live in, and the failure is silent: a shorter list looks
    like a quiet job market, not like a bug.
    """

    def setUp(self):
        import dashboard
        self.pats = dashboard.city_like_patterns

    def test_lookup_is_symmetric(self):
        for a, b in (("Bangalore", "Bengaluru"), ("Bombay", "Mumbai"),
                     ("Gurgaon", "Gurugram")):
            self.assertEqual(self.pats([a]), self.pats([b]),
                             f"{a} and {b} must search the same spellings")

    def test_a_variant_reaches_the_canonical_spelling(self):
        self.assertIn("%bengaluru%", self.pats(["Bangalore"]))
        self.assertIn("%mumbai%", self.pats(["Bombay"]))

    def test_an_unknown_city_still_searches_for_itself(self):
        """No alias group is not an error - most cities have one spelling."""
        self.assertEqual(self.pats(["Reykjavik"]), ["%reykjavik%"])

    def test_case_and_padding_are_ignored(self):
        self.assertEqual(self.pats(["  BANGALORE "]), self.pats(["bangalore"]))

    def test_a_nul_byte_does_not_reach_the_sql_param(self):
        """`cities` is arbitrary user_prefs JSON, never validated against a taxonomy
        (unlike `categories`). A NUL byte in it used to reach psycopg2 as a query
        parameter unchanged, and Postgres rejects that outright - "A string literal
        cannot contain NUL (0x00) characters" - turning into an unhandled 500 on
        /api/jobs for any profile whose saved city happened to contain one. Reproduced
        live against production with `cities: ["b\\x00engaluru"]`."""
        self.assertNotIn("\x00", "".join(self.pats(["beng\x00aluru"])))
        self.assertIn("%bengaluru%", self.pats(["beng\x00aluru"]))
        self.assertEqual(self.pats(["\x00"]), [])


class TestFreshnessDefaultDoesNotExcludeByAccident(unittest.TestCase):
    """The client-side "Posted within" filter's default value must not silently exclude
    the vast majority of real, matching jobs.

    Reported live and reproduced exactly: a real onboarded profile's feed showed "1 of
    656 jobs" - the server correctly returned 656 matches, but the client's own
    `visible()` filter (`j.mins > f.fresh * 60`) discarded 655 of them. FRESHMAX (the
    default value of `f.fresh`) was 336 hours (14 days), which was harmless right up
    until `mins` started preferring `posted_at` over `scraped_at` - before that change
    `mins` was always the scrape clock, always small, and this default never actually
    excluded anything. Once `mins` reflects a real posting date, 14 days excludes nearly
    every currently-open role that was simply posted a while ago: measured on that same
    feed, 655 of 656 real matches were older than 14 days.

    Same failure class as every other "absent must never exclude" bug this codebase has
    already fixed elsewhere - just introduced fresh by the age-clock change rather than
    inherited from one.
    """

    def setUp(self):
        self.tpl = template_src()

    def test_freshmax_covers_a_realistic_posting_age(self):
        i = self.tpl.index("var FRESHMAX = ")
        line = self.tpl[i:self.tpl.index(";", i)]
        value = int(line.split("=")[1].strip())
        # 336 (14 days) is the exact value that caused the reported bug; anything in that
        # neighbourhood reintroduces it. A year is the deliberate replacement - see the
        # comment directly above this line in the template for the measured justification.
        self.assertGreaterEqual(value, 8760, "FRESHMAX must comfortably cover a year-old "
                                "posting, or this regresses to excluding most real jobs")

    def test_the_formatter_reads_sensibly_at_the_new_default(self):
        """A default value the slider actually reaches has to display as something a
        user reads as "no limit", not as a literal, alarming day count."""
        i = self.tpl.index("hrs: function(h)")
        block = self.tpl[i:i + 400]
        self.assertIn("any time", block)


class TestOnboardingIsAskedWhenUnknown(unittest.TestCase):
    def test_a_failed_profile_lookup_still_offers_onboarding(self):
        """The two mistakes are not symmetric: showing the wizard twice costs a click,
        skipping it leaves a user with no profile and an unranked feed. A tester hit the
        skip, right after sign-up, which is when the lookup is most likely to fail."""
        tpl = template_src()
        i = tpl.index("            renderFilters();\n            fetchBackendJobs();\n          });")
        # Walk back to the catch that precedes it and confirm it opens onboarding.
        catch = tpl.rindex(".catch(function(){", 0, i)
        self.assertIn("if (!state.onboarded)", tpl[catch:i])

    def test_the_flag_is_maintained_from_both_sources(self):
        tpl = template_src()
        self.assertIn("state.onboarded = !!prof.onboarding_completed;", tpl)
        self.assertIn("state.onboarded = true;", tpl)
        self.assertIn("onboarded: false,", tpl)


if __name__ == "__main__":
    unittest.main()
