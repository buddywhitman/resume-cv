"""Ops console accuracy, account moderation, and the feed diagnostic.

The user's own complaint: unresolvable/ambiguous targets (an acronym shared by many real
organisations — "iit" — or a domain that turned out to already be covered under a
different target id) were showing up as "failing" in the ops console, muddying the one
number an operator actually needs: is anything we're ACTUALLY attempting broken. And a
support question ("why is samvidghosh@gmail.com's feed empty") used to mean reading
build_scored_jobs by eye against a raw preferences row.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

ROOT = Path(__file__).parent.parent
DASH = (ROOT / "dashboard.py").read_text(encoding="utf-8")
SEC = (ROOT / "security_engine.py").read_text(encoding="utf-8")


class TestUnresolvableTargetsAreExcludedFromHealthCounts(unittest.TestCase):
    def test_targets_json_can_mark_a_target_unresolvable(self):
        self.assertIn('unresolvable_targets = set()', DASH)
        self.assertIn('t.get("unresolvable")', DASH)

    def test_every_target_health_aggregate_excludes_them(self):
        i = DASH.index('out["target_status"]')
        j = DASH.index('out["unresolvable_count"]')
        block = DASH[i:j]
        # Every one of the four aggregates must filter on the exclusion list — a count
        # left out here would quietly keep counting a target we've stopped attempting.
        for label in ('out["target_status"]', 'out["by_method"]', 'out["worst_targets"]',
                     'out["degraded"]'):
            idx = block.index(label)
            self.assertIn("target_id != ALL(%s)", block[idx:idx + 600],
                          f"{label} does not exclude unresolvable targets")

    def test_targets_configured_count_also_excludes_them(self):
        self.assertIn(
            '"targets_configured": len(target_tracks or {}) - len(unresolvable_targets)',
            DASH)


class TestUnresolvableTargetsAreNamedAndSkipped(unittest.TestCase):
    """The five specific targets diagnosed in the previous session as an acronym shared
    by many organisations, or a domain that turned out to duplicate coverage elsewhere."""

    KNOWN = ("iit", "cypress", "infinitylabs", "hindustan-unilever", "microsoft_msr")

    def setUp(self):
        import json
        self.targets = {t["id"]: t for t in
                        json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))}

    def test_each_is_marked_unresolvable_with_a_reason(self):
        for tid in self.KNOWN:
            self.assertIn(tid, self.targets, tid)
            self.assertTrue(self.targets[tid].get("unresolvable"), tid)
            self.assertTrue(self.targets[tid].get("unresolvable_reason"), tid)

    def test_scraper_skips_them_before_any_network_call(self):
        src = (ROOT / "scraper.py").read_text(encoding="utf-8")
        i = src.index('if method == "github_api"')
        block = src[i:i + 900]
        self.assertIn('target.get("unresolvable")', block)
        self.assertIn("return []", block)


class TestObservabilityIsCheckedAgainstIsFresh(unittest.TestCase):
    def test_cache_ttl_is_short_not_a_full_minute(self):
        """This page is opened precisely when something looks wrong; a minute-old
        'everything's fine' is the worst moment for it to be stale."""
        self.assertIn('ttl_seconds=15', DASH[DASH.index('"observability"'):
                                             DASH.index('"observability"') + 2000])

    def test_the_payload_says_how_fresh_it_is(self):
        self.assertIn('out["generated_at"]', DASH)


