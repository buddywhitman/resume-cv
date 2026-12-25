import unittest
import json

import hiring_index as hx


def snap():
    pts = [{"d": f"2026-12-{i:02d}", "index": 100 + i * 0.1, "level": 1000 + i} for i in range(1, 13)]
    mv = {"surges": [{"group": "Acme", "key": "Acme", "before": 100, "after": 150, "pct": 50.0}],
          "declines": [{"group": "Beta", "key": "Beta", "before": 200, "after": 120, "pct": -40.0}]}
    sk = {"emerging": [{"skill": "rust", "share_now_pct": 1.2, "share_change_pts": 0.3}],
          "declining": [{"skill": "jquery", "share_now_pct": 0.4, "share_change_pts": -0.2}], "new": []}
    return {"as_of": "2026-12-12", "index": 101.2, "level": 1012, "chg": {"7": 0.8, "30": None, "90": None},
            "series": pts, "method": "Same-store.",
            "companies_movers": {"7": mv, "30": mv},
            "countries": {"7": mv, "30": {"surges": [{"key": "India", "before": 10, "after": 12, "pct": 20.0}], "declines": []}},
            "cities": {}, "skills": {"7": sk, "30": sk}, "sectors": [], "vendors": {}}


def daily(n, missing=(), step=0.5, end="2026-12-24"):
    import datetime as dt
    last = dt.date.fromisoformat(end)
    days = [last - dt.timedelta(days=i) for i in range(n - 1, -1, -1)]
    return [{"d": d.isoformat(), "index": round(100 + i * step, 2), "level": 1000}
            for i, d in enumerate(days) if d.isoformat() not in missing]


class ChangeWindowTests(unittest.TestCase):
    """#865: 7, 30 and 90 days mean 7, 30 and 90 days."""

    def test_base_is_exactly_the_window_away(self):
        pts = daily(100)
        for w, base in ((7, "2026-12-17"), (30, "2026-11-24"), (90, "2026-09-25")):
            c = hx.change_over(pts, w)
            self.assertEqual(c["base_date"], base)
            b = next(p["index"] for p in pts if p["d"] == base)
            self.assertEqual(c["change_pct"], round((pts[-1]["index"] / b - 1) * 100, 2))

    def test_a_missing_day_falls_back_to_the_day_before_it(self):
        pts = daily(100, missing=("2026-12-17", "2026-11-24", "2026-09-25"))
        self.assertEqual([hx.change_over(pts, w)["base_date"] for w in (7, 30, 90)],
                         ["2026-12-16", "2026-11-23", "2026-09-24"])

    def test_more_than_three_days_of_slack_is_no_base(self):
        gone = tuple(f"2026-12-{d}" for d in range(14, 18))
        self.assertIsNone(hx.change_over(daily(100, missing=gone), 7)["change_pct"])
        self.assertEqual(hx.change_over(daily(100, missing=gone[1:]), 7)["base_date"], "2026-12-14")

    def test_short_history_is_none_not_the_longest_available(self):
        c = hx.changes(daily(30))              # 29 days of gap
        self.assertIsNotNone(c["chg"]["7"])
        self.assertIsNone(c["chg"]["30"])
        self.assertEqual(c["chg_base"]["30"], {"d": None, "index": None})
        self.assertIsNone(hx.change_over([], 7)["change_pct"])

    def _snap(self):
        pts = daily(100)
        return {**snap(), "as_of": pts[-1]["d"], "index": pts[-1]["index"], "series": pts, **hx.changes(pts)}

    def test_published_json_reproduces_every_change(self):
        d = json.loads(hx.to_json(self._snap()))
        at = {p["d"]: p["index"] for p in d["series"]}
        self.assertEqual(sorted(d["change_pct"]), ["30", "7", "90"])
        for w, pct in d["change_pct"].items():
            b = d["change_base"][w]
            self.assertEqual(at[b["d"]], b["index"])
            self.assertEqual(round((at[d["as_of"]] / at[b["d"]] - 1) * 100, 2), pct)
        self.assertEqual(d["corrections"][-1]["date"], "2026-12-25")

    def test_base_dates_and_the_correction_are_printed_everywhere(self):
        s = self._snap()
        page, md, rows = hx.render(s, "https://x")["body"], hx.to_markdown(s), hx.to_csv(s).splitlines()
        for text in (page, md):
            for d in ("2026-12-17", "2026-11-24", "2026-09-25", "Correction, 2026-12-25"):
                self.assertIn(d, text)
        self.assertIn("index,Employed Hiring Index,7,up", rows[1])
        self.assertTrue(rows[1].endswith(",2026-12-17"))

    def test_word_matches_the_corrected_number(self):
        for step, word in ((0.5, "rose"), (-0.3, "fell"), (0.001, "was flat")):
            pts = daily(100, step=step)
            text = hx.commentary({**snap(), "series": pts, "index": pts[-1]["index"], **hx.changes(pts)})[0]
            self.assertIn(f"employers {word} over the last 7 days", text)

    def test_a_snapshot_saved_by_older_code_is_corrected_on_load(self):
        saved = {**self._snap(), "chg": {"7": 0.07, "30": 11.53, "90": 15.23}}

        class Cur:
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def execute(self, *a): pass
            def fetchone(self): return (saved,)

        class Conn:
            def cursor(self): return Cur()
        self.assertEqual(hx._load(Conn())["chg"], hx.changes(saved["series"])["chg"])

    def test_the_series_reaches_the_longest_base(self):
        self.assertGreaterEqual(hx.HISTORY_DAYS, max(hx.CHANGE_WINDOWS) + hx.BASE_SLACK_DAYS)


