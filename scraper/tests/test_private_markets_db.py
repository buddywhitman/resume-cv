"""Private-markets answers that read the daily panel, against Postgres.

Each run works in its own schema (copies of the real tables' definitions), so it neither reads nor
writes whatever the database holds. Needs a reachable Postgres (DATABASE_URL / .env)."""
import datetime as dt
import json
import os
import sys
import time
import unittest
from unittest import mock

import psycopg2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import company_events  # noqa: E402
import intel  # noqa: E402
import intel_alerts  # noqa: E402
import labour_market as lm  # noqa: E402
import memos  # noqa: E402
from tests import test_labour_market as T  # noqa: E402

SCHEMA = f"pm_test_{os.getpid()}"
TABLES = ("jobs", "company_daily", "panel_coverage", "target_health", "company_entities",
          "target_reads", "panel_steps", "panel_versions", "market_series_daily", "email_suppressions")      # the last five where the database has them
TODAY = dt.datetime.now(dt.timezone.utc).date()


def connect():
    try:
        return psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"), connect_timeout=5)
    except psycopg2.Error as e:
        raise unittest.SkipTest(f"no database configured: {e}")


class PanelCase(unittest.TestCase):
    """A schema with a daily panel of 100 days; `company()` writes one employer into it."""

    def setUp(self):
        self.conn = connect()
        self.addCleanup(self.drop)
        with self.conn.cursor() as cur:
            cur.execute(f"CREATE SCHEMA {SCHEMA}")
            for t in TABLES:
                cur.execute(f"SELECT to_regclass('public.{t}')")
                if cur.fetchone()[0]:
                    cur.execute(f"CREATE TABLE {SCHEMA}.{t} (LIKE public.{t} INCLUDING DEFAULTS INCLUDING INDEXES)")
            cur.execute(f"SET search_path TO {SCHEMA}")
            cur.execute("CREATE VIEW jobs_now AS SELECT * FROM jobs")
            for i in range(100):
                cur.execute("INSERT INTO panel_coverage (snapshot_date, companies_observed) VALUES (%s, 100)", (self.day(i),))
        self.conn.commit()
        self._now, T.NOW = T.NOW, time.time()
        for c in (lm._GROWTH, intel._NB_CACHE):
            c.clear()
        self.n = 0

    def drop(self):
        T.NOW = getattr(self, "_now", T.NOW)
        for c in (lm._GROWTH, intel._NB_CACHE):
            c.clear()
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        self.conn.commit()
        self.conn.close()

    @staticmethod
    def day(ago):
        return TODAY - dt.timedelta(days=ago)

    def company(self, name, roles=20, **by_day):
        """`roles` is a number or f(days ago); by_skill= / by_country= etc. are f(days ago) -> dict."""
        observed = by_day.pop("observed", lambda a: True)
        flow = by_day.pop("flow", lambda a: (0, 0))
        with self.conn.cursor() as cur:
            for a in range(99, -1, -1):
                n = roles(a) if callable(roles) else roles
                o, c = flow(a)
                cols = {k: json.dumps(f(a)) for k, f in by_day.items()}
                cur.execute(f"INSERT INTO company_daily (snapshot_date, company, open_roles, opened, closed, observed"
                            f"{''.join(', ' + k for k in cols)}) VALUES (%s,%s,%s,%s,%s,%s{',%s' * len(cols)})",
                            (self.day(a), name, n, o, c, observed(a), *cols.values()))
        self.conn.commit()

    def job(self, company, title, first, last=0, active=True, **kw):
        """A `jobs` row first seen `first` days ago and last seen `last` days ago. Returns its index row."""
        self.n += 1
        with self.conn.cursor() as cur:
            cur.execute("""INSERT INTO jobs (id, fingerprint, target_id, company, title, url, scraped_at, last_seen_at, is_active,
                                             tech_stack, location, location_scope, category_path, role_type)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (self.n, str(self.n), kw.get("target", company), company, title, f"https://x/{self.n}",
                         dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=first),
                         dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=last), active, list(kw.get("skills", ())),
                         kw.get("loc", "Austin, US"), kw.get("scope", "us"), kw.get("cat", "engineering/software"), kw.get("rt", "mid")))
        self.conn.commit()
        return T.job(self.n, company, title=title, age_days=first, skills=kw.get("skills", ()), scope=kw.get("scope", "us"))


class RadarEntrants(PanelCase):
    def radar(self, rows, **kw):
        # every employer also has an old, unrelated role: its board is not new to us
        base = [T.job(900 + i, c, title="Welder", age_days=99, scope="us") for i, c in enumerate({r[1] for r in rows})]
        ctx = T.build(rows + base)
        return lm.lm_radar(ctx, self.conn, T.q(**{"min_matches": "1", **kw}))

    def test_a_returning_employer_is_not_an_entrant_by_tag(self):
        self.company("Backagain", by_skill=lambda a: {"vllm": 1} if 40 < a < 70 or a < 6 else {"python": 1})
        self.company("Firsttime", by_skill=lambda a: {"vllm": 1} if a < 6 else {"python": 1})
        self.company("Elsewhere", by_skill=lambda a: {"vllm": 9})             # the tagger knew the skill all along
        rows = [self.job("Backagain", "ML Engineer", 5, skills=["vllm"]), self.job("Firsttime", "ML Engineer", 5, skills=["vllm"])]
        r = self.radar(rows, kw="vllm")
        self.assertEqual([(e["company"], e["matching_roles"], e["basis"]) for e in r["entrants"]], [("Firsttime", 1, "tag")])
        self.assertEqual(self.radar(rows, kw="vllm", min_matches="2")["entrants"], [])
        self.assertIsNone(r["entrants_blank"])

    def test_a_phrase_is_checked_against_closed_titles(self):
        for c in ("Backagain", "Firsttime"):
            self.company(c)
        self.job("Backagain", "Senior Battery Chemist", 80, last=45, active=False)
        rows = [self.job("Backagain", "Battery Chemist", 5), self.job("Firsttime", "Battery Chemist", 5)]
        r = self.radar(rows, kw="battery chemist")
        self.assertEqual([(e["company"], e["basis"]) for e in r["entrants"]], [("Firsttime", "title")])

    def test_an_employer_not_read_at_both_ends_is_left_out(self):
        self.company("Unread", observed=lambda a: a < 20)
        self.company("Known", by_skill=lambda a: {"vllm": 1})
        self.assertEqual(self.radar([self.job("Unread", "ML Engineer", 5, skills=["vllm"])], kw="vllm")["entrants"], [])

    def test_five_hundred_names_and_a_comma(self):
        self.company("Acme, Inc.", roles=lambda a: 40 if a > 20 else 20)
        rows = [self.job("Acme, Inc.", "ML Engineer", 90, skills=["python"])]
        names = "\n".join(["Acme, Inc."] + [f"Nobody {i}" for i in range(499)])
        r = lm.lm_radar(T.build(rows), self.conn, {"companies_nl": [names], "kw": ["python"]})
        self.assertEqual([(c["company"], c["in_portfolio"]) for c in r["contracting"]], [("Acme, Inc.", True)])


class CompanyRecord(PanelCase):
    def record(self, rows, name, **kw):
        return lm.lm_company(T.build(rows), self.conn, T.q(company=name, **kw))

    def test_an_unread_day_is_a_gap_and_a_closed_board_a_step(self):
        self.company("Acme", roles=lambda a: 30, observed=lambda a: a not in (20, 21))
        rows = [self.job("Acme", "Data Engineer", 80, skills=["python"])]
        r = self.record(rows, "Acme")
        gaps = [p["d"] for p in r["line"] if p["level"] is None]
        self.assertEqual(gaps, [self.day(21).isoformat(), self.day(20).isoformat()])
        self.assertEqual((r["roles"], r["change_30d"]["change"], r["reading_since"]), (1, 0.0, self.day(99).isoformat()))

    def test_a_change_across_a_source_event_is_blank_with_its_reason(self):
        self.company("Swap", roles=lambda a: 30 if a > 10 else 150)
        self.job("Swap", "Old role", 120)
        for i in range(3):
            self.job("Swap", f"New board role {i}", 10, target="swap-2")
        rows = [self.job("Swap", "Data Engineer", 85)]
        r = self.record(rows, "Swap")
        self.assertEqual((r["change_30d"]["change"], r["change_30d"]["flag"]), (None, "new_board"))
        self.assertEqual([m["kind"] for m in r["source_marks"]], ["new_board"])
        self.assertEqual([e["type"] for e in r["events"]], [])

    def test_the_list_behind_a_number_has_that_many_rows(self):
        self.company("Cutco", roles=lambda a: 40 if a > 4 else 20, flow=lambda a: (0, 20) if a == 4 else (0, 0))
        rows = [self.job("Cutco", f"Role {i}", 80) for i in range(20)]
        for i in range(20):
            self.job("Cutco", f"Gone {i}", 80, last=4, active=False)
        r = self.record(rows, "Cutco")
        ev = r["events"][0]
        self.assertEqual((ev["type"], ev["postings"]["n"]), ("mass_removal", 20))
        q = {k: v for k, v in ev["postings"].items() if k not in ("set", "n")}
        p = self.record(rows, "Cutco", postings="closed", **q)["postings"]
        self.assertEqual((p["total"], len(p["rows"]), p["open"]), (20, 20, 0))
        self.assertEqual(self.record(rows, "Cutco", postings="open")["postings"]["total"], r["roles"])
        with self.assertRaises(ValueError):
            self.record(rows, "Cutco", postings="closed", **{"from": "yesterday"})

    def test_a_rotating_feed_hides_days_open_and_reposts(self):
        self.company("Spin")
        for i in range(12):
            self.job("Spin", "Same title", 40 - i, last=40 - i, active=False)
        r = self.record([self.job("Spin", "Data Engineer", 85)], "Spin")
        self.assertEqual((r["days_open"]["median"], r["days_open"]["withheld"], r["stuck"]["withheld"]), (None, "rotates", "rotates"))
        self.assertNotIn("reposts", r["stuck"])

    def test_reposts_and_stuck_roles(self):
        self.company("Slow")
        self.job("Slow", "Finance Director", 70, last=30, active=False)
        rows = [self.job("Slow", "Finance Director", 20), self.job("Slow", "Welder", 75)]
        st = self.record(rows, "Slow")["stuck"]
        self.assertEqual([(x["title"], x["times"]) for x in st["reposts"]], [("Finance Director", 1)])
        self.assertEqual((st["over_60d"], st["rows"][0]["title"], st["rows"][0]["at_least"]), (1, "Welder", False))

    def test_a_near_name_is_offered_not_picked(self):
        self.company("Swiggy")
        with self.assertRaisesRegex(LookupError, "Did you mean Swiggy"):
            self.record([self.job("Swiggy", "Data Engineer", 80)], "Swigy")


class Events(PanelCase):
    """company_events.refresh over the panel, lm_changes and the weekly email that read it."""

    def cutco(self, name="Cutco", ago=3):
        self.company(name, roles=lambda a: 40 if a > ago else 20, flow=lambda a: (0, 20) if a == ago else (0, 0))
        return self.job(name, "Data Engineer", 80)

    def stored(self):
        with self.conn.cursor() as cur:
            cur.execute("SELECT company, type, event_date FROM company_events ORDER BY 1, 2, 3")
            return cur.fetchall()

    def test_the_streamed_series_is_the_one_intel_serves(self):
        self.company("Acme", roles=lambda a: 30 + a % 5 if a > 10 else 200, flow=lambda a: (1, 1), observed=lambda a: a != 30)
        self.job("Acme", "Old", 120)
        self.job("Acme", "New board", 20, target="acme-2")
        with self.conn.cursor() as cur:
            cur.execute("SELECT snapshot_date, open_roles, opened, closed, observed FROM company_daily WHERE company = 'Acme' ORDER BY 1")
            mine = company_events.build_series(cur.fetchall(), {self.day(20)})
        theirs = intel.series(self.conn, ["Acme"], 120)["series"]
        for k in ("d", "index", "level", "opened", "new_boards", "coverage_steps"):
            self.assertEqual([r[k] for r in mine], [r[k] for r in theirs], k)

    def test_events_are_stored_once_and_never_across_a_source_change(self):
        self.cutco()
        self.cutco("Boardbreak")
        self.job("Boardbreak", "New board", 3, target="b-2")
        self.company("Tiny", roles=lambda a: 12 if a > 3 else 2, flow=lambda a: (0, 10) if a == 3 else (0, 0))
        out = company_events.refresh(self.conn)
        self.assertEqual(self.stored(), [("Cutco", "mass_removal", self.day(3))])
        self.assertEqual((out["companies"], out["stored"]), (2, 1))          # Tiny never held 20 roles
        self.assertGreater(out["rows"], 0)
        self.assertEqual(company_events.refresh(self.conn)["stored"], 0)
        self.assertEqual(len(self.stored()), 1)

    def test_a_day_when_everyone_loses_postings_is_our_reader(self):
        with mock.patch.object(company_events, "CROWD_MIN", 2):
            for i in range(3):
                self.cutco(f"Cut {i}")
            out = company_events.refresh(self.conn)
        self.assertEqual((out["dropped"], self.stored()), (3, []))

    def changes(self, rows, names, **kw):
        return lm.lm_changes(T.build(rows), self.conn, {"companies_nl": ["\n".join(names)], **T.q(**kw)})

    def test_changes_reads_the_table(self):
        rows = [self.cutco()]
        self.company("Steady")
        rows.append(self.job("Steady", "Welder", 80))
        before = self.changes(rows, ["Cutco", "Steady"])
        self.assertEqual((before["events"], before["events_blank"]), ([], "not_built"))
        company_events.refresh(self.conn)
        with mock.patch.object(intel, "series", side_effect=AssertionError("a request computed a series")):
            r = self.changes(rows, ["cutco", "Steady", "Nobody"])
        e = r["events"][0]
        self.assertEqual((len(r["events"]), e["company"], e["group"], e["basis"]["closed_7d"]), (1, "Cutco", "question", 20))
        self.assertEqual((r["companies"]["matched"], r["companies"]["read"], r["counts"]["not_covered"]), (2, 2, 1))
        self.assertEqual(r["movers"]["down"][0]["before"], 40)
        self.assertEqual(len(e["weekly"]), 8)
        quiet = self.changes(rows, ["Cutco"], days="2")
        self.assertEqual((quiet["events"], quiet["last_event"]["type"]), ([], "mass_removal"))

    def test_the_weekly_email(self):
        self.cutco()
        self.company("Steady")
        doc = {"persona_prefs": {"vc": {"portfolio": ["cutco", "Steady"]}}}
        with self.conn.cursor() as cur:
            cur.execute("CREATE TABLE users (clerk_id TEXT, email TEXT)")
            cur.execute("INSERT INTO users VALUES ('u1', 'a@example.com'), ('u2', 'b@example.com')")
            cur.execute(intel.SETTINGS_SCHEMA_SQL)
            for u, d in (("u1", doc), ("u2", {"persona_prefs": {"vc": {"portfolio": ["Steady"]}}})):
                cur.execute("INSERT INTO intel_user_settings (clerk_id, settings) VALUES (%s, %s)", (u, json.dumps(d)))
        self.conn.commit()
        company_events.refresh(self.conn)
        sent, now = [], dt.datetime.now(dt.timezone.utc)
        send = lambda to, subject, text, html, headers=None: sent.append((to, subject, text))      # noqa: E731
        with mock.patch("email_unsubscribe.is_unsubscribed", return_value=False):
            for day in (0, 1, 8, 13):                          # daily job, over a fortnight
                intel_alerts.deliver(self.conn, now=now + dt.timedelta(days=day), send=True, sender=send)
        self.assertEqual([s[0] for s in sent], ["a@example.com"])          # once, and nobody with a quiet week
        self.assertEqual(sent[0][1], "1 change in your portfolio")
        self.assertIn("Cutco", sent[0][2])
        self.assertIn("20 of 40 postings gone in 7 days", sent[0][2])
        self.assertNotIn("layoff", sent[0][2].lower())


class Memos(PanelCase):
    def setUp(self):
        super().setUp()
        with self.conn.cursor() as cur:
            cur.execute(memos.SCHEMA_SQL)
        self.conn.commit()
        self.rows = []
        for n in ("Target", "Sister", "Rival", "Other"):
            self.company(n)
            self.rows += [self.job(n, f"Engineer {i}", 80, skills=["python"], loc="austin") for i in range(3)]

    def fetch(self, sub, q):
        try:
            return 200, lm.ENDPOINTS[sub](T.build(self.rows), self.conn, q)
        except LookupError as e:
            return 404, {"error": str(e)}

    def make(self, body, who="u1", org="fund", avoid=frozenset({"sister"})):
        return memos.create(self.conn, self.fetch, who, body, org, 0, avoid)["slug"]

    def test_the_snapshot_stays_and_the_live_view_moves(self):
        slug = self.make({"company": "Target", "note": "<b>IC</b> on Monday"})
        memo, state = memos.load(self.conn, slug)
        before = memos.render(memo)[2]
        self.rows.append(self.job("Target", "Brand New Role", 1))
        again = memos.render(memos.load(self.conn, slug)[0])[2]
        live = memos.render(memo, memos.gather(self.fetch, memo["spec"]))[2]
        self.assertEqual((state, before), ("open", again))
        self.assertIn("As of ", before)
        self.assertNotIn("Brand New Role", before)
        self.assertIn("Brand New Role", live)
        self.assertIn("class='stamp live'>Live", live)
        self.assertIn("&lt;b&gt;IC&lt;/b&gt;", before)
        self.assertIn("What this cannot tell you", before)
        self.assertNotIn("target", slug)

    def test_another_portfolio_company_is_only_named_when_picked(self):
        page = lambda slug: memos.render(memos.load(self.conn, slug)[0])[2]      # noqa: E731
        auto = page(self.make({"company": "Target"}))
        self.assertIn("Rival", auto)
        self.assertNotIn("Sister", auto)
        self.assertIn("Sister", page(self.make({"company": "Target", "peers": ["Sister"]})))
        alone = memos.load(self.conn, self.make({"company": "Target", "peers": []}))[0]
        self.assertNotIn("Rival", memos.render(alone)[2])
        self.assertNotIn("Rival", memos.render(alone, memos.gather(self.fetch, alone["spec"]))[2])

    def test_only_the_maker_or_an_admin_can_change_a_link(self):
        slug = self.make({"company": "Target", "days": 7})
        for who, org, admin in (("u2", "fund", False), ("u2", "elsewhere", True), ("u2", None, True)):
            with self.assertRaises(memos.Refused):
                memos.change(self.conn, slug, who, org, admin, revoke=True)
        memos.change(self.conn, slug, "u2", "fund", True, days=90)
        self.assertEqual(memos.load(self.conn, slug)[1], "open")
        memos.change(self.conn, slug, "u1", None, False, revoke=True)
        self.assertEqual(memos.load(self.conn, slug), (None, "revoked"))
        self.assertEqual(memos.gone("revoked")[0], 410)
        self.assertEqual([m["state"] for m in memos.listing(self.conn, "u1", "fund", False)], ["revoked"])
        self.assertEqual(memos.listing(self.conn, "u2", "fund", False), [])

    def test_an_expired_link_is_gone(self):
        slug = memos.create(self.conn, self.fetch, "u1", {"companies": ["Target", "Rival"], "title": "Fund II", "days": 7}, None,
                            now=dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=8))["slug"]
        self.assertEqual(memos.load(self.conn, slug), (None, "expired"))
        self.assertEqual((memos.gone("expired")[0], memos.load(self.conn, "memo-nothere")[1], memos.gone("missing")[0]), (410, "missing", 404))
        with self.assertRaises(ValueError):
            self.make({"company": "Target", "companies": ["Rival"]})
        with self.assertRaises(ValueError):
            self.make({"company": "Target", "days": 3650})


class GrowthSlices(PanelCase):
    def test_one_country_is_measured_on_its_own(self):
        self.company("Acme", roles=lambda a: 100 if a > 10 else 120,
                     by_country=lambda a: {"india": 20 if a > 10 else 40, "us": 80})
        whole, india = lm.growth_map(self.conn, 30), lm.growth_map(self.conn, 30, ("country", "india"))
        self.assertEqual((whole["map"]["Acme"], india["map"]["Acme"]), ((100, 120), (20, 40)))

    def test_a_retag_is_not_growth(self):
        self.company("Acme", roles=100, by_function=lambda a: {"engineering": 20 if a > 10 else 60})
        g = lm.growth_map(self.conn, 30, ("function", "engineering"))
        self.assertEqual(lm.growth_for(g, ["Acme"]), (None, "retagged"))

    def test_weekly_opened_and_closed(self):
        self.company("Acme", flow=lambda a: (2, 1))
        r = lm.panel_weekly(self.conn, {}, ["Acme"])
        self.assertEqual((set(r["values"]), set(r["closed"])), ({14}, {7}))
        self.assertGreaterEqual(r["weeks"][0], r["since"])
        capped = lm.panel_weekly(self.conn, {"_hist": ["30"]}, ["Acme"])
        self.assertLessEqual(len(capped["weeks"]), 4)


if __name__ == "__main__":
    unittest.main()