class TestFeedDiagnostic(unittest.TestCase):
    """build_scored_jobs's diag_stages hook, and the plain-English verdict built on it."""

    def test_diag_stages_receives_a_snapshot_at_every_meaningful_filter(self):
        i = DASH.index("def build_scored_jobs")
        j = DASH.index("\ndef ", i + 20)
        block = DASH[i:j]
        # "work authorisation and preferred cities" is deliberately one stage. The city
        # preference now lives INSIDE the authorized eligibility arm rather than as a
        # separate AND — that placement is what fixed "abroad · sponsors a visa returns
        # 0 jobs" — so they are a single SQL condition and reporting them as two funnel
        # steps would claim a precision the query no longer has. A funnel that invents a
        # stage boundary is worse than one with fewer stages: this panel exists to answer
        # "which filter emptied my feed", and a fabricated split points at the wrong one.
        # Only eligibility excludes now; preferences rank (feed_rank_sql), so they are not
        # funnel stages.
        for label in ("active jobs", "your education level", "your years-of-experience range",
                     "no stated above-entry roles while still studying",
                     "sources you turned off", "work authorisation"):
            self.assertIn(f'_mark("{label}")', block, f"missing snapshot: {label}")

    def test_the_funnel_replays_the_same_conditions_the_real_query_used(self):
        """Never a second, hand-written approximation that could drift from what the
        query actually does — it slices the identical `conditions`/`params` lists."""
        i = DASH.index("if diag_stages is not None:\n        funnel")
        block = DASH[i:i + 700]
        self.assertIn("conditions[:n_cond]", block)
        self.assertIn("params[:n_param]", block)

    def test_verdict_not_empty(self):
        from dashboard import _diagnose_feed_verdict
        v = _diagnose_feed_verdict(True, [
            {"stage": "active jobs", "remaining": 500},
            {"stage": "your chosen categories", "remaining": 40},
            {"stage": "final (all filters)", "remaining": 40},
        ])
        self.assertIn("40", v)
        self.assertIn("Not empty", v)

    def test_verdict_names_the_stage_that_actually_zeroed_it(self):
        from dashboard import _diagnose_feed_verdict
        v = _diagnose_feed_verdict(True, [
            {"stage": "active jobs", "remaining": 500},
            {"stage": "your education level", "remaining": 30},
            {"stage": "your chosen categories", "remaining": 0},
            {"stage": "final (all filters)", "remaining": 0},
        ])
        self.assertIn('"your chosen categories" is the filter', v)
        self.assertNotIn("your education level", v)

    def test_verdict_flags_unfinished_onboarding_before_anything_else(self):
        from dashboard import _diagnose_feed_verdict
        v = _diagnose_feed_verdict(False, [])
        self.assertIn("never marked complete", v)

    def test_endpoint_requires_admin_auth(self):
        i = DASH.index('path == "/api/admin/diagnose-feed"')
        self.assertIn("require_admin_auth", DASH[i:i + 200])


def _jobs_suspension_block() -> str:
    """The suspension gate inside /api/jobs.

    Anchored on the gate itself, not on a byte offset from the start of the route. Four
    of these assertions failed at once when an unrelated comment was added forty lines
    above — the code they check was untouched, it had merely slid past a fixed
    `[i:i+4200]` window. A test that breaks on comment length is measuring the wrong
    thing.
    """
    start = DASH.index('"SELECT is_pro, resume_text')     # /api/jobs' own user lookup
    end = DASH.index("status=403", start)
    return DASH[start:end + 40]


class TestSuspensionEnforcement(unittest.TestCase):
    """A suspended account used to keep working normally — is_suspended was written by
    the admin panel and read by nothing. Both the profile load and the feed itself must
    refuse a suspended account, with the reason and appeal path in the response."""

    def test_profile_endpoint_checks_suspension(self):
        """Anchored on the suspension read itself. Slicing a fixed 4,300 characters from
        the start of the route broke the moment an unrelated comment was added above it —
        the third time a byte-offset assertion in this file has failed on comment growth
        rather than on behaviour."""
        start = DASH.index('"COALESCE(is_suspended, FALSE), suspension_reason, suspended_until, "')
        block = DASH[start:DASH.index('"appeal_email": SUPPORT_EMAIL', start) + 60]
        self.assertIn("is_suspended", block)
        self.assertIn("suspended_until", block)
        self.assertIn("appeal_email", block)

    def test_jobs_endpoint_refuses_a_suspended_account(self):
        block = _jobs_suspension_block()
        self.assertIn("is_suspended", block)
        self.assertIn("status=403", block)

    def test_an_expiring_suspension_lifts_itself_without_a_cron(self):
        """Same shape as risk_engine's deny-registry expiry: compared against NOW() at
        read time, not flipped by a background job."""
        block = _jobs_suspension_block()
        self.assertIn("datetime.datetime.now(datetime.timezone.utc)", block)

    def test_null_suspended_until_means_permanent_not_expired(self):
        block = _jobs_suspension_block()
        self.assertIn("_until is None or", block)

    def test_appeal_endpoint_is_not_behind_admin_auth(self):
        """The one control a suspended person can reach must not itself require the
        admin login they don't have. Checked as an actual call, not a bare substring —
        the surrounding comment legitimately contains the words "require_admin_auth"
        while explaining why it's absent."""
        i = DASH.index('elif path == "/api/user/appeal":')
        block = DASH[i:DASH.index('elif path ==', i + 30)]
        self.assertNotIn("self.require_admin_auth()", block)
        self.assertIn("resolve_clerk_id", block)

    def test_appeal_is_scoped_to_the_callers_own_account(self):
        i = DASH.index('elif path == "/api/user/appeal":')
        block = DASH[i:i + 1600]
        self.assertIn("WHERE clerk_id = %s", block)


