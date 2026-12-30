"""The feed index is built once, outside the web server, and a change drops only what it touches (docs/database.md, "The index is
built once"): the counter in Postgres, LiveIndex.refresh/adopt/restore, the signed copy in storage (blobs.py), and the page cache."""
import json
import os
import pickle
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import blobs
import feed_index
from db_ready import dsn

DSN = dsn()


class Refresh(unittest.TestCase):
    def live(self, numbers):
        it = iter(numbers)
        live = feed_index.LiveIndex(None, None, version=lambda: next(it))
        live.looks = 0

        def delta():
            live.looks += 1
        live.delta = delta
        return live

    def test_it_looks_when_the_counter_moves_and_once_more_when_it_stops(self):
        live = self.live([1, 1, 1, 1, 2, 2, 2])
        self.assertEqual([live.refresh() for _ in range(7)], [True, True, False, False, True, True, False])

    def test_it_looks_anyway_every_sixth_time(self):
        live = self.live([7] * 20)
        done = [live.refresh() for _ in range(14)]
        self.assertEqual([i for i, d in enumerate(done) if d], [0, 1, 7, 13])

    def test_no_counter_means_look_every_time(self):
        live = self.live([])                                    # raises StopIteration
        self.assertTrue(live.refresh() and live.refresh() and live.refresh())
        self.assertEqual(live.looks, 3)

    def test_a_failed_look_is_tried_again(self):
        live = self.live([1, 2, 2, 2])
        live.refresh()
        good, live.delta = live.delta, mock.Mock(side_effect=OSError)
        with self.assertRaises(OSError):
            live.refresh()
        live.delta = good
        self.assertTrue(live.refresh() and live.refresh())


class Stored(unittest.TestCase):
    """blobs.py against a folder that stands in for the bucket."""

    def setUp(self):
        from pyarrow import fs
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.bucket, self.here, self.there = (os.path.join(d.name, x) for x in ("bucket", "a/ix.pkl", "b/ix.pkl"))
        os.makedirs(self.bucket)
        os.makedirs(os.path.dirname(self.here))
        self.store = (fs.LocalFileSystem(), self.bucket)
        p = mock.patch.dict(os.environ, {"INDEX_SIGNING_KEY": "k1"})
        p.start()
        self.addCleanup(p.stop)

    def write(self, built_at, key="code1", body=b"x" * 100):
        with open(self.here, "wb") as f:
            f.write(body)
        with open(self.here + ".json", "w") as f:
            json.dump({"key": key, "built_at": built_at, "rows": 3}, f)

    def test_there_and_back(self):
        self.write(100)
        self.assertTrue(blobs.send_snapshot(self.here, self.store))
        self.assertTrue(blobs.fetch_snapshot(self.there, "code1", self.store))
        self.assertEqual(open(self.there, "rb").read(), b"x" * 100)
        self.assertEqual(json.load(open(self.there + ".json")), {"key": "code1", "built_at": 100, "rows": 3})
        self.assertFalse(blobs.fetch_snapshot(self.there, "code1", self.store))     # not newer
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.there))), ["ix.pkl", "ix.pkl.json"])

    def test_a_changed_file_or_another_key_is_never_put_in_place(self):
        self.write(100)
        blobs.send_snapshot(self.here, self.store)
        name = next(f for f in os.listdir(self.bucket) if f.endswith(".idx"))
        with open(os.path.join(self.bucket, name), "r+b") as f:
            f.write(b"evil")
        self.assertFalse(blobs.fetch_snapshot(self.there, "code1", self.store))
        self.write(200)
        blobs.send_snapshot(self.here, self.store)
        with mock.patch.dict(os.environ, {"INDEX_SIGNING_KEY": "k2"}):
            self.assertFalse(blobs.fetch_snapshot(self.there, "code1", self.store))
        self.assertFalse(os.path.exists(self.there))

    def test_a_name_that_leaves_the_folder_is_refused(self):
        self.write(100)
        blobs.send_snapshot(self.here, self.store)
        latest = os.path.join(self.bucket, "latest.json")
        info = json.load(open(latest))
        json.dump({**info, "file": "../a/ix.idx"}, open(latest, "w"))
        self.assertFalse(blobs.fetch_snapshot(self.there, "code1", self.store))

    def test_other_code_is_not_fetched_and_a_new_deploy_replaces_an_old_file(self):
        self.write(100)
        blobs.send_snapshot(self.here, self.store)
        self.assertFalse(blobs.fetch_snapshot(self.there, "code2", self.store))
        blobs.fetch_snapshot(self.there, "code1", self.store)
        self.write(50, key="code2")
        blobs.send_snapshot(self.here, self.store)
        self.assertTrue(blobs.fetch_snapshot(self.there, "code2", self.store))      # older, but the one this code can read

    def test_only_the_newest_three_stay(self):
        for t in (1, 2, 3, 4, 5):
            self.write(t)
            blobs.send_snapshot(self.here, self.store)
        self.assertEqual(sorted(f for f in os.listdir(self.bucket) if f.endswith(".idx")), [f"code1-{t}.idx" for t in (3, 4, 5)])

    def test_nothing_happens_without_a_key(self):
        self.write(100)
        with mock.patch.dict(os.environ, {"INDEX_SIGNING_KEY": "", "R2_PRIVATE_BUCKET": ""}):
            self.assertFalse(blobs.send_snapshot(self.here))
            self.assertFalse(blobs.fetch_snapshot(self.there, "code1"))


