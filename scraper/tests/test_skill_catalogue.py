"""The skills list grows from what employers write, and every spelling lands on one chip.

Three pieces, none of which touches a database:
  * taxonomy.skill_label: "java" -> "Java", so a saved or imported skill ticks the chip the
    picker offers instead of sitting beside it.
  * skill_syncer.mine_candidates / flush: skill-shaped phrases in descriptions, counted once
    per posting and once per employer.
  * scripts/maintenance/build_skill_catalogue.py: the frequent, multi-employer ones become
    skill_catalogue.json, which taxonomy.SKILL_AREAS reads at import.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER = os.path.dirname(HERE)
sys.path.insert(0, SCRAPER)

import taxonomy
import skill_syncer


def _load_builder():
    spec = importlib.util.spec_from_file_location(
        "build_skill_catalogue",
        os.path.join(SCRAPER, "scripts", "maintenance", "build_skill_catalogue.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SkillLabel(unittest.TestCase):
    def test_lowercase_and_padded_spellings_land_on_the_pickers_label(self):
        self.assertEqual(taxonomy.skill_label("java"), "Java")
        self.assertEqual(taxonomy.skill_label("  PYTHON "), "Python")
        self.assertEqual(taxonomy.skill_label("postgres"), "PostgreSQL")
        self.assertEqual(taxonomy.skill_label("cpp"), "C++")

    def test_an_unknown_skill_is_tidied_not_rejected(self):
        self.assertEqual(taxonomy.skill_label("machine   learning ops"), "Machine Learning Ops")
        self.assertEqual(taxonomy.skill_label("sql"), "SQL")
        self.assertEqual(taxonomy.skill_label(""), "")

    def test_gcp_is_one_skill_not_two(self):
        """Google Cloud and Good Clinical Practice both spell GCP; only one may be a chip."""
        hits = [(aid, s) for aid, _l, items in taxonomy.SKILL_AREAS for s in items
                if s.lower() == "gcp"]
        self.assertEqual(len(hits), 1, hits)
        self.assertEqual(hits[0][0], "web_cloud")
        health = dict((aid, items) for aid, _l, items in taxonomy.SKILL_AREAS)["healthcare"]
        self.assertIn("Good Clinical Practice (GCP)", health)

    def test_clinical_gcp_does_not_tag_cloud_postings(self):
        import hierarchical_tagger as ht
        self.assertNotIn("good clinical practice",
                         ht.extract_skills("we run on gcp and kubernetes"))

    def test_no_chip_is_duplicated_inside_an_area(self):
        for aid, _l, items in taxonomy.SKILL_AREAS:
            keys = [taxonomy._skill_norm(s) for s in items]
            self.assertEqual(len(keys), len(set(keys)), aid)


class CatalogueLoading(unittest.TestCase):
    def test_catalogue_skills_are_appended_once_and_never_duplicate_existing_ones(self):
        base = [("programming", "Programming languages", ["Python", "Go"]),
                ("law", "Law", ["Contract negotiation"])]
        with tempfile.TemporaryDirectory() as d:
            real = taxonomy.__file__
            try:
                taxonomy.__file__ = os.path.join(d, "taxonomy.py")
                with open(os.path.join(d, "skill_catalogue.json"), "w", encoding="utf-8") as f:
                    json.dump({"programming": ["python", "Zig", "Zig"],
                               "law": ["Legal operations"], "nope": ["Ignored"]}, f)
                out = taxonomy._load_skill_catalogue(base)
            finally:
                taxonomy.__file__ = real
        self.assertEqual(out[0][2], ["Python", "Go", "Zig"])
        self.assertEqual(out[1][2], ["Contract negotiation", "Legal operations"])

    def test_a_missing_or_broken_catalogue_changes_nothing(self):
        base = [("programming", "Programming languages", ["Python"])]
        with tempfile.TemporaryDirectory() as d:
            real = taxonomy.__file__
            try:
                taxonomy.__file__ = os.path.join(d, "taxonomy.py")
                self.assertEqual(taxonomy._load_skill_catalogue(base), base)
                with open(os.path.join(d, "skill_catalogue.json"), "w") as f:
                    f.write("{not json")
                self.assertEqual(taxonomy._load_skill_catalogue(base), base)
            finally:
                taxonomy.__file__ = real

    def test_the_committed_catalogue_is_valid(self):
        path = os.path.join(SCRAPER, "skill_catalogue.json")
        data = json.load(open(path, encoding="utf-8"))
        areas = {aid for aid, _l, _i in taxonomy.SKILL_AREAS}
        self.assertTrue(set(data) <= areas, set(data) - areas)


class Mining(unittest.TestCase):
    def setUp(self):
        skill_syncer.CANDIDATES.clear()
        skill_syncer._AREA_CACHE.clear()
        self.addCleanup(skill_syncer.CANDIDATES.clear)

    def test_a_list_after_a_stock_phrase_is_split_and_normalised(self):
        skill_syncer.mine_candidates(
            "You have strong experience with Terraform, Terragrunt and Crossplane. "
            "Familiarity with the GitOps workflow is a plus.", "Platform Engineer", "Acme")
        got = set(skill_syncer.CANDIDATES)
        self.assertTrue({"terragrunt", "crossplane", "gitops workflow"} <= got, got)

    def test_known_skills_sentences_and_requirements_are_not_candidates(self):
        skill_syncer.mine_candidates(
            "Experience with Python, SQL and Docker. Knowledge of the team's goals. "
            "Experience in 5 years of leading teams. Understanding of our customers.",
            "Engineer", "Acme")
        got = set(skill_syncer.CANDIDATES)
        self.assertFalse(got & {"python", "sql", "docker"}, got)
        self.assertFalse(any("year" in t or "team" in t or "customer" in t for t in got), got)

    def test_repeats_in_one_posting_count_once_and_employers_are_distinct(self):
        for co in ("Acme", "Acme", "Globex"):
            skill_syncer.mine_candidates(
                "Experience with Terragrunt. Also experience with Terragrunt.", "Engineer", co)
        postings, employers, _areas = skill_syncer.CANDIDATES["terragrunt"]
        self.assertEqual(postings, 3)
        self.assertEqual(employers, {"acme", "globex"})

    def test_note_description_still_counts_watched_terms_and_mines(self):
        skill_syncer.JD_HITS.clear()
        skill_syncer._WATCH_RX = None
        skill_syncer.note_description("Experience with Terragrunt", "Engineer", "Acme")
        self.assertIn("terragrunt", skill_syncer.CANDIDATES)

    def test_flush_keeps_the_best_run_not_a_running_sum(self):
        class Cur:
            def __init__(self): self.sql = []
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, q, *a): self.sql.append(q)
            def executemany(self, q, rows): self.sql.append(q); self.rows = list(rows)
        class Conn:
            def __init__(self): self.c = Cur(); self.committed = False
            def cursor(self): return self.c
            def commit(self): self.committed = True
        for co in ("A", "B", "C"):
            skill_syncer.mine_candidates("Experience with Terragrunt.", "Engineer", co)
        conn = Conn()
        self.assertEqual(skill_syncer.flush_candidates(conn), 1)
        self.assertTrue(conn.committed)
        self.assertIn("GREATEST(skill_candidates.postings", conn.c.sql[-1])
        self.assertEqual(conn.c.rows[0][:3], ("terragrunt", 3, 3))
        self.assertEqual(skill_syncer.CANDIDATES, {})


class Builder(unittest.TestCase):
    def setUp(self):
        self.b = _load_builder()

    def test_only_frequent_multi_employer_stable_known_area_phrases_pass(self):
        rows = [
            ("terragrunt", 80, 12, "web_cloud", 5),
            ("crossplane", 80, 2, "web_cloud", 5),      # one or two voices
            ("terragrunt", 10, 9, "web_cloud", 5),      # too rare
            ("kustomize", 60, 9, "web_cloud", 1),       # seen in a single run
            ("helm charts", 60, 9, "", 4),              # no area to put it in
            ("python", 500, 90, "programming", 9),      # already offered
            ("team player", 500, 90, "web_cloud", 9),   # not a skill
            ("legal engineering", 70, 10, "law", 3),
        ]
        picked = self.b.select_candidates(rows)
        self.assertEqual(picked, {"web_cloud": ["Terragrunt"], "law": ["Legal Engineering"]})

    def test_merge_never_removes_and_dedupes_spellings(self):
        merged = self.b.merge({"law": ["Legal Engineering"]},
                              {"law": ["legal engineering", "Privacy law"], "web_cloud": ["Terragrunt"]})
        self.assertEqual(merged, {"law": ["Legal Engineering", "Privacy law"], "web_cloud": ["Terragrunt"]})


if __name__ == "__main__":
    unittest.main()
