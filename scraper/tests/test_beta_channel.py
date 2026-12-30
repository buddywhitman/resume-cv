"""The beta channel (docs/deployment/beta.md): never indexed, visibly not production, and its
database clone is an allowlist of public tables.

A beta that leaks real accounts or can send real mail is worse than no beta, so these pin the
three things that make it safe: what the process says about itself, what the clone copies, and
what the compose file passes in.
"""
import importlib
import os
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("SKIP_DB_POOL", "1")

# Tables that hold a person's data or a live credential. None may be copied into beta.
PRIVATE = {
    "users", "user_preferences", "user_preference_audit", "user_job_applications", "user_notices",
    "subscriptions", "dodo_subscription_status", "api_keys", "api_usage", "api_trial_usage",
    "referrals", "referral_rewards", "referral_payout_details", "email_deliveries",
    "email_suppressions", "email_unsubscribes", "email_alert_state", "digest_sends",
    "reminder_sends", "campaign_sends", "support_tickets", "support_ticket_replies",
    "device_profiles", "risk_events", "risk_ip_log", "risk_denylist", "active_sessions",
    "admin_users", "organizations", "organization_members", "tracked_companies",
    "notification_prefs", "intel_user_settings", "reported_feedback", "reported_roles",
    "feedback_ideas", "feedback_votes", "webhook_events", "apply_events",
    "company_alert_notifications", "company_alert_sync_state", "role_alert_state",
    "intel_alert_sent", "onboarding_option_clicks", "feed_daily",
}


def _load(channel):
    if channel is None:
        os.environ.pop("APP_CHANNEL", None)
    else:
        os.environ["APP_CHANNEL"] = channel
    sys.modules.pop("dashboard", None)
    return importlib.import_module("dashboard")


class BetaMarker(unittest.TestCase):
    def tearDown(self):
        os.environ.pop("APP_CHANNEL", None)
        sys.modules.pop("dashboard", None)

    def test_production_is_the_default(self):
        d = _load(None)
        self.assertFalse(d.IS_BETA)

    def test_beta_is_recognised_case_insensitively(self):
        self.assertTrue(_load("Beta").IS_BETA)

    def test_anything_else_is_production(self):
        self.assertFalse(_load("staging").IS_BETA)

    def test_badge_names_the_channel(self):
        d = _load("beta")
        self.assertIn("BETA", d._BETA_BADGE)
        self.assertIn("not production", d._BETA_BADGE)


class CloneAllowlist(unittest.TestCase):
    def setUp(self):
        text = (HERE / "scripts/beta/refresh_clone.sh").read_text()
        m = re.search(r'^DATA_TABLES="([^"]+)"', text, re.M)
        self.assertIsNotNone(m, "refresh_clone.sh must declare DATA_TABLES")
        self.tables = set(m.group(1).split())
        self.script = text

    def test_no_private_table_is_copied(self):
        self.assertEqual(self.tables & PRIVATE, set())

    def test_the_job_index_is_copied(self):
        self.assertTrue({"company_daily", "target_health"} <= self.tables)

    def test_beta_gets_a_part_of_the_roles_and_nothing_else_by_copy(self):
        # Its container has 384 MB: all 806,000 roles put it in swap (29 Dec 2026).
        self.assertRegex(self.script, r'SAMPLE="\$\{BETA_SAMPLE:-10\}"')
        copied = set(re.findall(r"copy public\.(\w+)", self.script))
        self.assertEqual(copied, {"jobs", "job_descriptions", "job_liveness"})
        self.assertEqual(copied & (self.tables | PRIVATE), set())

    def test_data_is_dumped_only_for_the_allowlist(self):
        # The one dump without --schema-only must name its tables with -t.
        self.assertIn("--schema-only", self.script)
        self.assertRegex(self.script, r"--data-only[^\n]*\$TARGS")

    def test_it_cannot_overwrite_production(self):
        self.assertIn('"$DST_DB" != "job_alerts_beta"', self.script)
        self.assertIn('"$DST_DB" = "$SRC_DB"', self.script)