class Pages(unittest.TestCase):
    def setUp(self):
        import dashboard
        self.d = dashboard
        for x in (dashboard.RESPONSE_CACHE, dashboard._CACHE_TAGS, dashboard._TAG_DROPPED):
            x.clear()
        self.addCleanup(dashboard.RESPONSE_CACHE.clear)

    def test_a_change_drops_the_pages_about_it_and_no_other(self):
        d = self.d
        for key, tags in (("hub:acme", ("co:acme",)), ("hub:acme:de", ("co:acme",)), ("hub:pune", ("city:in/pune",)), ("other", ())):
            d.set_cached_response(key, key, 3600, tags)
        self.assertEqual(d.drop_cached({"co:acme", "co:nobody"}), 2)
        self.assertEqual([k for k in ("hub:acme", "hub:acme:de", "hub:pune", "other") if d.get_cached_response(k)], ["hub:pune", "other"])

    def test_a_page_read_before_the_change_is_not_kept(self):
        d, t0 = self.d, time.time()
        d.drop_cached(["co:acme"])
        d.set_cached_response("hub:acme", "old", 3600, ("co:acme",), since=t0)
        self.assertIsNone(d.get_cached_response("hub:acme"))
        d.set_cached_response("hub:acme", "new", 3600, ("co:acme",), since=time.time() + 0.001)
        self.assertEqual(d.get_cached_response("hub:acme"), "new")

    def test_the_last_copy_stays_for_the_visitor_who_comes_first(self):
        d = self.d
        with mock.patch.object(d, "_hub_disk_put"):
            d._hub_stale_put("hub:acme", "last")
        d.set_cached_response("hub:acme", "last", 3600, ("co:acme",))
        d.drop_cached(["co:acme"])
        self.assertEqual(d._HUB_STALE.pop("hub:acme"), "last")

    def test_rows_lead_to_their_employer_and_every_page_of_their_city(self):
        d = self.d
        vocab = lambda *v: types.SimpleNamespace(values=list(v))
        ix = types.SimpleNamespace(agg=np.array([0, 0, 1]), company=np.array([0, 1, 2]), loc=np.array([0, 1, 1]),
                                   v_company=vocab("Acme", "Beta", "Board"), v_loc=vocab("Pune, India", "Remote"))
        maps = {"cities": {("in", "pune"): {"locs": ["Pune, India"]}, ("in-mh", "pune"): {"locs": ["Pune, India"]}}}
        seen = {}
        with mock.patch.dict(d.map_hubs._INDEX, {"data": maps}), mock.patch.object(d, "drop_cached", lambda t: seen.update(t=t) or 0):
            d.drop_changed_pages(ix, np.array([0, 2]))
        self.assertEqual(seen["t"], {"co:acme", "city:in/pune", "city:in-mh/pune"})

    def test_without_a_feed_index_nothing_would_drop_a_page_so_it_keeps_its_hour(self):
        d, kept = self.d, []
        spec = {"company": "Acme", "scope": None, "city": None}
        with mock.patch.object(d, "set_cached_response", lambda *a, **k: kept.append((k["ttl_seconds"], k["tags"]))):
            for ix in (None, types.SimpleNamespace(ready=lambda: False), types.SimpleNamespace(ready=lambda: True)):
                with mock.patch.object(d, "FEED_INDEX", ix):
                    d._keep_page("k", "page", spec, 0)
        self.assertEqual(kept, [(3600, ()), (3600, ()), (d.PAGE_KEPT_S, ("co:acme",))])


