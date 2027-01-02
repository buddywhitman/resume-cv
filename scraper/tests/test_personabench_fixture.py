"""PersonaBench offline fixture: row building and file round trip (no database)."""
import gzip
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("TESTING", "1")

from personabench import fixture as F  # noqa: E402

NURSE = {"id": 8176597, "company": "Jupiter Hospital", "title": "Registered Nurse",
         "location": "Madhya Pradesh, India, Asia", "location_scope": "india", "role_type": "mid",
         "seniority_label": None, "employment_type": "full_time", "yoe_min": 3, "work_arrangement": "on_site",
         "category_path": "healthcare/nursing", "tech_stack": [], "visa_supported": None,
         "visa_likelihood": 0.05, "posted_at": "2027-01-02", "q": "healthcare|india|"}


def _write(lines):
    f = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    for x in lines:
        f.write((x if isinstance(x, str) else json.dumps(x)) + "\n")
    f.close()
    return f.name


class TestReadRows(unittest.TestCase):
    def test_dedupe_keeps_every_stratum_and_drops_markers(self):
        p = _write([NURSE, {"q": "legal|ae|", "empty": True}, "not json",
                    dict(NURSE, q="healthcare|india|new_grad"), {"id": 5, "title": ""}])
        rows = F.read_rows([p])
        os.unlink(p)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["_q"], ["healthcare|india|", "healthcare|india|new_grad"])


class TestBuildRecord(unittest.TestCase):
    def setUp(self):
        self.rec = F.build_record(dict(NURSE, _q=["healthcare|india|"]))

    def test_production_tags_win(self):
        for k in ("category_path", "role_type", "yoe_min", "work_arrangement", "location_scope", "employment_type"):
            self.assertEqual(self.rec[k], NURSE[k], k)
            self.assertIn(k, self.rec["_prod"])

    def test_keeps_production_id_and_no_text(self):
        self.assertEqual(self.rec["id"], 8176597)
        self.assertEqual(self.rec["fingerprint"], "fixture:8176597")
        self.assertNotIn("description", self.rec)

    def test_scope_list_follows_production_scope(self):
        self.assertEqual(self.rec["location_scopes"], ["india"])

    def test_silent_visa_stays_null(self):
        self.assertIsNone(self.rec["visa_supported"])
        self.assertIn("visa_supported", self.rec["_derived"])

    def test_stated_years_are_not_marked_guessed(self):
        self.assertNotIn("experience", self.rec["inferred_signals"])

    def test_missing_fields_come_from_enrichment(self):
        self.assertTrue(self.rec["education_req"])
        self.assertIn("education_req", self.rec["_derived"])
        for k in F._ARRAY_COLS:
            self.assertIsInstance(self.rec[k], list, k)


class TestDbValues(unittest.TestCase):
    def test_empty_text_is_null_as_the_scraper_writes_it(self):
        # pay_kind '' reads as "says it is unpaid" in the feed index (pay_kind IS NOT NULL).
        rec = F.build_record(dict(NURSE, _q=[]))
        rec.update(pay_kind="", org_type="", visa_basis="", category_path="")
        for col in ("pay_kind", "org_type", "visa_basis", "category_path"):
            self.assertIsNone(F._db_value(rec, col), col)
        self.assertEqual(F._db_value(dict(rec, pay_kind="unpaid"), "pay_kind"), "unpaid")

    def test_json_column(self):
        self.assertEqual(F._db_value({"certifications": None}, "certifications").adapted, [])


class TestFile(unittest.TestCase):
    def test_round_trip(self):
        rec = F.build_record(dict(NURSE, _q=[]))
        d = tempfile.mkdtemp()
        path = os.path.join(d, "fx.jsonl.gz")
        F.write_fixture([rec], path, {"sampled": "2027-01-02"})
        meta, recs = F.read_fixture(path)
        self.assertEqual(meta["format"], F.FORMAT)
        self.assertEqual(meta["rows"], 1)
        self.assertEqual(recs[0]["id"], rec["id"])
        with gzip.open(path, "rt") as f:
            self.assertEqual(len(f.read().splitlines()), 2)

    def test_strata_table(self):
        t = F.strata_table([{"_q": ["a|us|", "a|us|internship"]}, {"_q": ["b|in|"]}])
        self.assertEqual(t, {"a": {"us": 2}, "b": {"in": 1}})


if __name__ == "__main__":
    unittest.main()