class ComposeIsolation(unittest.TestCase):
    def setUp(self):
        self.text = (HERE / "deployment/docker-compose.beta.yml").read_text()
        self.live = re.compile(
            r"(DODO_API_KEY|DODO_WEBHOOK_KEY|RESEND_API_KEY|TELEGRAM_BOT_TOKEN|CLERK_SECRET_KEY|"
            r"R2_SECRET_ACCESS_KEY|CLERK_WEBHOOK_SIGNING_SECRET)=")

    def test_no_live_key_is_passed_in(self):
        self.assertIsNone(self.live.search(self.text))

    def test_it_marks_itself_beta_and_uses_test_payments(self):
        self.assertIn("APP_CHANNEL=beta", self.text)
        self.assertIn("DODO_ENVIRONMENT=test_mode", self.text)

    def test_it_does_not_reuse_production_names_or_port(self):
        self.assertIn("container_name: job-scraper-beta", self.text)
        self.assertIn("8051", self.text)
        self.assertNotIn("container_name: job-scraper-dashboard", self.text)

    def test_env_builder_takes_only_the_database_login(self):
        sh = (HERE / "scripts/beta/make_env.sh").read_text()
        self.assertIn("job_alerts_beta", sh)
        for key in ("DODO_", "RESEND_", "TELEGRAM_", "CLERK_SECRET"):
            self.assertNotRegex(sh, rf"^echo \"{key}", msg=key)


if __name__ == "__main__":
    unittest.main()


class TestCloneNeedsNoHostClient(unittest.TestCase):
    """The edge host has no PostgreSQL client: the first beta deploy failed on `pg_dump`."""

    def test_clone_runs_every_pg_tool_through_the_wrapper(self):
        import re
        text = (HERE / "scripts/beta/refresh_clone.sh").read_text()
        for line in text.splitlines():
            code = line.split("#", 1)[0]
            code = re.sub(r"command -v \S+", "", code)   # a PATH lookup runs nothing
            if re.search(r"(^|[\s;|&(])(pg_dump|pg_restore|psql)\s", code):
                self.assertIn("pgtool", code, line)

    def test_fresh_database_drops_public_before_restore(self):
        text = (HERE / "scripts/beta/refresh_clone.sh").read_text()
        self.assertLess(text.index("DROP SCHEMA public CASCADE"), text.index("pgtool pg_restore"))

    def test_client_major_follows_the_server(self):
        # pg_dump 17 against a 16 server wrote SET transaction_timeout, which the restore rejected.
        text = (HERE / "scripts/beta/refresh_clone.sh").read_text()
        self.assertIn("server_version_num", text)
        self.assertIn('postgres:${SRV_MAJOR}-alpine', text)
        self.assertLess(text.index("server_version_num"), text.index("pgtool pg_dump"))

    def test_extensions_are_recreated_before_the_schema_restore(self):
        # DROP SCHEMA public CASCADE removed pg_trgm, and a -n public dump never recreates it.
        text = (HERE / "scripts/beta/refresh_clone.sh").read_text()
        restore = text.index("pgtool pg_restore --exit-on-error")
        self.assertLess(text.index("FROM pg_extension"), restore)
        self.assertLess(text.index("CREATE EXTENSION IF NOT EXISTS"), restore)
        self.assertIn('-L "$WORK/schema.list"', text)

    def test_if_missing_means_no_complete_clone(self):
        # The first deploy created job_alerts_beta, died in pg_restore, and every later
        # --if-missing run skipped the half-built database because it existed.
        text = (HERE / "scripts/beta/refresh_clone.sh").read_text()
        self.assertIn("shobj_description", text)
        self.assertNotIn("SELECT 1 FROM pg_database WHERE datname", text)
        # The stamp is the last database write, after both restores.
        self.assertLess(text.rindex("pgtool pg_restore"), text.index("COMMENT ON DATABASE"))

    def test_beta_container_writes_no_root_owned_bytecode(self):
        compose = (HERE / "deployment/docker-compose.beta.yml").read_text()
        self.assertIn("PYTHONDONTWRITEBYTECODE=1", compose)
        wf = (HERE.parent / ".github/workflows/scraper-ci.yml").read_text()
        self.assertIn("--entrypoint rm", wf)

    def test_deploy_does_not_call_host_psql(self):
        wf = (HERE.parent / ".github/workflows/scraper-ci.yml").read_text()
        self.assertIn("refresh_clone.sh --if-missing", wf)
        self.assertNotIn("if ! psql", wf)