class HiringIndexTests(unittest.TestCase):
    def test_commentary_never_says_layoff_as_fact(self):
        text = " ".join(hx.commentary(snap()))
        self.assertIn("Acme", text)
        self.assertIn("not a layoff", text)
        self.assertNotIn("predict", text.lower())

    def test_render_seo_shape(self):
        page = hx.render(snap(), "https://jobs.guaqai.me")
        self.assertLessEqual(len(page["title"]), 60)
        self.assertTrue(25 <= len(page["description"]) <= 160)
        self.assertEqual(page["body"].count("<h1"), 1)
        self.assertEqual(page["canonical"], "https://jobs.guaqai.me/index")
        self.assertEqual(sorted(b["@type"] for b in page["jsonld"]), ["BreadcrumbList", "Dataset", "FAQPage", "WebPage"])

    def test_missing_change_renders_na(self):
        self.assertIn("n/a", hx.render(snap(), "https://x")["body"])

    def test_feeds(self):
        import json
        self.assertEqual(json.loads(hx.to_json(snap()))["as_of"], "2026-12-12")
        self.assertIn("Employed Hiring Index", hx.to_markdown(snap()))

    def test_rss_and_llms(self):
        self.assertIn("<rss", hx.to_rss(snap(), "https://x"))
        self.assertIn("/index.md", hx.llms_lines("https://x"))

    def test_country_scope_is_named(self):
        self.assertEqual(hx.place("us"), "United States")
        self.assertEqual(hx.place("Atlantis"), "Atlantis")
        self.assertIn("United States", hx.render(
            {**snap(), "countries": {"7": snap()["countries"]["7"], "30": {"surges": [{"key": "us", "before": 5, "after": 6, "pct": 20.0}], "declines": []}}},
            "https://x")["body"])

    def test_teaser_links_to_the_index(self):
        h = hx.teaser(snap())
        self.assertIn('href="/index"', h)
        self.assertIn("101.2", h)

    def _series(self, months):
        out = []
        v = 100.0
        for m, n in months:
            for d in range(1, n + 1):
                v += 0.1
                out.append({"d": f"{m}-{d:02d}", "index": round(v, 2), "level": 1000})
        return out

    def test_month_issue_needs_a_full_enough_month(self):
        s = self._series([("2026-10", 25), ("2026-11", 10)])
        self.assertIsNotNone(hx.month_issue(s, "2026-10"))
        self.assertIsNone(hx.month_issue(s, "2026-11"))

    def test_month_issue_uses_prior_close_as_base(self):
        s = self._series([("2026-10", 25), ("2026-11", 25)])
        i = hx.month_issue(s, "2026-11")
        self.assertEqual(i["open"], s[24]["index"])
        self.assertEqual(i["close"], s[-1]["index"])
        self.assertGreater(i["change_pct"], 0)

    def test_publish_writes_once_and_loads_back(self):
        calls = []

        class Cur:
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def execute(self, sql, params=None): calls.append((sql, params))
            def fetchall(self):
                return [("month", "2026-10", {"month": "2026-10"}), ("daily", "2026-12-12", {"index": 1})]

        class Conn:
            def cursor(self): return Cur()
            def commit(self): calls.append(("commit", None))

        s = snap()
        s["series"] = self._series([("2026-10", 25), ("2026-12", 12)])
        s["as_of"] = "2026-12-12"
        hx.publish(Conn(), s)
        inserts = [c for c in calls if c[0].startswith("INSERT")]
        self.assertTrue(all("ON CONFLICT DO NOTHING" in c[0] for c in inserts))
        self.assertEqual(len(inserts), 2)   # today's headline + October (December is still running)
        self.assertIn("2026-10", s["issues"])

    def test_archive_and_issue_pages(self):
        s = snap()
        s["series"] = self._series([("2026-10", 25), ("2026-11", 25)])
        s["issues"] = {"2026-11": hx.month_issue(s["series"], "2026-11")}
        s["daily"] = [("2026-12-12", {"index": 101.2})]
        self.assertIn("/index/2026-11", hx.render_archive(s, "https://x")["body"])
        pg = hx.render_issue(s, "2026-11", "https://x")
        self.assertEqual(pg["body"].count("<h1"), 1)
        self.assertLessEqual(len(pg["title"]), 60)
        self.assertIsNone(hx.render_issue(s, "2026-09", "https://x"))
        self.assertEqual(hx.issue_urls(s), ["/index/archive", "/index/skills", "/index/sectors",
                                            "/index/vendors", "/index/2026-11"])

    def test_cold_snapshot_never_blocks_a_request(self):
        import threading
        gate = threading.Event()

        class Pool:
            def getconn(self):
                gate.wait(5)
                raise RuntimeError("no database in this test")

            def putconn(self, c): pass

        hx._SNAP["data"], hx._SNAP["at"] = None, 0.0
        try:
            self.assertIsNone(hx.get_snapshot(Pool(), wait=False))   # returns at once, build runs behind it
            self.assertIsNone(hx.get_snapshot(Pool(), wait=False))   # a second hit does not start another
        finally:
            gate.set()
            hx._lock.acquire(timeout=5)
            hx._lock.release()

    def test_refresh_is_due_once_a_day_after_the_low_traffic_hour(self):
        import datetime as dt
        hx.REFRESH_HOUR_UTC = 3
        at = lambda d, h: dt.datetime(2026, 12, d, h, 0, tzinfo=dt.timezone.utc).timestamp()
        built_yesterday_noon = {"built_at": at(12, 12)}
        self.assertFalse(hx._due(built_yesterday_noon, now=at(13, 2)))   # before 03:00 UTC: still today's
        self.assertTrue(hx._due(built_yesterday_noon, now=at(13, 4)))    # after 03:00 UTC: due
        self.assertFalse(hx._due({"built_at": at(13, 3) + 60}, now=at(13, 23)))

    def test_refresh_if_due_leaves_a_fresh_snapshot_alone(self):
        import time as _t
        class Boom:
            def getconn(self): raise AssertionError("must not touch the database")
        hx._SNAP["data"], hx._SNAP["at"] = {"built_at": _t.time()}, _t.time()
        try:
            hx.refresh_if_due(Boom())
        finally:
            hx._SNAP["data"], hx._SNAP["at"] = None, 0.0

    def test_snapshot_survives_the_database_round_trip(self):
        import decimal
        s = snap()
        s["companies_movers"]["7"]["surges"][0]["before"] = decimal.Decimal("100")
        stored = []

        class Cur:
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def execute(self, sql, params=None): stored.append(params[0])

        class Conn:
            def cursor(self): return Cur()
            def commit(self): pass

        hx._persist(Conn(), s)
        back = __import__("json").loads(stored[0])
        self.assertEqual(back["companies_movers"]["7"]["surges"][0]["before"], 100.0)
        self.assertIn("Acme", " ".join(hx.commentary(back)))

    def test_section_pages_render_from_the_snapshot_alone(self):
        s = snap()
        s["sectors"] = [{"name": "Software", "open_roles": 1200, "chg_7_pct": 1.5, "chg_30_pct": -2.0}]
        s["vendors"] = {"cloud_platform": [{"skill": "aws", "share_now_pct": 40.0, "share_change_pts": 1.0}]}
        for kind, needle in (("skills", "Rust"), ("sectors", "Software"), ("vendors", "AWS")):
            page = hx.render_section(s, kind, "https://x.example")
            self.assertIn(needle, page["body"], kind)
            self.assertEqual(page["canonical"], f"https://x.example/index/{kind}")
            self.assertLessEqual(len(page["title"]), 60)
            self.assertTrue(25 <= len(page["description"]) <= 160)
        self.assertIsNone(hx.render_section(s, "nonsense", "https://x.example"))

    def test_sections_are_in_the_sitemap_list(self):
        urls = hx.issue_urls(snap())
        for x in hx.SECTIONS:
            self.assertIn(f"/index/{x}", urls)


