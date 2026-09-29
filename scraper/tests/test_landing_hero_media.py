"""The landing hero's "browser mockup" used to be styled placeholder text on a
grid-pattern background — not a screenshot of anything. It's now a real recording of
the actual product (search -> open a role -> see its match breakdown) with a real
screenshot as poster/fallback, served from scraper/assets/ via dashboard.py's /assets/
route. Static checks only — tests/test_static_assets_e2e.py covers the route itself,
tests/test_mobile_layout_e2e.py already re-runs and stays green with this change.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SCRAPER_DIR = Path(__file__).parent.parent
TPL = (SCRAPER_DIR / "dashboard_template.html").read_text(encoding="utf-8")


class TestHeroIsARealRecordingNotAMockup(unittest.TestCase):
    def test_the_old_grid_pattern_placeholder_text_is_gone(self):
        self.assertNotIn("Live ATS & Feeds Ingestion Engine", TPL)

    def test_hero_video_element_points_at_the_real_assets_route(self):
        i = TPL.index('<div class="slot">')
        block = TPL[i:i + 1200]
        # ?v= cache-bust, not a bare URL — see the comment on the preload <link> for why:
        # a Cloudflare Custom Purge was measured not reaching every edge POP even hours
        # later, and a query-string version is what actually forces a fresh fetch
        # everywhere instead of depending on a purge to propagate.
        self.assertIn('src="/assets/hero-demo.mp4?v=', block)
        self.assertIn('poster="/assets/hero-poster.jpg?v=', block)
        # No <img> fallback inside <video> any more: the preload scanner fetched it
        # (148KB) even while the video played, competing with the 46KB LCP poster. The
        # poster covers the no-video case and is preloaded at high priority instead.
        self.assertNotIn('<img src="/assets/hero-product.jpg"', block)
        self.assertIn('<link rel="preload" as="image" href="/assets/hero-poster.jpg?v=', TPL)

    def test_video_autoplays_silently_and_loops_without_controls(self):
        """muted is what makes autoplay actually work on mobile Safari/Chrome; no
        controls attribute keeps a scrubber bar off what's meant to read as ambient
        product footage, not a video the visitor is expected to operate."""
        # Anchored on the real tag's own opening attribute, not the bare "<video" —
        # this file's explanatory comment right above it necessarily also says
        # "<video>", which a bare search matches first.
        i = TPL.index("<video autoplay")
        tag = TPL[i:TPL.index(">", i)]
        for attr in ("autoplay", "muted", "loop", "playsinline"):
            self.assertIn(attr, tag)
        self.assertNotIn("controls", tag)

    def test_live_stat_caption_still_present(self):
        """The real jobcount/targetcount ticker copy that used to sit inside the
        mockup box must survive the swap to a real screenshot, not get dropped."""
        i = TPL.index('<div class="slot">')
        # Widened from 1600: the hero-video-wrap's full-screen/close buttons (real
        # markup, not comment bloat) sit between the <video> and this caption.
        block = TPL[i:i + 2200]
        self.assertIn("live-jobcount", block)
        self.assertIn("live-targetcount", block)

    def test_all_three_asset_files_exist_on_disk(self):
        assets = SCRAPER_DIR / "assets"
        for name in ("hero-product.jpg", "hero-demo.mp4", "hero-poster.jpg"):
            self.assertTrue((assets / name).is_file(), f"missing {name}")

    def test_asset_files_stay_web_sized(self):
        """These are checked into git and shipped on every deploy — bloating them
        (an uncompressed screen recording, say) makes every clone and deploy heavier
        forever. Generous ceilings, not a tight budget: catches "committed the raw
        capture by mistake," not "made the JPEG one grade higher quality." """
        assets = SCRAPER_DIR / "assets"
        self.assertLess((assets / "hero-demo.mp4").stat().st_size, 5 * 1024 * 1024)
        self.assertLess((assets / "hero-product.jpg").stat().st_size, 1 * 1024 * 1024)
        self.assertLess((assets / "hero-poster.jpg").stat().st_size, 1 * 1024 * 1024)


if __name__ == "__main__":
    unittest.main(verbosity=2)
