#!/usr/bin/env python3
"""Unified Integration & API Test Runner for Employed by Guaq AI (scraper/).

Discovers and executes all DB-backed and server-spawning integration suites
against the initialized PostgreSQL schema.

Usage:
    python tests/run_integration_tests.py               # run all integration suites
    python tests/run_integration_tests.py -v            # verbose output
    python tests/run_integration_tests.py -f            # fail fast on first failure
    python tests/run_integration_tests.py <filter>      # filter by test module name
    python tests/run_integration_tests.py --list        # list all covered modules
"""
import argparse
import os
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)
if SCRAPER_DIR not in sys.path:
    sys.path.insert(0, SCRAPER_DIR)

# Standard unittest integration modules (run within this test process or spawning child server)
INTEGRATION_MODULES = [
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
    "test_phase0_storage_e2e",
    "test_manual_ingest",
    "test_source_windows",
    "test_source_pressure",
    "test_remote_unreachable",
    "test_resume_import_e2e",
    "test_resume_import_formats_e2e",
    "test_static_assets_e2e",
    "test_blog_routes_e2e",
    "test_support_tickets_e2e",
    "test_referral_e2e",
    "test_user_notices",
    "test_remote_mcp_and_oauth_e2e",
    "test_feed_integrity_e2e",
    "test_private_markets_db",
    "test_live_query_parity",
    "test_pages_answer_from_memory_e2e",
    "test_corpus_archive",
    "test_jd_versions",
    "test_demo_links",
    "test_schema_locks",
    "test_board_seen",
    "test_one_role_one_row",
    "test_shift_db",
    "test_migrate",
    "test_index_built_once",
    "test_retention_closed_roles",
    "test_digest_webhook_locks",
    "test_report_roles_and_feedback",
    "test_gov_briefs_db",
    "test_official_stats_db",
    "test_employer_pilot",
    "test_evidence_share",
    "test_company_alerts",
    "test_read_pool",
]


def main():
    # Two suites make and drop their own schema and are skipped without this variable. Set here and not on import: the
    # unit-test line reads INTEGRATION_MODULES, and has no database.
    if os.environ.get("DATABASE_URL"):
        os.environ.setdefault("EMPLOYER_PILOT_TEST_DSN", os.environ["DATABASE_URL"])
    parser = argparse.ArgumentParser(description="Run DB & API integration test suites")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose test output")
    parser.add_argument("-f", "--failfast", action="store_true", help="Stop on first error/failure")
    parser.add_argument("--list", action="store_true", help="List covered integration test modules and exit")
    parser.add_argument("filter", nargs="?", default="", help="Optional substring to filter module names")
    args = parser.parse_args()

    modules = [m for m in INTEGRATION_MODULES if args.filter.lower() in m.lower()]

    if args.list:
        print(f"Discovered {len(modules)} integration test modules:")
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
        print(f"Error loading {len(load_errors)} integration modules:", file=sys.stderr)
        for mod, err in load_errors:
            print(f"  {mod}: {err}", file=sys.stderr)
        sys.exit(1)

    print(f"Running integration suite: {suite.countTestCases()} tests across {len(modules)} modules...")
    t0 = time.time()
    runner = unittest.TextTestRunner(
        verbosity=2 if args.verbose else 1,
        failfast=args.failfast,
    )
    result = runner.run(suite)
    elapsed = time.time() - t0

    print(
        f"\nIntegration tests finished in {elapsed:.2f}s | "
        f"Ran: {result.testsRun} | Failures: {len(result.failures)} | Errors: {len(result.errors)}"
    )

    if not result.wasSuccessful():
        sys.exit(1)


if __name__ == "__main__":
    main()