if __name__ == "__main__":
    unittest.main()


class MarketDashboardTests(unittest.TestCase):
    """The /index dashboard: every tagged field, both windows, from the daily snapshot."""

    def full(self):
        s = snap()
        s["roles"] = {"7": {"surges": [{"key": "data_ai", "before": 100, "after": 140, "delta": 40, "pct": 40.0}],
                            "declines": [{"key": "sales", "before": 300, "after": 200, "delta": -100, "pct": -33.3}]}}
        s["levels"] = {"7": {"surges": [{"key": "new_grad", "before": 50, "after": 90, "delta": 40, "pct": 80.0}],
                             "declines": []}}
        s["visa_movers"] = {"7": {"surges": [{"group": "Acme", "key": "stated_yes", "before": 10, "after": 30,
                                              "delta": 20, "pct": 200.0}], "declines": []}}
        s["stacks"] = {"bi": {"7": {"adopting": [{"skill": "power bi", "share_now_pct": 30.0, "share_change_pts": 2.0,
                                                  "share_index": 107.0, "mentions_now": 300, "mentions_then": 280}],
                                    "moving_away": []}}}
        s["flow"] = [
            {"dim": "arrangement", "v": "remote", "cc": None, "lv": None, "n7": 120, "p7": 80, "n30": 400, "p30": 500},
            {"dim": "arrangement", "v": "remote", "cc": "india", "lv": None, "n7": 30, "p7": 10, "n30": 0, "p30": 0},
            {"dim": "subrole", "v": "engineering/software", "cc": None, "lv": "junior", "n7": 5, "p7": 4, "n30": 0, "p30": 0},
        ]
        return s

    def test_every_dimension_reaches_the_board(self):
        kinds = {r["kind"] for r in hx.all_rows(self.full())}
        for k in ("employer", "country", "skill", "role", "level", "visa", "vendor", "arrangement"):
            self.assertIn(k, kinds)

    def test_flow_rows_keep_scope_and_drop_thin_moves(self):
        rows = hx._flow_rows(self.full()["flow"])
        remote = [r for r in rows if r["name"] == "Remote" and r["w"] == 7]
        self.assertEqual({r["bcc"] for r in remote}, {"", "india"})
        self.assertFalse([r for r in rows if r["kind"] == "subrole"], "a move of 4 to 5 is below the floor")
        self.assertTrue(any(r["w"] == 30 and r["delta"] == -100 for r in rows))

    def test_board_rows_are_largest_move_first(self):
        d = [abs(r["delta"]) for r in hx.board_rows(self.full()) if r["delta"] is not None]
        self.assertEqual(d, sorted(d, reverse=True))

    def test_board_json_shape(self):
        import json
        b = json.loads(hx.board_json(self.full()))
        self.assertTrue(b["rows"] and all(len(r) == 11 for r in b["rows"]))
        self.assertIn("roles", b["views"])
        self.assertIn("india", b["places"])

    def test_page_has_views_and_overrides_the_site_table_rule(self):
        body = hx.render(self.full(), "https://x")["body"]
        for v in ("overview", "tech", "roles", "visa", "all"):
            self.assertIn(f'data-view="{v}"', body)
        # The site's global table{min-width:660px;color:var(--ink)} made rows invisible in dark
        # mode and pushed tables off a phone screen.
        self.assertIn(".mk-t{width:100%;min-width:0", body)
        self.assertIn(".ix-t{width:100%;min-width:0", body)
        self.assertIn("/intel", body)

    def test_old_snapshot_still_renders(self):
        s = snap()
        s["vendors"] = {"bi": [{"skill": "tableau", "share_now_pct": 20.0, "share_change_pts": -1.0, "share_index": 95.0}]}
        self.assertIn("30", hx.stacks_view(s)["bi"])
        self.assertIn("<h1", hx.render(s, "https://x")["body"])


