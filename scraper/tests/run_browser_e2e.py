#!/usr/bin/env python3
"""Unified Browser E2E Test Runner for Employed by Guaq AI (scraper/).

Orchestrates execution of the Playwright browser E2E test scripts,
providing aggregated reporting, per-suite timing, and fail-fast controls.

Usage:
    python tests/run_browser_e2e.py               # run all browser E2E suites
    python tests/run_browser_e2e.py -f            # fail fast on first failure
    python tests/run_browser_e2e.py <pattern>     # run specific suite matching pattern
    python tests/run_browser_e2e.py --list        # list all available browser suites
"""
import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)

BROWSER_SUITES = [
    "test_ui_filters_e2e.py",
    "test_full_ui_e2e.py",
    "test_apply_liveness_ui_e2e.py",
    "test_mobile_layout_e2e.py",
    "test_intel_workspace_e2e.py",
    "test_intel_personas_e2e.py",
    "test_intel_responsive_e2e.py",
    "test_employer_workspace_e2e.py",
    "test_hero_video_fullscreen.py",
    "test_dark_mode_contrast.py",
    "test_tier_cta_responsive.py",
    "test_tier_cta_click.py",
    "test_source_filter_ui.py",
    "test_a11y_keyboard_e2e.py",
    "test_detail_pane_e2e.py",
    "test_resume_reimport_confirmation_e2e.py",
    "test_onboarding_filter_ui_e2e.py",
    "test_onboarding_followups_e2e.py",
    "test_hamburger_overlap_e2e.py",
    "test_lang_bar_e2e.py",
    "test_feed_views_e2e.py",
    # Every page x 4 widths x light/dark: contrast, overflow, overlap, tap targets, menus.
    "test_site_qa_e2e.py",
    "test_analytics_bus_e2e.py",
    # First-visit budgets: cache contract, p95 under a crowd, LCP/CLS/TBT on a slow phone.
    "test_perf_budget_e2e.py",
    # Type and hierarchy rules, and click budgets to the key actions, at phone and desktop widths.
    "test_ux_rules_e2e.py",
]

# Suites that need longer than the default. The site sweep starts its own server (about a
# minute with the DB) and then audits ~30 pages in 4 parallel viewports.
SUITE_TIMEOUT = {"test_site_qa_e2e.py": 600, "test_perf_budget_e2e.py": 420}


def main():
    parser = argparse.ArgumentParser(description="Run Playwright browser E2E test suites")
    parser.add_argument("-f", "--failfast", action="store_true", help="Stop on first failed suite")
    parser.add_argument("--list", action="store_true", help="List all browser suites and exit")
    parser.add_argument("filter", nargs="?", default="", help="Optional substring to filter suites")
    args = parser.parse_args()

    suites = [s for s in BROWSER_SUITES if args.filter.lower() in s.lower()]

    if args.list:
        print(f"Available browser E2E suites ({len(suites)}):")
        for s in suites:
            print(f"  {s}")
        sys.exit(0)

    if not suites:
        print(f"No browser suites matched filter: '{args.filter}'", file=sys.stderr)
        sys.exit(1)

    print(f"Running {len(suites)} Playwright browser E2E suites...")
    passed = 0
    failed = []
    t_start = time.time()

    for i, suite in enumerate(suites, 1):
        script_path = os.path.join(HERE, suite)
        if not os.path.exists(script_path):
            print(f"[{i}/{len(suites)}] MISSING: {suite}", file=sys.stderr)
            failed.append((suite, "file not found"))
            if args.failfast:
                break
            continue

        print(f"[{i}/{len(suites)}] Running {suite}...", flush=True)
        t0 = time.time()
        res = subprocess.run(
            [sys.executable, script_path],
            cwd=SCRAPER_DIR,
            capture_output=True,
            text=True,
            timeout=SUITE_TIMEOUT.get(suite, 180),
        )
        elapsed = time.time() - t0

        if res.returncode == 0:
            passed += 1
            print(f"  -> PASS ({elapsed:.1f}s)")
        else:
            failed.append((suite, res.stderr or res.stdout))
            print(f"  -> FAIL ({elapsed:.1f}s)")
            print(f"--- Output for {suite} ---")
            print(res.stdout[-1500:])
            if res.stderr:
                print(res.stderr[-1000:])
            print("--------------------------")
            if args.failfast:
                break

    total_time = time.time() - t_start
    print(f"\nBrowser E2E finished in {total_time:.1f}s | Passed: {passed}/{len(suites)} | Failed: {len(failed)}")

    if failed:
        print("Failed suites:")
        for name, _ in failed:
            print(f"  - {name}")
        sys.exit(1)


if __name__ == "__main__":
    main()
