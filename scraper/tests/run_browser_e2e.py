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
    "test_blog_ui_e2e.py",
    "test_full_ui_e2e.py",
    "test_apply_liveness_ui_e2e.py",
    "test_mobile_layout_e2e.py",
    "test_intel_workspace_e2e.py",
    "test_intel_privacy_e2e.py",
    "test_intel_screen_e2e.py",
    "test_intel_brief_e2e.py",
    "test_intel_name_e2e.py",
    "test_intel_personas_e2e.py",
    "test_intel_responsive_e2e.py",
    # The number clicked is the number of postings shown; Back and Esc return to the same place.
    "test_evidence_drawer_e2e.py",
    # The placement list saves and moves; the Board of Studies note is one page.
    "test_university_workspace_e2e.py",
    # Two seats of one university: shared programmes, clashes, proposals, departments.
    "test_edu_shared_e2e.py",
    "test_demo_workspace_e2e.py",
    "test_gov_workspace_e2e.py",
    "test_private_markets_e2e.py",
    "test_employer_workspace_e2e.py",
    "test_hero_video_fullscreen.py",
    "test_dark_mode_contrast.py",
    "test_tier_cta_responsive.py",
    "test_tier_cta_click.py",
    "test_source_filter_ui.py",
    # A swipe up opens the employer page, or says so and charges nothing.
    "test_apply_swipe_e2e.py",
    # The public map is the whole window on every screen; the words come after a scroll.
    "test_public_map_e2e.py",
    # The ops console: links checked, a message read, a batch undone.
    "test_add_by_hand_e2e.py",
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

# Suites that guard one area and once ran on every full-ci pull request whatever it changed:
# the intel workspace alone was 2.5 of the 9 minutes. On a pull request (--changed-from the base)
# such a suite runs only when the change touches its area: a path that matches `paths`, a changed
# line (added or removed) that matches `diff`, or the suite file itself. Everything else, and every
# suite on a push to main (the deploy gate) or a local run, runs as before. A suite NOT listed here
# is core and always runs; add one here only with the area it guards.
SCOPED = {
    "test_intel_workspace_e2e.py": {"paths": r"^scraper/(intel|labour_market|lm_|signals|hiring_signals|entities|organizations|audience_access|b2b_pages)",
                                    "diff": r"intel|\bia[A-Z]\w*\(|\blm\(|view=intel|data-ia"},
    "test_intel_personas_e2e.py": {"paths": r"^scraper/(intel|labour_market|lm_|audience_access|organizations)",
                                   "diff": r"intel|\bia[A-Z]\w*\(|\blm\(|persona|data-ia"},
    "test_intel_responsive_e2e.py": {"paths": r"^scraper/(intel|labour_market|lm_|b2b_pages)",
                                     "diff": r"intel|\bia[A-Z]\w*\(|data-ia|@media"},
    "test_evidence_drawer_e2e.py": {"paths": r"^scraper/(labour_market|lm_)",
                                    "diff": r"\biaEv\w*\(|\biaLayer\(|\biaHash\w*\(|\biaTable\(|ia-ev"},
    "test_university_workspace_e2e.py": {"paths": r"^scraper/(labour_market|lm_|edu_employers|intel\.py|programmes)",
                                         "diff": r"\bedu[A-Z]\w*\(|edu_\w+|api/edu/"},
    "test_edu_shared_e2e.py": {"paths": r"^scraper/(edu_shared|organizations|intel\.py)", "diff": r"\bedu[A-Z]\w*\(|eduOrg|api/edu/"},
    "test_add_by_hand_e2e.py": {"paths": r"^scraper/(manual_ingest|targets_edit|liveness)", "diff": r"byhand|admin/ingest|add(?:Review|Boards|History)"},
    "test_demo_workspace_e2e.py": {"paths": r"^scraper/(demo_links|dashboard|audience_access)", "diff": r"demo|_Lane|authFetch"},
    "test_gov_workspace_e2e.py": {"paths": r"^scraper/(intel|labour_market|state_regions|briefs)", "diff": r"gov_|iaRegion|IA_FKEYS|iaHash"},
    "test_private_markets_e2e.py": {"paths": r"^scraper/(intel|labour_market|lm_|company_events|hiring_signals)",
                                    "diff": r"\bia[A-Z]\w*\(|\blm\(|vc_|\.ia-"},
    "test_employer_workspace_e2e.py": {"paths": r"^scraper/(employer_|organizations|clerk_orgs)", "diff": r"employer"},
    "test_hero_video_fullscreen.py": {"paths": r"^scraper/assets/hero", "diff": r"hero|[Ff]ullscreen"},
    "test_lang_bar_e2e.py": {"paths": r"i18n|translat", "diff": r"langYes|langNo|maybeSuggestLang|lang-bar|langBar"},
    "test_tier_cta_responsive.py": {"paths": r"^scraper/dodo_payments", "diff": r"tierCta|tier-cta|shPay"},
    "test_tier_cta_click.py": {"paths": r"^scraper/dodo_payments", "diff": r"tierCta|tier-cta|shPay"},
}