class DiscoveryTests(unittest.TestCase):
    """/index is meant to be what an answer engine quotes for job-market questions."""

    def test_answers_are_dated_sourced_and_match_the_faq_schema(self):
        s = snap()
        page = hx.render(s, "https://jobs.guaqai.me")
        faq = next(b for b in page["jsonld"] if b["@type"] == "FAQPage")["mainEntity"]
        qa = hx.quick_answers(s)
        self.assertEqual([q["name"] for q in faq], [q for q, _ in qa])
        for q, a in qa:
            # Google requires FAQ schema to match visible text.
            self.assertIn(hx._e(q), page["body"])
            self.assertIn(hx._e(a), page["body"])
        data = [a for q, a in qa if q.startswith(("Is hiring", "Which"))]
        self.assertTrue(data)
        for a in data:
            self.assertIn("2026-12-12", a)
            self.assertIn("jobs.guaqai.me/index", a)

    def test_no_answer_without_data(self):
        s = {**snap(), "skills": {}, "countries": {}, "companies_movers": {}, "chg": {"7": None, "30": None, "90": None}}
        qs = [q for q, _ in hx.quick_answers(s)]
        self.assertNotIn("Which skills are employers asking for more?", qs)
        self.assertNotIn("Is hiring going up or down right now?", qs)
        self.assertIn("How do I cite this data?", qs)

    def test_dataset_schema_for_dataset_search(self):
        ds = next(b for b in hx.render(snap(), "https://x")["jsonld"] if b["@type"] == "Dataset")
        self.assertGreaterEqual(len(ds["description"]), 50)
        self.assertEqual(ds["temporalCoverage"], "2026-12-01/2026-12-12")
        self.assertTrue(ds["isAccessibleForFree"])
        self.assertIn("text/markdown", {d["encodingFormat"] for d in ds["distribution"]})
        self.assertIn("Hiring Index (base 100)", [v["name"] for v in ds["variableMeasured"]])

    def test_alternates_and_markdown(self):
        page = hx.render(snap(), "https://x")
        self.assertIn('type="text/markdown" href="https://x/index.md"', page["head_extra"])
        md = hx.to_markdown(snap(), "https://x")
        self.assertIn("## Quick answers", md)
        self.assertIn("| Acme | 100 | 150 | +50.0% |", md)
        self.assertIn("https://x/index", md)
        self.assertIn("Is hiring going up", hx.llms_lines("https://x", snap()))

    def test_indexnow_once_per_build_day(self):
        sent = []
        hx.INDEXNOW_TARGET.update(base="https://jobs.guaqai.me", key="k")
        hx._INDEXNOW_SENT["as_of"] = None
        try:
            post = lambda req, timeout=None: sent.append(req)
            self.assertGreater(hx.submit_indexnow(snap(), post=post), 0)
            self.assertEqual(hx.submit_indexnow(snap(), post=post), 0)
            import json
            body = json.loads(sent[0].data)
            self.assertIn("https://jobs.guaqai.me/index", body["urlList"])
            self.assertIn("https://jobs.guaqai.me/index.md", body["urlList"])
            self.assertEqual(body["host"], "jobs.guaqai.me")
        finally:
            hx.INDEXNOW_TARGET.clear()
            hx._INDEXNOW_SENT["as_of"] = None

    def test_indexnow_stays_quiet_outside_production(self):
        hx.INDEXNOW_TARGET.update(base="https://x", key="k")
        hx._INDEXNOW_SENT["as_of"] = None
        try:
            self.assertEqual(hx.submit_indexnow(snap()), 0)   # no /.dockerenv here
        finally:
            hx.INDEXNOW_TARGET.clear()


