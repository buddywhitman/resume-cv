import re
import sys
import unittest
from pathlib import Path

SCRAPER_DIR = Path(__file__).resolve().parent.parent
if str(SCRAPER_DIR) not in sys.path:
    sys.path.insert(0, str(SCRAPER_DIR))

try:
    from scripts.maintenance.build_blogs import BLOGS_DIR, parse_yaml_frontmatter
except ImportError:
    from scraper.scripts.maintenance.build_blogs import BLOGS_DIR, parse_yaml_frontmatter


class TestBlogMarkdown(unittest.TestCase):
    def test_word_count_and_no_unclosed_blocks(self):
        files = list(BLOGS_DIR.glob("*.md"))
        self.assertGreaterEqual(len(files), 2)

        for f in files:
            raw = f.read_text(encoding="utf-8")
            meta, body = parse_yaml_frontmatter(raw)

            # Minimum word count requirement (>= 300 words)
            words = body.split()
            self.assertGreaterEqual(
                len(words),
                300,
                f"[{f.name}] Post body has {len(words)} words, expected at least 300 words"
            )

            # No unmatched code fences (count of ``` should be even)
            fences = re.findall(r"^```", body, flags=re.M)
            self.assertEqual(
                len(fences) % 2,
                0,
                f"[{f.name}] Unclosed or uneven code fences found (count={len(fences)})"
            )

            # No raw unresolved local file paths (like /Users/... or D:\...)
            self.assertNotRegex(
                body,
                r"[C-Z]:\\[A-Za-z0-9_\\]+",
                f"[{f.name}] Local filesystem Windows path leaked in post body"
            )

            # No API keys or secret tokens leaked
            self.assertNotRegex(
                body,
                r"sk_[a-zA-Z0-9]{20,}",
                f"[{f.name}] Potential secret token leaked in post body"
            )


if __name__ == "__main__":
    unittest.main()
