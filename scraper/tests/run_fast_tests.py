#!/usr/bin/env python3
"""Unified Fast Unit Test Runner for Employed by Guaq AI (scraper/).

Discovers and executes all fast unit tests (pure-function, regex, taxonomy,
scoring, mock-based API tests) in a single optimized pass without requiring
a running PostgreSQL instance or spinning up HTTP servers.

Usage:
    python tests/run_fast_tests.py               # run all unit tests
    python tests/run_fast_tests.py -v            # verbose output
    python tests/run_fast_tests.py -f            # fail fast on first failure
    python tests/run_fast_tests.py <filter>      # filter by test module name
    python tests/run_fast_tests.py --list        # list all covered unit modules
"""
import argparse
import os
import sys
import time
import unittest

# Ensure repo root and scraper/ are on sys.path
HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)
if SCRAPER_DIR not in sys.path:
    sys.path.insert(0, SCRAPER_DIR)

# Ensure unit tests do not block on external PostgreSQL or services
os.environ["SKIP_DB_POOL"] = "1"
os.environ["TESTING"] = "1"

# Suites excluded from fast unit pass:
# 1. Playwright browser E2E suites (run via tests/run_browser_e2e.py)
# 2. Server/DB integration suites (run via CI API-level E2E step)
# 3. Live production audit suites (run manually or against production)
EXCLUDED_FROM_FAST_UNIT = {
    # Playwright browser E2E suites
    "test_a11y_keyboard_e2e",
    "test_analytics_bus_e2e",
    "test_ux_rules_e2e",
    "test_dark_mode_contrast",
    "test_detail_pane_e2e",
    "test_employer_workspace_e2e",
    "test_full_ui_e2e",
    "test_hamburger_overlap_e2e",
    "test_hero_video_fullscreen",
    "test_intel_workspace_e2e",
    "test_evidence_drawer_e2e",
    "test_university_workspace_e2e",
    "test_intel_privacy_e2e",
    "test_intel_screen_e2e",
    "test_intel_brief_e2e",
    "test_intel_name_e2e",
    "test_mobile_layout_e2e",
    "test_onboarding_filter_ui_e2e",
    "test_onboarding_followups_e2e",
    "test_resume_reimport_confirmation_e2e",
    "test_source_filter_ui",
    "test_tier_cta_responsive",
    "test_ui_filters_e2e",
    "test_routing_e2e",

    # DB & server-spawning integration suites (need DB schema / server port)
    "test_phase0_storage_e2e",
    "test_blog_routes_e2e",
    "test_multi_domain_ingestion",
    "test_e2e_all_personas",
    "test_auth_security",
    "test_seat_roles",
    "test_panel_reads",
    "test_read_ledger",
    "test_one_change",
    "test_dataset_vintages",
    "test_market_series_store",
    "test_market_brief",
    "test_market_name",
    "test_risk_gate_e2e",
    "test_admin_issue_api_key",
    "test_admin_session_and_suspension",
    "test_application_tracking_e2e",
    "test_feedback_votes",
    "test_record_target_health_drift",
    "test_campus_report_db",
    "test_edu_employers_db",
    "test_edu_shared_db",
    "test_lifecycle_mail_db",
    "test_hub_alerts_db",
    "test_source_windows",
    "test_remote_unreachable",
    "test_resume_import_e2e",
    "test_resume_import_formats_e2e",
    "test_static_assets_e2e",
    "test_support_tickets_e2e",
    "test_referral_e2e",
    "test_user_notices",
    "test_remote_mcp_and_oauth_e2e",
    "test_mcp_connector_routes",
    "test_comprehensive_e2e",
    "test_feed_integrity_e2e",
    "test_report_roles_and_feedback",

    # Live production persona audit (needs production database/URL)
    "test_persona_feeds_e2e",
    "test_persona_coverage_matrix_e2e",
}


def discover_unit_modules(name_filter=None):
    """Returns sorted list of test module names for the unit suite."""
    modules = []
    for fname in os.listdir(HERE):
        if not fname.startswith("test_") or not fname.endswith(".py"):
            continue
        mod_name = fname[:-3]
        if mod_name in EXCLUDED_FROM_FAST_UNIT:
            continue
        if name_filter and name_filter.lower() not in mod_name.lower():
            continue
        modules.append(mod_name)
    return sorted(modules)


def main():
    parser = argparse.ArgumentParser(description="Run fast unit test suite")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose test output")
    parser.add_argument("-f", "--failfast", action="store_true", help="Stop on first error/failure")
    parser.add_argument("--list", action="store_true", help="List covered unit test modules and exit")
    parser.add_argument("filter", nargs="?", default="", help="Optional substring to filter module names")
    args = parser.parse_args()

    modules = discover_unit_modules(args.filter)

    if args.list:
        print(f"Discovered {len(modules)} unit test modules:")
        for m in modules:
            print(f"  tests.{m}")
        sys.exit(0)

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    load_errors = []

    for mod in modules:
        try:
            suite.addTests(loader.loadTestsFromName(f"tests.{mod}"))
        except Exception as e:
            load_errors.append((mod, str(e)))

    if load_errors:
        print(f"Error loading {len(load_errors)} test modules:", file=sys.stderr)
        for mod, err in load_errors:
            print(f"  {mod}: {err}", file=sys.stderr)
        sys.exit(1)

    print(f"Running fast unit suite: {suite.countTestCases()} tests across {len(modules)} modules...")
    t0 = time.time()
    runner = unittest.TextTestRunner(
        verbosity=2 if args.verbose else 1,
        failfast=args.failfast,
    )
    result = runner.run(suite)
    elapsed = time.time() - t0

    print(
        f"\nUnit tests finished in {elapsed:.2f}s | "
        f"Ran: {result.testsRun} | Failures: {len(result.failures)} | Errors: {len(result.errors)}"
    )

    if not result.wasSuccessful():
        sys.exit(1)


if __name__ == "__main__":
    main()