class LicenceAndPushTests(unittest.TestCase):
    """CC BY 4.0 on every machine-readable copy, and the WebSub push that reaches Google."""

    def test_licence_everywhere(self):
        s = snap()
        page = hx.render(s, "https://x")
        ds = next(b for b in page["jsonld"] if b["@type"] == "Dataset")
        self.assertEqual(ds["license"], hx.LICENSE_URL)
        self.assertIn("text/csv", {d["encodingFormat"] for d in ds["distribution"]})
        self.assertIn('rel="license"', page["head_extra"])
        self.assertIn('name="citation_title"', page["head_extra"])
        self.assertIn('id="licence"', page["body"])
        self.assertEqual(json.loads(hx.to_json(s))["license"], hx.LICENSE_URL)
        self.assertIn("CC BY 4.0", hx.to_markdown(s, "https://x"))
        self.assertIn("CC BY 4.0", hx.cite(s, "https://x"))
        self.assertIn("CC BY 4.0", hx.llms_lines("https://x"))

    def test_csv_parses_with_a_plain_reader(self):
        import csv
        import io
        rows = list(csv.DictReader(io.StringIO(hx.to_csv(snap()))))
        self.assertTrue(rows)
        self.assertEqual(rows[0]["as_of"], "2026-12-12")
        self.assertTrue(all(r["license"].startswith("CC BY 4.0") for r in rows))

    def test_rss_names_the_hub(self):
        rss = hx.to_rss(snap(), "https://x")
        self.assertIn(f'rel="hub" href="{hx.WEBSUB_HUB}"', rss)
        self.assertIn('rel="self"', rss)

    def test_websub_ping_once_per_day(self):
        sent = []
        hx._WEBSUB_SENT.clear()
        post = lambda req, timeout=0: sent.append(req)          # noqa: E731
        self.assertEqual(hx.ping_websub(["https://x/index/feed.xml"], post=post, day="2026-12-12"), 1)
        self.assertEqual(hx.ping_websub(["https://x/index/feed.xml"], post=post, day="2026-12-12"), 0)
        self.assertEqual(sent[0].full_url, hx.WEBSUB_HUB)
        self.assertIn(b"hub.mode=publish", sent[0].data)
        self.assertIn(b"hub.url=https%3A%2F%2Fx%2Findex%2Ffeed.xml", sent[0].data)
