"""retire_unconfirmed_rows.classify: the policy for rows no scan can confirm."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "maintenance"))

import retire_unconfirmed_rows as R  # noqa: E402

KNOWN = {"live-co", "broken-co"}


def row(**kw):
    base = {"target_id": "live-co", "unconfirmed_days": 30.0, "health": "ok",
            "live_state": None, "live_age_days": None}
    base.update(kw)
    return base


class TestClassify(unittest.TestCase):
    def test_orphan_after_threshold(self):
        self.assertEqual(R.classify(row(target_id="gone", unconfirmed_days=15), KNOWN, 14, 21), "orphan")
        self.assertIsNone(R.classify(row(target_id="gone", unconfirmed_days=10), KNOWN, 14, 21))

    def test_orphan_split_by_whether_a_current_target_covers_the_employer(self):
        # A renamed Workday tenant: the employer is still read under its new id.
        r = row(target_id="acme-acmecareers", company="Acme  Corp", unconfirmed_days=20)
        self.assertEqual(R.classify(r, KNOWN, 14, 21, covered={"acme corp"}), "orphan")
        self.assertEqual(R.classify(r, KNOWN, 14, 21, covered={"other co"}), "orphan_uncovered")
        self.assertEqual(R.classify(r, KNOWN, 14, 21), "orphan")  # covered not computed
        self.assertIsNone(R.classify(row(target_id="gone", company="Acme Corp", unconfirmed_days=5),
                                     KNOWN, 14, 21, covered=set()))

    def test_orphan_with_a_confirmed_twin_is_a_duplicate(self):
        r = row(target_id="acme-acmecareers", company="Acme Corp", title="Data Engineer",
                location="Pune, India", unconfirmed_days=20)
        twins = {R.twin_key("ACME corp", " data  engineer", "pune, india")}
        self.assertEqual(R.classify(r, KNOWN, 14, 21, {"acme corp"}, twins), "orphan_duplicate")
        # same title elsewhere is not a twin: the posting may be a different opening
        other = {R.twin_key("Acme Corp", "Data Engineer", "Austin, TX")}
        self.assertEqual(R.classify(r, KNOWN, 14, 21, {"acme corp"}, other), "orphan")
        # a twin never rescues a non-orphan or a too-young orphan
        self.assertIsNone(R.classify({**r, "unconfirmed_days": 5}, KNOWN, 14, 21, set(), twins))
        live = row(company="Acme Corp", title="Data Engineer", location="Pune, India")
        self.assertIsNone(R.classify(live, KNOWN, 14, 21, set(), twins))

    def test_twins_must_be_at_least_as_many_as_orphans(self):
        from collections import Counter
        mk = lambda i, title: row(target_id="old", company="Acme", title=title, location="Pune",
                                  unconfirmed_days=20, id=i)
        dups = [mk(1, "Analyst"), mk(2, "Analyst"), mk(3, "Analyst"), mk(4, "Engineer")]
        twins = Counter({R.twin_key("Acme", "Analyst", "Pune"): 1,
                         R.twin_key("Acme", "Engineer", "Pune"): 2})
        kept, demoted = R.cap_duplicates(dups, twins)
        self.assertEqual(sorted(r["id"] for r in kept), [4])
        self.assertEqual(sorted(r["id"] for r in demoted), [1, 2, 3])
        twins[R.twin_key("Acme", "Analyst", "Pune")] = 3
        kept, demoted = R.cap_duplicates(dups, twins)
        self.assertEqual((len(kept), len(demoted)), (4, 0))

    def test_company_key_folds_case_and_spacing(self):
        self.assertEqual(R.company_key("  ACME\tCorp "), "acme corp")
        self.assertEqual(R.company_key(None), "")

    def test_default_apply_retires_duplicate_orphans_only(self):
        import contextlib, io
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            R.main(["--help"])
        src = Path(R.__file__).read_text()
        self.assertIn('ap.add_argument("--categories", default="orphan_duplicate",', src)

    def test_healthy_target_is_left_to_the_board_diff(self):
        self.assertIsNone(R.classify(row(health="ok", unconfirmed_days=90), KNOWN, 14, 21))

    def test_failing_target_needs_the_longer_wait(self):
        for h in ("error", "timeout", "empty", "degraded", None):
            self.assertEqual(R.classify(row(target_id="broken-co", health=h, unconfirmed_days=22), KNOWN, 14, 21),
                             "failing", h)
            self.assertIsNone(R.classify(row(target_id="broken-co", health=h, unconfirmed_days=15), KNOWN, 14, 21), h)

    def test_recently_verified_open_is_never_touched(self):
        r = row(target_id="gone", unconfirmed_days=60, live_state="open", live_age_days=3)
        self.assertIsNone(R.classify(r, KNOWN, 14, 21))
        r["live_age_days"] = 40                               # an old verification no longer protects
        self.assertEqual(R.classify(r, KNOWN, 14, 21), "orphan")

    def test_closed_or_suspect_state_does_not_protect(self):
        r = row(target_id="gone", unconfirmed_days=60, live_state="suspect", live_age_days=1)
        self.assertEqual(R.classify(r, KNOWN, 14, 21), "orphan")


class TestPipedIntoTheWorker(unittest.TestCase):
    def test_stdin_file_name_falls_back_to_the_worker_app_dir(self):
        """The workflow pipes the file into `python -` inside the worker, where Python 3.10
        sets __file__ to "<stdin>". Path("<stdin>").resolve().parents[2] raised IndexError and
        the dry run never started (run 48014849226)."""
        self.assertEqual(R.app_dir("<stdin>"), Path("/app"))
        self.assertEqual(R.app_dir(None), Path("/app"))
        self.assertEqual(R.app_dir(R.__file__), Path(R.__file__).resolve().parents[2])

    def test_runs_when_piped_to_python_stdin(self):
        import subprocess
        src = Path(R.__file__).read_text(encoding="utf-8")
        out = subprocess.run([sys.executable, "-", "--help"], input=src, capture_output=True,
                             text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("--apply", out.stdout)
