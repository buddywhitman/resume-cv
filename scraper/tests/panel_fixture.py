"""A small, invented market in a Postgres schema of its own: 24 listed names over 120 days.

Used by the suites that need the real SQL. Every company is made up. `Market(conn)` builds it and
`drop()` removes it; the search path keeps the module under test inside the schema."""
import datetime as dt
import json
import math
import random

from psycopg2.extras import execute_values

import db_schema
import entities

SCHEMA = "t_panel_fixture"
SECTORS = ("Industrials", "Financials")


class Market:
    def __init__(self, conn, names: int = 24, days: int = 120, seed: int = 5):
        self.conn, self.r = conn, random.Random(seed)
        with conn.cursor() as cur:
            cur.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE; CREATE SCHEMA {SCHEMA}; SET search_path TO {SCHEMA}, public;")
            cur.execute(db_schema.JOBS_FULL_SCHEMA_SQL)
            cur.execute(entities.SCHEMA_SQL)
            cur.execute("SELECT CURRENT_DATE")
            self.today = cur.fetchone()[0]
            ents, rows, jobs = [], [], []
            for i in range(names):
                t = f"DEMO{i:02d}"
                for co in ([f"Demo {i:02d} Holdings"] if i % 3 else [f"Demo {i:02d} Holdings", f"Demo {i:02d} Services"]):
                    ents.append((co, f"Demo {i:02d}", t, "NYSE", "US", "test", SECTORS[i % 2]))
                    size = math.exp(self.r.uniform(math.log(60), math.log(3000)))
                    lvl = round(size)
                    jobs.append((f"fx-{co}", f"fx-{i}", co, "Field Engineer", f"https://example.com/{co}", self.at(days + 60)))
                    for back in range(days, -1, -1):
                        o, c = self.flow(size * .03), self.flow(lvl * .03)
                        lvl = max(0, lvl + o - c)
                        rows.append(self.row(back, co, lvl, o, c, back != 0 and self.r.random() > .97))
            execute_values(cur, "INSERT INTO company_entities (raw_company, canonical, ticker, exchange, country, method, sector) VALUES %s", ents)
            execute_values(cur, "INSERT INTO jobs (fingerprint, target_id, company, title, url, scraped_at, is_active, last_seen_at) VALUES %s",
                           [j + (True, dt.datetime.now(dt.timezone.utc)) for j in jobs])
            execute_values(cur, "INSERT INTO company_daily (snapshot_date, company, open_roles, opened, closed, by_country, by_city, "
                                "by_seniority, by_function, observed) VALUES %s", rows, page_size=2000)
            execute_values(cur, "INSERT INTO target_health (target_id, name, scrape_method, last_run_at, status) VALUES %s",
                           [(f"fx-{i}", f"Demo {i:02d}", "greenhouse_api", self.at(1), "ok") for i in range(names)])
            execute_values(cur, "INSERT INTO panel_coverage (snapshot_date, targets_total, companies_observed) VALUES %s",
                           [(self.today - dt.timedelta(days=b), names, names) for b in range(days + 1)])
        conn.commit()
        self.clear()

    def clear(self):
        import intel
        intel._UNIVERSE_MEMO.clear(), intel._BOARDS_MEMO.clear(), intel._NB_CACHE.clear()
        intel._SOURCES_MEMO.clear(), intel._SHARED_MEMO.clear()

    def at(self, back):
        return dt.datetime.combine(self.today - dt.timedelta(days=back), dt.time(9), tzinfo=dt.timezone.utc)

    def flow(self, lam):
        return max(0, round(self.r.gauss(lam, math.sqrt(max(lam, .1)))))

    def row(self, back, co, lvl, o=0, c=0, unread=False):
        lead = lvl // 25
        return (self.today - dt.timedelta(days=back), co, lvl, o, c, json.dumps({"us": lvl}), json.dumps({"new york": lvl}),
                json.dumps({"lead_exec": lead, "mid": lvl - lead}), json.dumps({"engineering": lvl // 2, "sales": lvl - lvl // 2}), not unread)

    def run(self, sql, *args):
        with self.conn.cursor() as cur:
            cur.execute(sql, args)
            out = cur.fetchall() if cur.description else None
        self.conn.commit()
        self.clear()
        return out

    def drop(self):
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        self.conn.commit()
        self.clear()
