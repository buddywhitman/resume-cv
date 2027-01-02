"""A role is stored once (role_identity.py): which postings count as the same, what ingest does with a copy, and the nightly pass."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import role_identity as R

from db_ready import dsn  # noqa: E402

DSN = dsn()


def post(**kw):
    return {"id": 1, "is_aggregator": False, "location_scope": "india", "location": "Pune", "job_id": "", "target_id": "own", **kw}


class SameRole(unittest.TestCase):
    def test_the_key_ignores_how_a_name_is_written(self):
        self.assertEqual(R.role_key("Acme Technologies Pvt. Ltd.", "Data Engineer (Remote) - Req #R-12345"), R.role_key("ACME technologies", "data engineer"))
        self.assertNotEqual(R.role_key("Acme", "Engineer II"), R.role_key("Acme", "Engineer III"))
        self.assertIsNone(R.role_key("Acme", ""))
        self.assertTrue(-2 ** 63 <= R.role_key("Acme", "x") < 2 ** 63)

    def test_a_repost_yields_to_the_employers_own_role_in_the_same_country(self):
        copy = post(is_aggregator=True, target_id="linkedin")
        self.assertEqual(R.match(copy, [post(id=7)]), (7, "repost"))
        self.assertEqual(R.match({**copy, "location_scope": None}, [post(id=7)]), (7, "repost"))
        self.assertEqual(R.match({**copy, "location_scope": "us"}, [post(id=7)]), (None, None))

    def test_a_repost_of_one_place_yields_to_a_role_open_in_several(self):
        own = post(id=7, location_scope="multiple", location_scopes=["india", "us"])
        copy = post(is_aggregator=True, target_id="linkedin")
        for scope, want in (("us", 7), ("india", 7), (None, 7), ("uk", None)):
            self.assertEqual(R.match({**copy, "location_scope": scope, "location_scopes": [scope] if scope else []}, [own])[0], want, scope)

    def test_a_repost_stands_for_nothing(self):
        self.assertEqual(R.match(post(), [post(id=7, is_aggregator=True)]), (None, None))
        self.assertEqual(R.match(post(is_aggregator=True), [post(id=7, is_aggregator=True)]), (None, None))

    def test_a_role_filed_under_its_job_board_gets_the_employer_its_link_names(self):
        def name(title, link, company="Unstop (Internships)"):
            return R.employer_from_link(company, title, "https://unstop.com/internships/" + link)
        self.assertEqual(name("HR Internship", "hr-internship-innovynex-solutions-private-limited-1903223"), "Innovynex Solutions Private Limited")
        self.assertEqual(name("IT Internship", "it-intern-mrk-vista-1903265"), "Mrk Vista")
        self.assertEqual(name("Founders Office - Operations Intern", "operations-intern-unscene-1902870"), "Unscene")
        self.assertEqual(name("Sales Internship", "sales-internship-sales-mart-1"), "Sales Mart")       # a title word, used once
        for title, link in (("HR Internship", "hr-internship-1903223"), ("Analyst", "something-else-co-12")):
            self.assertEqual(name(title, link), "Unstop (Internships)")                                # says nothing: no guess
        self.assertEqual(name("HR Internship", "hr-internship-acme-1", "Acme Labs"), "Acme Labs")
        self.assertEqual(R.employer_from_link("Unstop", "HR Internship", "https://example.com/internships/hr-internship-acme-1"), "Unstop")

    def test_two_openings_with_one_title_are_two_roles(self):
        """A shop chain hires many "Store Associate"s. Only the same requisition in the same place on another board is a copy."""
        other = dict(target_id="second-board")
        self.assertEqual(R.match(post(job_id="R1", **other), [post(id=7, job_id="R1")]), (7, "copy"))
        for different in (dict(job_id="R2"), dict(job_id=""), dict(job_id="R1", location="Delhi")):
            self.assertEqual(R.match(post(**{**other, **different}), [post(id=7, job_id="R1")]), (None, None), different)
        self.assertEqual(R.match(post(job_id="R1"), [post(id=7, job_id="R1")]), (None, None))        # the same board


class Names(unittest.TestCase):
    """data/employer_names.json: an employer reads the same everywhere, and a board is read once."""
    def setUp(self):
        import json
        import dedupe_roles
        self.fix = dedupe_roles.corrections()
        self.targets = {t["id"]: t for t in json.loads((Path(__file__).parent.parent / "targets.json").read_text(encoding="utf-8"))}

    def test_no_board_still_has_a_name_we_corrected(self):
        self.assertEqual([t["id"] for t in self.targets.values() if t["name"] in self.fix["names"]], [])
        self.assertEqual(set(self.fix["names"]) & set(self.fix["names"].values()), set())           # one step, never a chain

    def test_a_merged_board_is_gone_and_the_one_that_stays_is_read(self):
        for gone, kept in self.fix["boards"].items():
            self.assertNotIn(gone, self.targets)
            self.assertFalse(self.targets[kept].get("unresolvable"), kept)

    def test_a_worldwide_board_is_not_named_after_one_country(self):
        """"Bosch India (RBEI)" stood on 3,429 roles outside India, and a search for Bosch found 11."""
        for tid in ("bosch_india", "intel_india", "micron_india", "infineon", "cohesity-cohesity-careers", "sapitbusinesssysteme"):
            self.assertNotRegex(self.targets[tid]["name"], r"India|\(|Systeme", tid)

    def test_two_halves_of_a_day_add_up(self):
        from dedupe_roles import _add
        self.assertEqual(_add({"us": 2, "in": {"a": 1}}, {"us": 3, "uk": 1, "in": {"a": 4}}), {"us": 5, "uk": 1, "in": {"a": 5}})
        self.assertEqual((_add(None, 3), _add(3, None), _add(None, None)), (3, 3, None))


@unittest.skipUnless(DSN, "needs DATABASE_URL")
class Stored(unittest.TestCase):
    OWN, AGG = "onerole-own", "onerole-agg"

    @classmethod
    def setUpClass(cls):
        import scraper
        cls.S, cls.db = scraper, scraper.DB(DSN)

    def setUp(self):
        self.clean()
        self.addCleanup(self.clean)

    def clean(self):
        with self.db.conn.cursor() as cur:
            cur.execute("DELETE FROM job_sources WHERE target_id LIKE 'onerole-%'")
            cur.execute("DELETE FROM apply_events WHERE clerk_id = 'onerole'")
            cur.execute("DELETE FROM job_roles WHERE job_id IN (SELECT id FROM jobs WHERE target_id LIKE 'onerole-%')")
            cur.execute("DELETE FROM jobs WHERE target_id LIKE 'onerole-%'")

    def job(self, target, url, agg=False, title="Quantum Plumber"):
        j = self.S.JobPosting(target_id=target, company="Onerole Works Ltd", title=title, url=url, location="Pune, India",
                              job_id="", posted_at=None)
        j.location_scope, j.is_aggregator = "india", agg
        j.compute_fingerprint()
        return j

    def test_a_stored_role_gains_its_other_places_and_never_swaps_its_own(self):
        url = "https://jobs.ashbyhq.com/onerole/1"
        def read(location):
            j = self.S.JobPosting(target_id=self.OWN, company="Onerole Works Ltd", title="Quantum Plumber", url=url, location=location, job_id="", posted_at=None)
            j.compute_fingerprint()
            self.db.insert_many([j])
            with self.db.conn.cursor() as cur:
                cur.execute("SELECT location, location_scope, location_scopes FROM jobs WHERE target_id = %s", (self.OWN,))
                rows = cur.fetchall()
            self.assertEqual(len(rows), 1)
            return rows[0]
        self.assertEqual(read(""), ("", "unspecified", []))
        self.assertEqual(read("San Francisco"), ("San Francisco", "us", ["us"]))
        self.assertEqual(read("San Francisco; Bengaluru"), ("San Francisco; Bengaluru", "multiple", ["india", "us"]))
        self.assertEqual(read("Berlin")[0], "San Francisco; Bengaluru", "another main place is not an addition")

    def q(self, sql, *args):
        with self.db.conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall()

    def test_a_repost_is_noted_and_not_stored_until_the_employers_role_closes(self):
        own, copy = self.job(self.OWN, "https://own.test/jobs/1"), self.job(self.AGG, "https://board.test/v/1", agg=True)
        self.assertEqual(self.db.drop_known_roles([own]), [own])
        self.db.insert_many([own])
        self.assertEqual(self.db.drop_known_roles([copy]), [])
        self.assertEqual(self.q("SELECT s.kind, j.target_id FROM job_sources s JOIN jobs j ON j.id = s.job_id WHERE s.target_id = %s", self.AGG),
                         [("repost", self.OWN)])
        self.q("UPDATE jobs SET is_active = FALSE WHERE target_id = %s RETURNING 1", self.OWN)
        self.assertEqual(self.db.drop_known_roles([copy]), [copy])

    def _two(self):
        """A repost stored first, then the employer's own role: what the nightly pass meets."""
        self.db.insert_many([self.job(self.AGG, "https://board.test/v/1", agg=True)])
        self.db.insert_many([self.job(self.OWN, "https://own.test/jobs/1")])
        return dict(self.q("SELECT target_id, id FROM jobs WHERE target_id LIKE 'onerole-%%'"))

    def _nightly(self):
        import psycopg2
        import dedupe_roles
        conn = psycopg2.connect(DSN)
        try:
            return dedupe_roles.run(conn, True, Path(tempfile.gettempdir()))
        finally:
            conn.close()

    def live(self):
        return {r[0] for r in self.q("SELECT target_id FROM jobs WHERE target_id LIKE 'onerole-%%' AND is_active")}

    def test_the_nightly_pass_closes_a_copy_and_its_board_does_not_reopen_it(self):
        self._two()
        self.assertGreaterEqual(self._nightly()["reposts"], 1)
        self.assertEqual(self.live(), {self.OWN})
        import datetime as dt
        copy = self.job(self.AGG, "https://board.test/v/1", agg=True).fingerprint
        self.db.confirm_board(self.AGG, [copy], dt.datetime.now(dt.timezone.utc))
        self.db.touch_seen(self.AGG, [copy])
        self.assertEqual(self.live(), {self.OWN})
        self.q("UPDATE jobs SET is_active = FALSE WHERE target_id = %s RETURNING 1", self.OWN)
        self.db.touch_seen(self.AGG, [copy])                    # the employer's own is gone: the copy is all there is
        self.assertEqual(self.live(), {self.AGG})

    def test_the_nightly_pass_names_a_role_stored_under_its_job_board(self):
        self.db.insert_many([self.job(self.AGG, "https://board.test/v/1", agg=True)])
        link = "https://unstop.com/internships/data-engineer-onerole-labs-77"
        self.q("UPDATE jobs SET company = 'Unstop (Internships)', title = 'Data Engineer', url = %s WHERE target_id = %s RETURNING 1", link, self.AGG)
        self.assertGreaterEqual(self._nightly()["named"], 1)
        self.assertEqual(self.q("SELECT company FROM jobs WHERE url = %s", link), [("Onerole Labs",)])
        self.assertEqual(self._nightly()["named"], 0)

    def test_a_corrected_employer_gets_one_name_with_its_history(self):
        import dedupe_roles
        names = {"Onerole India (Lab)": "Onerole"}
        def clean():
            with self.db.conn.cursor() as cur:
                for t, c in (("company_daily", "company"), ("panel_steps", "company"), ("tracked_companies", "company"),
                             ("company_entities", "raw_company"), ("company_entity_versions", "raw_company")):
                    cur.execute(f"DELETE FROM {t} WHERE {c} LIKE 'Onerole%'")
                cur.execute("DELETE FROM board_seen WHERE target_id LIKE 'onerole-%'")
        clean(); self.addCleanup(clean)
        self.db.insert_many([self.job(self.OWN, "https://own.test/1"), self.job(self.AGG, "https://own.test/2", title="Pipe Fitter")])
        with self.db.conn.cursor() as cur:
            cur.execute("UPDATE jobs SET company = 'Onerole India (Lab)', last_seen_at = '2026-12-01' WHERE target_id LIKE 'onerole-%'")
            cur.execute("INSERT INTO board_seen (target_id, seen_at, listed) VALUES (%s, '2026-12-30', 1)", (self.AGG,))
            cur.execute("""INSERT INTO company_daily (snapshot_date, company, open_roles, opened, by_country, observed, read_state) VALUES
                           ('2026-12-01', 'Onerole India (Lab)', 30, 3, '{"us": 20, "india": 10}', TRUE, 'read'),
                           ('2026-12-02', 'Onerole India (Lab)', 31, 1, '{"us": 31}', TRUE, 'read'),
                           ('2026-12-02', 'Onerole', 4, 1, '{"us": 1, "uk": 3}', FALSE, 'failed')""")
            cur.execute("INSERT INTO tracked_companies (clerk_id, company) VALUES ('onerole', 'Onerole India (Lab)'), "
                        "('onerole2', 'Onerole India (Lab)'), ('onerole2', 'Onerole')")
            cur.execute("""INSERT INTO company_entity_versions (raw_company, knowledge_ts, ticker) VALUES
                           ('Onerole India (Lab)', '2026-09-01', 'ONE'), ('Onerole', '2026-12-20', 'ONE'), ('Onerole India (Lab)', '2026-12-25', 'X')""")
        conn = self.db.conn; was, conn.autocommit = conn.autocommit, False
        try:
            self.assertEqual(dedupe_roles.join_boards(conn, True, {self.AGG: self.OWN}, {self.OWN: "Onerole"}), 1)
            self.assertEqual(dedupe_roles.rename_employers(conn, False, names), 1)
            self.assertEqual(dedupe_roles.rename_employers(conn, True, names), 1)
            self.assertEqual(dedupe_roles.rename_employers(conn, True, names), 0)
        finally:
            conn.rollback(); conn.autocommit = was
        self.assertEqual(self.q("SELECT DISTINCT company, target_id FROM jobs WHERE target_id LIKE 'onerole-%%'"), [("Onerole", self.OWN)])
        self.assertEqual(self.q("SELECT last_seen_at::date::text FROM jobs WHERE target_id = %s ORDER BY 1", self.OWN), [("2026-12-01",), ("2026-12-30",)])
        self.assertEqual(self.q("SELECT snapshot_date::text, company, open_roles, opened, by_country, observed, read_state FROM company_daily "
                                "WHERE company LIKE 'Onerole%%' ORDER BY 1"),
                         [("2026-12-01", "Onerole", 30, 3, {"us": 20, "india": 10}, True, "read"),
                          ("2026-12-02", "Onerole", 35, 2, {"us": 32, "uk": 3}, True, "read")])
        self.assertEqual(self.q("SELECT clerk_id FROM tracked_companies WHERE company = 'Onerole' ORDER BY 1"), [("onerole",), ("onerole2",)])
        self.assertEqual(self.q("SELECT knowledge_ts::date::text, ticker FROM company_entity_versions WHERE raw_company = 'Onerole' ORDER BY 1"),
                         [("2026-09-01", "ONE"), ("2026-12-20", "ONE")])

    def test_a_copy_somebody_clicked_is_left_alone(self):
        ids = self._two()
        self.q("INSERT INTO apply_events (clerk_id, job_id, surface) VALUES ('onerole', %s, 'test') RETURNING 1", ids[self.AGG])
        self._nightly()
        self.assertEqual(self.live(), {self.OWN, self.AGG})

    def test_every_table_it_asks_about_people_exists(self):
        import dedupe_roles
        for t in dedupe_roles.PERSONAL:
            self.assertTrue(self.q("SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = 'job_id'", t), t)


if __name__ == "__main__":
    unittest.main()
