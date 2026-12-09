"""The intel warm loop must not run on beta, and prod must delay it past a deploy burst."""
import unittest
from pathlib import Path


class IntelWarmBeta(unittest.TestCase):
    def test_warm_skipped_on_beta_and_delayed(self):
        s = (Path(__file__).resolve().parent.parent / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn("if not IS_BETA:", s)
        self.assertIn('target=_warm_intel_forever, kwargs={"first_delay": 300}', s)


if __name__ == "__main__":
    unittest.main()
