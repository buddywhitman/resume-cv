"""A suite left out of the fast run must be named somewhere CI runs it. Nine were in neither."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from tests.run_fast_tests import EXCLUDED_FROM_FAST_UNIT  # noqa: E402

BY_HAND = {"test_persona_feeds_e2e"}          # audits a populated production database


class TestEverySuiteRuns(unittest.TestCase):
    def test_no_suite_is_orphaned(self):
        ran = "".join(p.read_text(encoding="utf-8") for p in (HERE.parent.parent / ".github" / "workflows").glob("*.yml"))
        ran += (HERE / "run_browser_e2e.py").read_text(encoding="utf-8")
        self.assertEqual(sorted(t for t in EXCLUDED_FROM_FAST_UNIT - BY_HAND if t not in ran), [])


if __name__ == "__main__":
    unittest.main()
