"""The lists behind /jobs, /map and the map's pins survive a restart, and a damaged or outdated file never stops a start."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("SKIP_DB_POOL", "true")

import dashboard as d

MODULES = (d.job_hubs, d.map_hubs, d.map_pins)


class PageLists(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "lists"
        self.enterContext(mock.patch.object(d, "_LISTS_DIR", self.dir))
        self.enterContext(mock.patch.object(d, "_LISTS_KEPT", True))
        self.enterContext(mock.patch.dict(d._lists_saved, clear=True))
        for m in MODULES:
            self.enterContext(mock.patch.dict(m._INDEX, {"data": None, "at": 0.0}))

    def fill(self, at):
        for m in MODULES:
            m._INDEX.update(data={"cities": {("india", "pune"): {"n": 3, "z": b"\x01"}}}, at=at)

    def forget(self):
        d._lists_saved.clear()
        for m in MODULES:
            m._INDEX.update(data=None, at=0.0)

    def test_a_restart_has_them_with_their_age(self):
        at = time.time() - 7 * 3600                 # older than the lists' own limit: served, and renewed behind the page
        self.fill(at)
        self.assertEqual(d._save_page_lists(), ["jobs", "map", "pins"])
        self.assertEqual(d._save_page_lists(), [], "nothing new, nothing written")
        self.forget()
        self.assertEqual(d._restore_page_lists(), ["jobs", "map", "pins"])
        for m in MODULES:
            self.assertEqual(m._INDEX["at"], at)
            self.assertEqual(m._INDEX["data"]["cities"]["india", "pune"]["n"], 3)
        self.assertEqual(d._save_page_lists(), [], "what was just read is not written again")

    def test_a_list_already_made_is_not_replaced_by_an_older_one(self):
        self.fill(1.0)
        d._save_page_lists()
        self.fill(2.0)
        self.assertEqual(d._restore_page_lists(), [])
        self.assertEqual(d.map_hubs._INDEX["at"], 2.0)

    def test_damaged_old_and_missing_files_are_passed_over(self):
        self.assertEqual(d._restore_page_lists(), [])
        self.fill(time.time())
        d._save_page_lists()
        self.forget()
        files = {k: path for k, (_m, path) in d._page_lists().items()}
        files["jobs"].write_bytes(b"not a pickle")
        os.utime(files["map"], (1, 1))
        with self.assertLogs(d.log, "WARNING"):
            self.assertEqual(d._restore_page_lists(), ["pins"])

    def test_a_developers_server_keeps_none(self):
        self.fill(time.time())
        with mock.patch.object(d, "_LISTS_KEPT", False):
            self.assertEqual((d._save_page_lists(), d._restore_page_lists()), ([], []))

    def test_a_list_made_by_other_code_is_dropped(self):
        self.dir.mkdir()
        (self.dir / "jobs-000000000000.pickle").write_bytes(b"old shape")
        self.fill(time.time())
        d._save_page_lists()
        self.assertEqual(len(list(self.dir.glob("jobs-*.pickle"))), 1)


if __name__ == "__main__":
    unittest.main()