def changed_since(base: str):
    """(paths, changed lines) between `base` and HEAD, or None when git cannot tell (then
    everything runs)."""
    repo = os.path.dirname(SCRAPER_DIR)
    try:
        names = subprocess.run(["git", "diff", "--name-only", base, "HEAD"], cwd=repo,
                               capture_output=True, text=True, check=True).stdout.split()
        diff = subprocess.run(["git", "diff", "-U0", base, "HEAD", "--", "scraper/"], cwd=repo,
                              capture_output=True, text=True, check=True).stdout
    except (subprocess.CalledProcessError, OSError):
        return None
    lines = "\n".join(ln[1:] for ln in diff.splitlines()
                      if ln[:1] in "+-" and not ln.startswith(("+++", "---")))
    return names, lines


def in_scope(suite: str, changed) -> bool:
    import re
    sc = SCOPED.get(suite)
    if sc is None or changed is None:
        return True
    names, lines = changed
    if any(n.endswith("tests/" + suite) for n in names):
        return True
    if any(re.search(sc["paths"], n) for n in names):
        return True
    return bool(sc.get("diff") and re.search(sc["diff"], lines))


# Suites that need longer than the default. The site sweep starts its own server (about a
# minute with the DB) and then audits ~30 pages in 4 parallel viewports.
SUITE_TIMEOUT = {"test_site_qa_e2e.py": 600, "test_perf_budget_e2e.py": 420}

# Seconds each slow suite takes on a hosted runner (CI, 25 Dec 2026), used to balance --shard.
# A suite not listed counts as DEFAULT_WEIGHT; the figures only need to be roughly right.
WEIGHT = {"test_intel_responsive_e2e.py": 95, "test_onboarding_filter_ui_e2e.py": 47, "test_ux_rules_e2e.py": 47,
          "test_site_qa_e2e.py": 44, "test_employer_workspace_e2e.py": 32, "test_intel_personas_e2e.py": 30,
          "test_perf_budget_e2e.py": 29, "test_intel_privacy_e2e.py": 24, "test_onboarding_followups_e2e.py": 19,
          "test_mobile_layout_e2e.py": 18, "test_ui_filters_e2e.py": 16, "test_full_ui_e2e.py": 15}
DEFAULT_WEIGHT = 8


def shard_of(suites, index: int, count: int):
    """The suites shard `index` (1-based) of `count` runs: longest first onto the lightest shard, so
    every suite runs exactly once across the shards and they finish close together."""
    load, mine = [0] * count, set()
    for suite in sorted(suites, key=lambda s: (-WEIGHT.get(s, DEFAULT_WEIGHT), s)):
        k = min(range(count), key=lambda i: (load[i], i))
        load[k] += WEIGHT.get(suite, DEFAULT_WEIGHT)
        if k == index - 1:
            mine.add(suite)
    return [s for s in suites if s in mine]


def main():
    parser = argparse.ArgumentParser(description="Run Playwright browser E2E test suites")
    parser.add_argument("-f", "--failfast", action="store_true", help="Stop on first failed suite")
    parser.add_argument("--changed-from", metavar="REF",
                        help="Run scoped suites (SCOPED) only when the change since REF touches their area")
    parser.add_argument("--shard", metavar="I/N", help="Run only shard I of N (CI runs them side by side)")
    parser.add_argument("--list", action="store_true", help="List all browser suites and exit")
    parser.add_argument("filter", nargs="?", default="", help="Optional substring to filter suites")
    args = parser.parse_args()

    suites = [s for s in BROWSER_SUITES if args.filter.lower() in s.lower()]

    if args.list:
        print(f"Available browser E2E suites ({len(suites)}):")
        for s in suites:
            print(f"  {s}")
        sys.exit(0)

    if args.changed_from:
        changed = changed_since(args.changed_from)
        skipped = [s for s in suites if not in_scope(s, changed)]
        suites = [s for s in suites if s not in skipped]
        if skipped:
            print(f"Out of scope for this change, not run (they run on the push to main): {', '.join(skipped)}")

    if args.shard:
        index, count = (int(x) for x in args.shard.split("/"))
        if not 1 <= index <= count:
            parser.error("--shard is I/N with 1 <= I <= N")
        suites = shard_of(suites, index, count)
        if not suites:                        # fewer suites in scope than shards
            print("Nothing for this shard.")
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
            # The first traceback is the cause and later ones are what it knocked over, so both ends are shown.
            for text in (res.stdout, res.stderr or ""):
                first = max(0, text.find("Traceback (most recent call last)"))
                print(text[first:first + 4000] if first < len(text) - 4000 else "", text[-4000:], sep="\n")
            print("Warnings:", *[x for x in (res.stderr or "").splitlines() if "[WARNING]" in x or "[ERROR]" in x][-25:], sep="\n")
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
