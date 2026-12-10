"""The analytics-consent banner: Decline and Accept stay together on one row, never one per line,
and nothing is clipped by a fixed height (both copies: the app shell and the server-rendered pages)."""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def _read(name):
    with open(os.path.join(HERE, "..", name), encoding="utf-8") as f:
        return f.read()


class ConsentBannerLayout(unittest.TestCase):
    def test_buttons_are_one_group(self):
        for name in ("dashboard_template.html", "dashboard.py"):
            src = _read(name)
            self.assertIn("display:flex;gap:8px;margin-left:auto;flex:none", src, name)
            self.assertNotIn("max-height:120px;overflow:auto", src, name)


if __name__ == "__main__":
    unittest.main()
