"""Coverage worker, domain parsing and size-normalised competitors (no database, no network)."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SKIP_DB_POOL", "1")

import coverage_requests as CR  # noqa: E402
import coverage_worker as W  # noqa: E402
import labour_market as lm  # noqa: E402
from tests.test_labour_market import build, job, q  # noqa: E402


class TestParseCompany(unittest.TestCase):
    def test_names_stay_names(self):
        self.assertEqual(CR.parse_company("Razorpay"), {"name": "Razorpay", "domain": None})
        self.assertEqual(CR.parse_company("Acme Robotics")["domain"], None)

    def test_domains_and_urls(self):
        self.assertEqual(CR.parse_company("acme-robotics.io"), {"name": "acme robotics", "domain": "acme-robotics.io"})
        self.assertEqual(CR.parse_company("https://www.foo.co.uk/careers?x=1"), {"name": "foo", "domain": "foo.co.uk"})
        self.assertEqual(CR.parse_company("HTTP://Bar.AI")["domain"], "bar.ai")

    def test_record_keeps_the_domain(self):
        class Cur:
            def __init__(s, log): s.log = log
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def execute(s, sql, args=None): s.log.append(args)
            def fetchone(s): return (True,)

        class Conn:
            def __init__(s): s.log = []
            def cursor(s): return Cur(s.log)
            def commit(s): pass
        c = Conn()
        r = CR.record(c, "u", ["acme.io", "Acme"], persona="vc")
        self.assertEqual(r["names"], ["acme"])          # one request: the name collides, the domain is kept
        self.assertEqual(r["domains"], {"acme": "acme.io"})
        inserts = [a for a in c.log if a and len(a) == 7]
        self.assertEqual(inserts[0][-1], "acme.io")


class FakeConn:
    def __init__(self, roles=0):
        self.roles = roles

    def cursor(self):
        c = mock.MagicMock()
        c.__enter__.return_value = c
        c.fetchone.return_value = (self.roles,)
        return c

    def rollback(self):
        pass

    def commit(self):
        pass


class TestWorker(unittest.TestCase):
    def item(self, **kw):
        d = {"name": "Acme Robotics", "name_norm": "acme robotics", "domain": None, "stage": "queued", "target_id": None, "attempts": 0}
        d.update(kw)
        return d

    def test_already_covered_is_live_at_once(self):
        r = W.process(FakeConn(roles=12), self.item(), apply=False)
        self.assertEqual((r["stage"], r["roles"]), ("live", 12))

    def test_domain_board_is_added_as_a_text_edit(self):
        entry = {"id": "acme-robotics", "name": "Acme Robotics", "ats": "greenhouse", "scrape_method": "greenhouse_api",
                 "scrape_url": "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true", "careers_url": "https://acme.io", "tier": 3}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "targets.json")
            open(p, "w", encoding="utf-8", newline="").write('[\r\n  {"id": "x", "name": "X"}\r\n]\r\n')
            import apply_resolved as AR
            with mock.patch.object(W, "find_by_domain", return_value=(dict(entry), "ok")), \
                    mock.patch.object(AR, "verify", return_value=7):
                r = W.process(FakeConn(), self.item(domain="acme.io"), apply=True, targets_path=p, log_fn=lambda *_: None)
            self.assertEqual((r["stage"], r["target_id"], r["roles"]), ("found_board", "acme-robotics", 7))
            raw = open(p, "rb").read().decode("utf-8")
            self.assertIn("\r\n", raw)                     # line endings kept
            ids = [t["id"] for t in json.loads(raw)]
            self.assertEqual(ids, ["x", "acme-robotics"])
            self.assertEqual(json.loads(raw)[1]["discovered_from"], "coverage_request")

    def test_dry_run_writes_nothing(self):
        entry = {"id": "acme-robotics", "name": "A", "ats": "greenhouse", "scrape_method": "greenhouse_api", "scrape_url": "https://x/boards/acme/jobs", "careers_url": "https://acme.io"}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.json")
            open(p, "w", encoding="utf-8").write('[{"id": "x"}]')
            import apply_resolved as AR
            with mock.patch.object(W, "find_by_domain", return_value=(dict(entry), "ok")), mock.patch.object(AR, "verify", return_value=3):
                W.process(FakeConn(), self.item(domain="acme.io"), apply=False, targets_path=p, log_fn=lambda *_: None)
            self.assertEqual(open(p, encoding="utf-8").read(), '[{"id": "x"}]')

    def test_name_only_hit_is_a_candidate_never_written(self):
        cand = {"kind": "greenhouse_api", "slug": "acme-robotics", "roles": 9}
        with mock.patch.object(W, "find_by_name", return_value=cand):
            r = W.process(FakeConn(), self.item(), apply=True)
        self.assertEqual(r["stage"], "no_board")
        self.assertIn("matched by name only", r["detail"])
        self.assertIn("website", r["detail"])

    def test_no_board_found(self):
        with mock.patch.object(W, "find_by_domain", return_value=(None, "no board link on the site")):
            r = W.process(FakeConn(), self.item(domain="acme.io"), apply=True)
        self.assertEqual(r["stage"], "no_board")
        self.assertIn("acme.io", r["detail"])

    def test_found_board_turns_live_when_roles_arrive(self):
        r = W.process(FakeConn(roles=0), self.item(stage="found_board", target_id="t"), apply=False)
        self.assertEqual(r["stage"], "found_board")
        r = W.process(FakeConn(roles=4), self.item(stage="found_board", target_id="t"), apply=False)
        self.assertEqual((r["stage"], r["roles"]), ("live", 4))

    def test_one_failure_does_not_stop_the_queue(self):
        items = [self.item(name="A", name_norm="a"), self.item(name="B", name_norm="b")]
        seen = []
        with mock.patch.object(CR, "pending", return_value=items), \
                mock.patch.object(W, "process", side_effect=[RuntimeError("boom"), {"stage": "live", "detail": "", "roles": 1, "target_id": None}]), \
                mock.patch.object(CR, "update_stage", side_effect=lambda *a, **k: seen.append(a[1:3])):
            out = W.run(FakeConn(), 10, apply=True, log_fn=lambda *_: None)
        self.assertEqual(out["looked_at"], 2)
        self.assertEqual(seen, [("a", "queued"), ("b", "live")])


def peers_fixture():
    r, i = [], 0

    def add(*a, **k):
        nonlocal i
        i += 1
        r.append(job(i, *a, **k))
    # Tiny startup (4 roles) hiring python+pytorch in SF.
    for _ in range(4):
        add("TinyAI", loc="san francisco", scope="us", skills=["python", "pytorch"])
    # Mid peer (30 roles), same skills and city.
    for _ in range(30):
        add("MidAI", loc="san francisco", scope="us", skills=["python", "pytorch"])
    # Giant (3000 roles) with the same skills in the same city: raw overlap is huge.
    for _ in range(3000):
        add("MegaCorp", loc="san francisco", scope="us", skills=["python", "pytorch"])
    return r


class TestSizeNormalisedPeers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = build(peers_fixture())

    def test_small_company_gets_small_peers_first(self):
        codes = lm.entity_codes(self.ctx, None, "TinyAI")
        got = lm.similar_employers(self.ctx, codes, 2)
        names = [self.ctx.ix.v_company.values[c] for c, *_ in got]
        self.assertEqual(names[0], "MidAI")
        self.assertEqual(got[0][4], 7.5)                   # 30 / 4 roles
        self.assertEqual(names[1], "MegaCorp")             # outside the band, only fills the remainder

    def test_band_excludes_giant_when_enough_peers(self):
        codes = lm.entity_codes(self.ctx, None, "TinyAI")
        got = lm.similar_employers(self.ctx, codes, 1)
        self.assertEqual([self.ctx.ix.v_company.values[c] for c, *_ in got], ["MidAI"])


from tests.test_investor_pickers import Base  # noqa: E402


class TestDomainsInPortfolio(Base):
    def test_a_website_matches_by_its_name_and_keeps_the_raw_input(self):
        import lm_pf
        r = lm_pf.resolve_one(self.ctx, None, "https://www.razorpay.com/careers")
        self.assertEqual(r["status"], "matched")
        self.assertEqual(r["domain"], "razorpay.com")
        self.assertEqual(r["input"], "https://www.razorpay.com/careers")

    def test_an_unknown_domain_is_not_covered_and_carries_its_domain(self):
        import lm_pf
        r = lm_pf.resolve_one(self.ctx, None, "zzqxv-labs.io")
        self.assertEqual(r["status"], "not_covered")
        self.assertEqual(r["domain"], "zzqxv-labs.io")


if __name__ == "__main__":
    unittest.main()
