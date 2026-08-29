"""Guards against a class of silent corruption that has now shipped four times.

Writing a regex through a shell heredoc turns `\\b` into an actual backspace byte (0x08).
The file still parses, the regex still compiles, and it matches nothing — a word boundary
becomes a control character no job title contains. Found in production code and in two
test files, one of which was a live assertion in the feed-integrity audit: the branch that
detects HTML fragments inside scraped job titles required a literal backspace and could
never fire.

It is invisible in an editor and invisible in a diff, which is why it needs a test rather
than care.
"""
import io
import re
import unittest
from pathlib import Path

SCRAPER_DIR = Path(__file__).resolve().parent.parent

# Control characters that have no business in source. Tab, newline and carriage return are
# legitimate; everything else below 0x20 is either corruption or something deliberately
# obfuscated, and both are worth failing on.
_FORBIDDEN = {c for c in range(0x00, 0x20)} - {0x09, 0x0A, 0x0D}
_NAMES = {0x07: "bell", 0x08: "backspace", 0x0B: "vertical tab", 0x0C: "form feed",
          0x1B: "escape"}


def _source_files():
    for pattern in ("*.py", "tests/*.py", "generators/*.py", "*.html"):
        for p in SCRAPER_DIR.glob(pattern):
            yield p


class TestNoControlCharactersInSource(unittest.TestCase):
    def test_no_control_characters(self):
        offenders = []
        for path in _source_files():
            raw = path.read_bytes()
            for code in sorted(_FORBIDDEN):
                if bytes([code]) in raw:
                    # Report the line so the fix is obvious — the byte itself prints as
                    # nothing, so a bare filename would send someone hunting.
                    text = raw.decode("utf-8", "replace")
                    for i, line in enumerate(text.split("\n"), 1):
                        if chr(code) in line:
                            offenders.append(
                                f"{path.name}:{i} contains "
                                f"{_NAMES.get(code, hex(code))} — {line.strip()[:70]!r}")
                            break
        self.assertEqual(offenders, [], "control characters in source:\n  " +
                         "\n  ".join(offenders))


class TestRegexesActuallyCompileAndMatch(unittest.TestCase):
    """A corrupted pattern compiles fine and silently matches nothing, so compiling is not
    enough — each of these has to be shown to still do its job."""

    def test_the_not_a_posting_gate_still_fires(self):
        import importlib.util
        import sys
        spec = importlib.util.spec_from_file_location(
            "_scraper_integrity", SCRAPER_DIR / "scraper.py")
        m = importlib.util.module_from_spec(spec)
        sys.modules["_scraper_integrity"] = m
        spec.loader.exec_module(m)
        self.assertTrue(m._NOT_A_POSTING_RE.search("Join Our Talent Community"))
        self.assertFalse(m._NOT_A_POSTING_RE.search("Talent Acquisition Partner"))

    def test_word_boundary_patterns_use_a_real_boundary(self):
        """`\\b` must be the two-character escape, never the byte it decays to."""
        for name in ("scraper.py", "hierarchical_tagger.py", "taxonomy.py",
                     "sector_adapters.py"):
            text = io.open(SCRAPER_DIR / name, encoding="utf-8").read()
            self.assertNotIn("\x08", text, f"{name} contains a literal backspace")
            # Sanity: these files are full of word-boundary escapes, so a file with none
            # means something stripped them.
            self.assertGreater(text.count("\\b"), 5, f"{name} lost its \\b escapes")


class TestPatternsThatGuardTheFeed(unittest.TestCase):
    """The specific corrupted assertions, pinned so they cannot silently die again."""

    def test_html_fragment_detector_matches_html(self):
        text = io.open(SCRAPER_DIR / "tests" / "test_feed_integrity_e2e.py",
                       encoding="utf-8").read()
        pats = re.findall(r'html_re = re\.compile\((r"[^"]+")', text)
        self.assertTrue(pats, "html_re patterns not found")
        for src in pats:
            pat = re.compile(eval(src), re.I)
            self.assertTrue(pat.search("<div>Software Engineer</div>"),
                            f"{src} no longer detects an HTML fragment")
            self.assertFalse(pat.search("Software Engineer"),
                             f"{src} flags a plain title as HTML")


if __name__ == "__main__":
    unittest.main(verbosity=2)