@unittest.skipUnless(DSN, "needs DATABASE_URL")
class RealDatabase(unittest.TestCase):
    """The counter and a whole hand-over, in a schema of its own."""

    @classmethod
    def setUpClass(cls):
        import psycopg2.pool
        import db_schema
        cls.pool = psycopg2.pool.ThreadedConnectionPool(1, 4, DSN, options="-c search_path=index_once_test,public")
        with cls.pool.getconn() as c, c.cursor() as cur:
            cur.execute("DROP SCHEMA IF EXISTS index_once_test CASCADE; CREATE SCHEMA index_once_test")
            cur.execute(db_schema.JOBS_FULL_SCHEMA_SQL)
            c.commit()
            cls.pool.putconn(c)

    @classmethod
    def tearDownClass(cls):
        with cls.pool.getconn() as c, c.cursor() as cur:
            cur.execute("DROP SCHEMA index_once_test CASCADE")
        c.commit()
        cls.pool.closeall()

    def sql(self, q, *a):
        c = self.pool.getconn()
        try:
            with c.cursor() as cur:
                cur.execute(q, a)
                out = cur.fetchall() if cur.description else None
            c.commit()
            return out
        finally:
            self.pool.putconn(c)

    def add(self, *names):
        for n in names:
            self.sql("INSERT INTO jobs (fingerprint, target_id, company, title, url, location, is_active) VALUES (%s, 't', %s, 'Engineer', %s, 'Pune, India', TRUE)",
                     n, "Co " + n, "https://x.test/" + n)

    def seq(self):
        return self.sql("SELECT last_value FROM jobs_change_seq")[0][0]

    def setUp(self):
        self.sql("DELETE FROM jobs")
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "ix.pkl")

    def live(self, **kw):
        import dashboard
        return feed_index.LiveIndex(self.pool, dashboard.parse_posted_at, snapshot_path=self.path, **kw)

    def test_the_counter_moves_for_openings_and_closings_only(self):
        self.add("a", "b")
        n = self.seq()
        self.sql("UPDATE jobs SET last_seen_at = NOW(), title = 'Senior Engineer', is_active = TRUE WHERE fingerprint = 'a'")
        self.assertEqual(self.seq(), n)
        for q in ("UPDATE jobs SET is_active = FALSE WHERE fingerprint = 'a'", "UPDATE jobs SET is_active = TRUE WHERE fingerprint = 'a'",
                  "DELETE FROM jobs WHERE fingerprint = 'b'"):
            self.sql(q)
            n, was = self.seq(), n
            self.assertGreater(n, was, q)

    def test_the_server_takes_over_what_the_worker_built(self):
        self.add("a", "b")
        warmed, changed = [], []
        server = self.live(on_build=warmed.append, on_change=lambda ix, rows: changed.append(len(rows)))
        server.rebuild()
        self.assertFalse(server.adopt())                         # its own snapshot is not news
        first = server.current
        self.add("c")
        time.sleep(0.02)
        self.live().rebuild()                                    # the worker
        self.sql("UPDATE jobs SET is_active = FALSE WHERE fingerprint = 'a'")       # closes before the server gets to it
        self.add("d")
        self.assertTrue(server.adopt())
        self.assertIsNot(server.current, first)
        ix = server.current
        self.assertEqual(sorted(ix.v_company.values[int(c)] for c in ix.company[ix.alive]), ["Co b", "Co c", "Co d"])
        self.assertEqual((len(warmed), changed), (2, [3, 2]))    # c, d and a, then again what the worker had not seen
        self.assertFalse(server.adopt())

    def test_the_tables_the_worker_made_travel_with_it(self):
        self.add("a", "b")
        variants = {"pune": ["pune", "poona"]}
        worker = self.live(on_build=lambda ix: (ix.loc_city_table(["pune"], variants), ix._pa_values("v_title"), ix.agency_table()))
        worker.rebuild()
        ix = self.live().load_snapshot()
        with mock.patch.object(ix, "_pa_match", side_effect=AssertionError("searched again")):
            self.assertEqual(int(ix.loc_city_table(["pune"], variants).sum()), 1)
        self.assertEqual(ix._cache_bytes, worker.current._cache_bytes)
        self.assertEqual(list(ix._cache), list(worker.current._cache))

    def test_a_snapshot_from_other_code_is_left_alone(self):
        self.add("a")
        server = self.live()
        server.rebuild()
        self.live().rebuild()
        info = json.load(open(self.path + ".json"))
        json.dump({**info, "key": "other"}, open(self.path + ".json", "w"))
        with mock.patch.object(pickle, "load", side_effect=AssertionError("opened")):
            self.assertFalse(server.adopt())

    def test_a_deploy_builds_only_what_its_code_cannot_read(self):
        import build_index
        self.add("a")
        self.assertFalse(build_index.current(self.path, 3600))
        self.live().rebuild()
        self.assertTrue(build_index.current(self.path, 3600))
        self.assertFalse(build_index.current(self.path, 0))
        info = json.load(open(self.path + ".json"))
        json.dump({**info, "key": "older code"}, open(self.path + ".json", "w"))
        self.assertFalse(build_index.current(self.path, 3600))

    def test_an_empty_machine_starts_from_the_stored_copy(self):
        from pyarrow import fs
        self.add("a", "b")
        bucket = os.path.join(self.dir.name, "bucket")
        os.makedirs(bucket)
        store = (fs.LocalFileSystem(), bucket)
        with mock.patch.dict(os.environ, {"INDEX_SIGNING_KEY": "k"}):
            self.live().rebuild()
            self.assertTrue(blobs.send_snapshot(self.path, store))
            self.path = os.path.join(self.dir.name, "new machine", "ix.pkl")
            fresh = self.live(fetch=lambda p, key: blobs.fetch_snapshot(p, key, store))
            self.assertTrue(fresh.restore())
        self.assertEqual(int(fresh.current.alive.sum()), 2)


if __name__ == "__main__":
    unittest.main()
