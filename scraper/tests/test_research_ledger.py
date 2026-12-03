"""research_ledger.py: entries are reproducible, append-only and never fail the job."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import research_ledger as RL  # noqa: E402


class TestLedger(unittest.TestCase):
    def test_entry_carries_what_reproducing_a_number_needs(self):
        e = RL.entry("personabench", {"x": 1})
        for k in ("at", "kind", "git_sha", "code_hash", "tagger", "runner", "python", "payload"):
            self.assertIn(k, e)
        self.assertEqual(len(e["code_hash"]), 12)
        self.assertEqual(e["tagger"], "er-0.1")

    def test_code_hash_is_stable_and_tracks_tagger_files(self):
        self.assertEqual(RL.code_hash(), RL.code_hash())
        self.assertIn("hierarchical_tagger.py", RL.TRACKED)
        self.assertIn("evidence/reconcile.py", RL.TRACKED)
        for rel in RL.TRACKED:
            self.assertTrue((RL.HERE / rel).exists(), f"{rel} is tracked by the hash but missing")

    def test_appends_jsonl_without_a_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "l.jsonl")
            RL.append("liveness_sweep", {"closed": 3}, path=path)
            RL.append("liveness_sweep", {"closed": 4}, path=path)
            rows = [json.loads(x) for x in open(path)]
            self.assertEqual([r["payload"]["closed"] for r in rows], [3, 4])

    def test_never_raises(self):
        class Broken:
            def cursor(self):
                raise RuntimeError("db down")

            def rollback(self):
                raise RuntimeError("still down")
        RL.append("x", {"a": 1}, conn=Broken(), path="/nonexistent-dir/ledger.jsonl")


if __name__ == "__main__":
    unittest.main()