class TestSuspendRequiresAReason(unittest.TestCase):
    def test_a_reason_is_mandatory(self):
        i = SEC.index('if action == "suspend":')
        block = SEC[i:i + 1200]
        self.assertIn('"A reason is required', block)

    def test_no_duration_means_a_ban_not_a_default_length(self):
        """An admin who forgets to set a duration bans by default — the safer accident,
        matching the deny-registry's own 'permanent only if a human chose it' rule."""
        i = SEC.index('if action == "suspend":')
        block = SEC[i:i + 1600]
        self.assertIn("suspended_until = NULL", block)
        self.assertIn("if days > 0:", block)

    def test_unsuspend_clears_the_appeal_too(self):
        i = SEC.index('elif action == "unsuspend":')
        block = SEC[i:i + 400]
        self.assertIn("appeal_text = NULL", block)

    def test_rejecting_an_appeal_clears_it_rather_than_leaving_it_pending_forever(self):
        i = SEC.index('elif action == "resolve_appeal":')
        block = SEC[i:i + 700]
        self.assertIn("appeal_text = NULL", block)


class TestMaintenanceIsAdminTriggerable(unittest.TestCase):
    """'Apply the 6 pending repairs' used to mean shell access to the edge node that
    this session does not have. The dashboard already holds a pool onto the real
    database — let the admin console trigger the same DB-only operation directly."""

    def test_run_maintenance_endpoint_exists_and_is_gated(self):
        i = DASH.index('elif path == "/api/admin/run-maintenance":')
        block = DASH[i:i + 400]
        self.assertIn("require_admin_auth", block)

    def test_it_calls_the_same_function_the_cli_script_uses(self):
        i = DASH.index('elif path == "/api/admin/run-maintenance":')
        block = DASH[i:i + 1200]
        self.assertIn("update_repair_outcomes_on", block)

    def test_repair_targets_exposes_a_connection_taking_version(self):
        rt = (ROOT / "repair_targets.py").read_text(encoding="utf-8")
        self.assertIn("def update_repair_outcomes_on(conn)", rt)
        # The CLI entry point must delegate to it rather than duplicate the query, or
        # the two will drift the way `jobs` schema definitions once did.
        i = rt.index("def update_repair_outcomes():")
        self.assertIn("update_repair_outcomes_on(conn)", rt[i:i + 400])


class TestFeedbackModeration(unittest.TestCase):
    def test_manage_feedback_endpoint_is_admin_gated(self):
        i = DASH.index('elif path == "/api/admin/manage-feedback":')
        self.assertIn("require_admin_auth", DASH[i:i + 600])

    def test_supports_update_and_delete(self):
        i = DASH.index('elif path == "/api/admin/manage-feedback":')
        block = DASH[i:i + 1600]
        self.assertIn('"update"', block)
        self.assertIn('"delete"', block)
        self.assertIn("DELETE FROM feedback_ideas", block)


class TestAdminLogout(unittest.TestCase):
    def test_a_logout_control_exists(self):
        self.assertIn('id="adminLogout"', DASH)

    def test_it_clears_a_real_session_rather_than_trying_to_trick_the_browser(self):
        """This assertion is the inverse of what it used to be, and the old one was
        wrong — it pinned a technique that does not work as though it were the design.

        The predecessor required the logout button to navigate to
        `https://logout:<ts>@host/admin`, the standard trick for making a browser discard
        a cached HTTP Basic credential. Browsers stopped honouring it: Chrome strips the
        userinfo component from top-level navigations (59+), so the URL is rewritten to
        plain /admin, the cached credential rides along, and "Log out" lands the admin
        back on the console still signed in. Reported exactly that way from production,
        with this test green the whole time.

        The real fix is that /admin no longer sends a `WWW-Authenticate` challenge at
        all — that header is both what raises the native password box and what teaches
        the browser to cache the credential — and uses a revocable signed cookie
        instead. See test_admin_session_and_suspension.py for the session mechanics.
        """
        block = DASH[DASH.index('getElementById("adminLogout")'):][:600]
        self.assertIn("/admin/logout", block)
        self.assertNotIn("logout:", block,
                         "the userinfo-credential trick is back; it does not work")


class TestConsoleViewsAndTicketPane(unittest.TestCase):
    def test_views_nav_and_hide_ticket_control_exist(self):
        html = DASH[DASH.index('ADMIN_PORTAL_HTML = """'):]
        self.assertIn('<nav class="views"', html)
        for view in ("overview", "ingestion", "users", "support", "growth", "integrations"):
            self.assertIn('href="#%s"' % view, html)
        self.assertIn('window.addEventListener("hashchange", showView)', html)
        # Panels carry the id and view the nav and maybeLoad() key on.
        self.assertIn('data-view="', html)
        # An expanded ticket can be collapsed again.
        self.assertIn('id="ticketHide"', html)
        self.assertIn('if (t.id === "ticketHide") closeTicket();', html)


if __name__ == "__main__":
    unittest.main()
