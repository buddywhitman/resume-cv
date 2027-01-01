"""Design brief P2: one bold hero, then paper, and a real posting as the product shot.

The landing page alternated violet, turquoise, lime and flame fields of centred text before
its first proof point. The hero stays violet; every section after it is paper with
left-aligned text, and the first one shows a real posting from the live index
(/api/landing/sample) beside the requirements read out of it. No mockup stands in for it:
the block stays hidden unless the endpoint returns a posting.
"""
import datetime
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SKIP_DB_POOL", "1")
sys.path.insert(0, str(Path(__file__).parent.parent))
import dashboard as d  # noqa: E402

TPL = (Path(d.__file__).parent / "dashboard_template.html").read_text(encoding="utf-8")
LANDING = TPL[TPL.index('<main id="landingMain"'):TPL.index('id="enterprise"')]


class PaperAfterTheHero(unittest.TestCase):
    def test_no_saturated_section_after_the_hero(self):
        self.assertNotIn("sec-turq", LANDING)
        self.assertNotIn("sec-lime", LANDING)
        self.assertNotIn("background:var(--flame)", TPL[TPL.index(".cta{"):TPL.index(".cta{") + 200])

    def test_section_text_is_left_aligned(self):
        self.assertIn(".intro{text-align:left}", TPL)
        self.assertNotIn('style="text-align:center;margin-top:44px"', LANDING)

    def test_the_proof_block_is_real_data_and_hidden_until_it_arrives(self):
        self.assertIn('<div class="proof" id="landingProof" hidden>', LANDING)
        self.assertIn('fetch("/api/landing/sample")', TPL)
        self.assertIn("box.hidden = false;", TPL[TPL.index("function renderLandingSample"):])

    def test_proof_labels_are_translated(self):
        for key in ("proof_card_k", "proof_asks_k", "proof_note"):
            self.assertEqual(len(re.findall(r"^\s+%s: " % key, TPL, re.M)), 16, key)

    def test_the_verified_tick_does_not_wrap_onto_its_own_line(self):
        self.assertIn(".verified{flex-wrap:nowrap;align-items:baseline}", TPL)


def _row(**over):
    now = datetime.datetime.now(datetime.timezone.utc)
    vals = {c: None for c in d.CARD_COLUMNS}
    vals.update(id=1, target_id="acme", company="Acme", title="Firmware Engineer",
                url="https://boards.greenhouse.io/acme/jobs/1", location="Austin, TX",
                posted_at=now - datetime.timedelta(days=2), scraped_at=now - datetime.timedelta(days=2),
                reviewed=False, applied=False, tech_stack=["c", "rtos", "arm"], education_req="bachelors",
                visa_supported=True, category_path=None, last_seen_at=now - datetime.timedelta(hours=1),
                is_aggregator=False, yoe_min=0)
    vals.update(over)
    return tuple(vals[c] for c in d.CARD_COLUMNS)


class _Cur:
    def __init__(self, rows): self.rows = rows
    def execute(self, *a): pass
    def fetchall(self): return self.rows
    def __enter__(self): return self
    def __exit__(self, *a): return False


class _Conn:
    def __init__(self, rows): self.rows = rows
    def cursor(self): return _Cur(self.rows)
    def rollback(self): pass


class _Pool:
    def __init__(self, rows): self.rows = rows
    def getconn(self): return _Conn(self.rows)
    def putconn(self, c): pass


class LandingSampleEndpoint(unittest.TestCase):
    def test_picks_the_posting_with_the_most_stated_facts_and_drops_personal_fields(self):
        rows = [_row(id=1), _row(id=2, yoe_min=3, seniority_label="senior")]
        with mock.patch.object(d, "db_pool", _Pool(rows)):
            payload, ok = d._build_landing_sample()
        self.assertTrue(ok)
        job = payload["job"]
        self.assertEqual(job["id"], 2)
        self.assertTrue(job["visa"])
        for k in ("match", "asks"):
            self.assertNotIn(k, job)

    def test_nothing_qualifying_is_an_empty_answer_not_a_made_up_one(self):
        with mock.patch.object(d, "db_pool", _Pool([])):
            self.assertEqual(d._build_landing_sample(), ({"job": None}, True))
        with mock.patch.object(d, "db_pool", None):
            self.assertEqual(d._build_landing_sample(), ({"job": None}, False))

    def test_the_query_reads_only_recent_rows_through_the_index(self):
        sql = d._landing_sample_sql()
        self.assertIn("ORDER BY scraped_at DESC LIMIT 4000", sql)
        self.assertIn("visa_supported IS TRUE", sql)
        self.assertIn("last_seen_at >= NOW() - INTERVAL '24 hours'", sql)
        self.assertIn("NOT COALESCE(is_aggregator, FALSE)", sql)


class FallbackFonts(unittest.TestCase):
    """Without them the headline is set in Windows' wide weight-800 face until the web font arrives, takes two
    lines, then one, and the buttons jump 86px (0.33 layout shift reproduced, 0.005 with them)."""

    def test_every_web_font_names_its_stand_in(self):
        css = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "app.css"),
                   encoding="utf-8").read()
        for web, stand_in in (("Bricolage Grotesque", "Bricolage Fallback"), ("Hanken Grotesk", "Hanken Fallback")):
            self.assertRegex(css, r"@font-face\{font-family:'%s'[^}]*size-adjust" % stand_in)
            self.assertEqual(css.count("'%s'," % web), css.count("'%s','%s'," % (web, stand_in)))


if __name__ == "__main__":
    unittest.main()
