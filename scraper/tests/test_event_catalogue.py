"""Every analytics event the code sends is in docs/observability.md's catalogue, and every
event in the catalogue is still sent somewhere.

An undocumented event is one nobody builds a funnel on; a documented event that no longer
fires is a funnel that silently reads zero. Both happened before this test (the server
events stopped for two months, and `paywall_shown` had two call sites with different
properties), so the catalogue is checked against the source on every fast-suite run.
"""
import os
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

DOC = ROOT.parent / "docs" / "observability.md"
CLIENT_FILES = [ROOT / "src" / "app.js", ROOT / "jobmap.js", ROOT / "index_chart.py", ROOT / "job_hubs.py"]
SERVER_GLOBS = ["*.py"]

CLIENT_PATTERNS = [
    re.compile(r"""\btrack\(\s*["']([a-z][a-z0-9_]+)["']"""),
    re.compile(r"""\bev\(\s*["']([a-z][a-z0-9_]+)["']"""),                       # jobmap.js
    re.compile(r"""posthog\.capture\(\s*["']([a-z][a-z0-9_]+)["']"""),
    # track(cond ? "a" : "b", ...)
    re.compile(r"""\btrack\(\s*[\w.$\[\]]+\s*[!=]==?\s*["'][^"']*["']\s*\?\s*["']([a-z][a-z0-9_]+)["']\s*:\s*["']([a-z][a-z0-9_]+)["']"""),
]
SERVER_PATTERNS = [
    re.compile(r"""analytics\.capture\(\s*["']([a-z][a-z0-9_]+)["']"""),
    re.compile(r"""_track_blog_view\([^)]*event\s*=\s*["']([a-z][a-z0-9_]+)["']"""),
    re.compile(r"""def _track_blog_view\([^)]*event:\s*str\s*=\s*["']([a-z][a-z0-9_]+)["']"""),
]
# Names only reachable through a variable, listed where they are defined.
# (`x` and the like inside analytics.py docstrings are not events.)
SKIP_FILES = {"analytics.py"}


def catalogue():
    text = DOC.read_text(encoding="utf-8")
    sec = text.split("### Event catalogue", 1)[1]
    return set(re.findall(r"^\|\s*`([a-z][a-z0-9_]+)`\s*\|", sec, re.M))


def sent():
    names = set()
    for f in CLIENT_FILES:
        src = f.read_text(encoding="utf-8")
        # index_chart.py's inline script has its own track(action) that sends one event,
        # index_chart_used, with the action as a property - only its capture() counts.
        pats = CLIENT_PATTERNS[2:3] if f.name == "index_chart.py" else CLIENT_PATTERNS
        for pat in pats:
            for m in pat.findall(src):
                names.update([m] if isinstance(m, str) else m)
    for g in SERVER_GLOBS:
        for f in ROOT.glob(g):
            if f.name in SKIP_FILES or f.name.startswith("test_"):
                continue
            src = f.read_text(encoding="utf-8", errors="replace")
            for pat in SERVER_PATTERNS:
                names.update(pat.findall(src))
    import billing_events
    names.update(billing_events._EVENT_NAMES.values())
    return names


class EventCatalogue(unittest.TestCase):
    def test_every_sent_event_is_documented(self):
        missing = sorted(sent() - catalogue())
        self.assertFalse(missing, "add these to the Event catalogue in docs/observability.md: "
                                  + ", ".join(missing))

    def test_every_documented_event_is_still_sent(self):
        stale = sorted(catalogue() - sent())
        self.assertFalse(stale, "no code sends these any more; remove them from the catalogue "
                                "or restore the event: " + ", ".join(stale))

    def test_mirrored_events_exist(self):
        """MIRROR_EVENTS (what GA4 and Clarity get) names only real events."""
        src = (ROOT / "src" / "app.js").read_text(encoding="utf-8")
        block = re.search(r"var MIRROR_EVENTS = \{(.*?)\};", src, re.S).group(1)
        mirrored = set(re.findall(r"([a-z][a-z0-9_]+):\s*1", block))
        self.assertTrue(mirrored)
        self.assertFalse(sorted(mirrored - sent()), "MIRROR_EVENTS names an event nothing sends")

    def test_throttled_events_exist(self):
        src = (ROOT / "src" / "app.js").read_text(encoding="utf-8")
        block = re.search(r"var TRACK_THROTTLE_MS = \{(.*?)\};", src, re.S).group(1)
        throttled = set(re.findall(r"([a-z][a-z0-9_]+):\s*\d", block))
        self.assertFalse(sorted(throttled - sent()))


if __name__ == "__main__":
    unittest.main()
