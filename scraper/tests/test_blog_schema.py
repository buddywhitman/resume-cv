import json
import re
import sys
import unittest
from pathlib import Path

SCRAPER_DIR = Path(__file__).resolve().parent.parent
if str(SCRAPER_DIR) not in sys.path:
    sys.path.insert(0, str(SCRAPER_DIR))

try:
    from scripts.maintenance.build_blogs import (
        BLOGS_DIR,
        SCHEMA_FILE,
        parse_yaml_frontmatter,
        validate_frontmatter,
    )
except ImportError:
    from scraper.scripts.maintenance.build_blogs import (
        BLOGS_DIR,
        SCHEMA_FILE,
        parse_yaml_frontmatter,
        validate_frontmatter,
    )


class TestBlogSchema(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCHEMA_FILE.exists(), f"Schema file missing: {SCHEMA_FILE}")
        self.schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))

    def test_all_blog_posts_have_valid_frontmatter(self):
        files = list(BLOGS_DIR.glob("*.md"))
        self.assertGreaterEqual(len(files), 2, "Expected at least 2 blog posts")

        seen_slugs = set()
        for f in files:
            raw = f.read_text(encoding="utf-8")
            meta, body = parse_yaml_frontmatter(raw)

            # Validate via compiler validator
            validate_frontmatter(meta, f.name)

            slug = meta["slug"]
            self.assertNotIn(slug, seen_slugs, f"Duplicate slug: {slug}")
            seen_slugs.add(slug)

            # Assert filename contains slug
            self.assertIn(slug, f.name, f"Filename '{f.name}' should contain slug '{slug}'")

            # Check dates
            self.assertTrue(
                re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$", meta["published_at"]),
                f"Invalid published_at in {f.name}: {meta['published_at']}"
            )
            if "updated_at" in meta and meta["updated_at"]:
                self.assertTrue(
                    re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$", meta["updated_at"]),
                    f"Invalid updated_at in {f.name}: {meta['updated_at']}"
                )

            # Body should not be empty
            self.assertTrue(body.strip(), f"Blog post body is empty in {f.name}")


if __name__ == "__main__":
    unittest.main()
