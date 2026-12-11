"""Modal sheets must sit outside #view-app and every <div> must balance.

2026-12-11: #view-app closed before the API/Profile screens and the Profile screen was never
closed, so every sheet (plans, "No, I didn't", report...) was a child of the hidden Profile
screen. Opening one made #view-app inert behind an invisible dialog: the whole site hung."""
import unittest
from html.parser import HTMLParser
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text()
BODY = SRC[SRC.index("<body"):SRC.index("<script", SRC.index("<body"))]


class _P(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.extra, self.path = [], 0, {}

    def handle_starttag(self, tag, attrs):
        if tag != "div":
            return
        a = dict(attrs)
        if a.get("id"):
            self.path[a["id"]] = [i for i, _ in self.stack if i]
        self.stack.append((a.get("id"), a.get("class")))

    def handle_endtag(self, tag):
        if tag == "div":
            if self.stack:
                self.stack.pop()
            else:
                self.extra += 1


class TemplateNesting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = _P()
        cls.p.feed(BODY)

    def test_divs_balance(self):
        self.assertEqual(self.p.extra, 0, "stray </div>")
        self.assertEqual(self.p.stack, [], "unclosed <div>: %s" % self.p.stack[:3])

    def test_sheets_are_outside_every_screen_and_the_app(self):
        for sid in ("shPay", "shWhy", "shReportRole", "shReportFeedback", "shReferralConfirm", "shChangelog", "shPayout"):
            self.assertIn(sid, self.p.path, sid)
            self.assertNotIn("view-app", self.p.path[sid], sid + " inside #view-app (inert when open)")
            self.assertFalse([i for i in self.p.path[sid] if i.startswith("s-")], sid + " inside a hidden screen")

    def test_every_screen_is_inside_the_app(self):
        for sid in ("s-feed", "s-saved", "s-settings", "s-api", "s-profile"):
            self.assertIn("view-app", self.p.path[sid], sid)


if __name__ == "__main__":
    unittest.main()
