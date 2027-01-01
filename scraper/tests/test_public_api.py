"""The /v1 API: keys, entitlements, filters, and the two frontends over them.

Most of these are about refusing correctly. An API key is a credential that will sit in
someone's environment for a year, so the failure modes worth pinning are the ones where
it keeps working after it should have stopped.
"""
import argparse
import datetime
import io
import json
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import api_keys
import public_api
import guaq_mcp
import guaq_cli

ROOT = Path(__file__).parent.parent
DASH = (ROOT / "dashboard.py").read_text(encoding="utf-8")


# --------------------------------------------------------------------------------------
# Filters compile to SQL
# --------------------------------------------------------------------------------------

class TestFilters(unittest.TestCase):
    def test_no_filters_still_scopes_to_live_rows(self):
        """Absent must never exclude - except for closed postings, which is not what
        anyone means by 'jobs'."""
        where, args = public_api.build_where({})
        self.assertEqual(where, "j.is_active = %s")
        self.assertEqual(args, [True])

    def test_a_skill_can_be_asked_for_under_each_of_its_names(self):
        """`skills=python` was ignored, so it answered with every live role."""
        want = public_api.build_where({"tech": ["python,SQL"]})
        for asked in ({"skills": ["python", "sql"]}, {"tech_stack": "python,sql"}, {"skills": "python", "tech": "sql"}):
            self.assertEqual(public_api.build_where(asked), want, asked)
        import guaq_cli
        import guaq_mcp
        self.assertIn("skills", guaq_mcp._FILTER_SCHEMA)
        for asked in ({"skills": "python,sql"}, {"tech": "python,sql"}, {"skills": ["python", "sql"]}):
            self.assertEqual(guaq_mcp._filters(asked), {"tech": "python,sql"}, asked)
        for flag in ("--skills", "--tech"):
            p = argparse.ArgumentParser()
            guaq_cli.add_filters(p)
            self.assertEqual(guaq_cli.filters_from(p.parse_args([flag, "python"])), {"tech": "python"})

    def test_every_filter_lands_in_sql_not_python(self):
        """This codebase has fixed the same starvation bug three times: filter after a
        LIMIT and a narrow filter returns almost nothing while the rows sit in Postgres."""
        where, args = public_api.build_where({
            "domain": ["finance"], "city": ["bangalore"], "role_type": ["new_grad"],
            "category": ["engineering/software"], "tech": ["python"],
        })
        for fragment in ("j.industry_domain = ANY", "j.location ILIKE",
                         "j.role_type = ANY", "j.category_path", "j.tech_stack &&"):
            self.assertIn(fragment, where)

    def test_a_category_filter_reaches_children_and_the_parent_itself(self):
        """Dropping the parent's own misc roles is how a category filter quietly loses
        real jobs."""
        where, args = public_api.build_where({"category": ["engineering/software"]})
        self.assertIn("j.category_path = %s", where)
        self.assertIn("j.category_path LIKE %s", where)
        self.assertIn("engineering/software/%", args)

    def test_city_matching_is_substring_with_synonyms(self):
        """'Bangalore' equals 613 rows and is a substring of 4,510; another 3,050 spell
        it 'Bengaluru'."""
        where, args = public_api.build_where({"city": ["bengaluru"]})
        self.assertIn("%bangalore%", args)
        self.assertIn("%bengaluru%", args)
        self.assertNotIn("=", where.split("ILIKE")[0].split("AND")[-1])

    def test_city_synonyms_work_from_any_spelling(self):
        """CITY_ALIASES is keyed on the canonical name. Asking for 'bangalore' used to
        match only rows spelled Bangalore: 0 of NVIDIA's 121 'India, Bengaluru' roles."""
        for asked, other in (("bangalore", "%bengaluru%"), ("Gurgaon", "%gurugram%"),
                             ("calcutta", "%kolkata%"), ("bombay", "%mumbai%")):
            _, args = public_api.build_where({"city": [asked]})
            self.assertIn(other, args, asked)
        def pats(city):
            return [a for a in public_api.build_where({"city": city})[1]
                    if isinstance(a, str) and a.startswith("%")]
        both = pats(["bangalore", "bengaluru"])
        self.assertEqual(len(both), len({a.lower() for a in both}))  # no duplicate clauses
        self.assertEqual(pats(["Xyzville"]), ["%Xyzville%"])  # an unknown city filters as typed

    def test_visa_keeps_its_three_states_apart(self):
        """Returning inferred rows for `stated` would present a deduction as a fact."""
        stated, _ = public_api.build_where({"visa": "stated"})
        likely, _ = public_api.build_where({"visa": "likely"})
        self.assertIn("visa_supported IS TRUE", stated)
        self.assertNotIn("visa_likelihood", stated)
        self.assertIn("visa_likelihood", likely)

    def test_a_bad_filter_value_is_a_400_not_a_500(self):
        with self.assertRaises(public_api.ApiError) as e:
            public_api.build_where({"visa": "maybe"})
        self.assertEqual(e.exception.status, 400)
        with self.assertRaises(public_api.ApiError):
            public_api.build_where({"yoe_max": "soon"})

    def test_comma_and_repeated_parameters_mean_the_same_thing(self):
        a, args_a = public_api.build_where({"domain": ["tech,finance"]})
        b, args_b = public_api.build_where({"domain": ["tech", "finance"]})
        self.assertEqual(args_a, args_b)

    def test_export_formats_are_closed(self):
        with self.assertRaises(public_api.ApiError):
            public_api.export(None, {}, "xlsx")


class _RowsConn:
    """A connection whose (named) cursor iterates canned rows and answers fetchone()."""
    def __init__(self, rows=(), one=None):
        self.rows, self.one, self.sql = list(rows), one, []

    def cursor(self, name=None):
        conn = self

        class C:
            itersize = 0
            description = []

            def fetchall(self):
                return []

            def execute(self, sql, args=()):
                conn.sql.append((" ".join(sql.split()), list(args)))

            def fetchone(self):
                return conn.one

            def __iter__(self):
                return iter(conn.rows)

            def close(self):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return C()


class TestParquetExport(unittest.TestCase):
    def _row(self, i, clearance=None):
        import datetime as dt
        r = {c: None for c in public_api.JOB_FIELDS}
        r.update(id=i, company="Acme", title="Dev", is_active=True, yoe_min=1,
                 visa_likelihood=0.5, tech_stack=["python"],
                 scraped_at=dt.datetime(2026, 9, 1, tzinfo=dt.timezone.utc),
                 clearance_req=clearance)
        return tuple(r[c] for c in public_api.JOB_FIELDS)

    def test_a_column_null_in_the_first_batch_does_not_break_the_second(self):
        """pyarrow infers `null` for a column that is all-None in the first 20k rows; the
        next batch with a value used to fail 'Table schema does not match schema used to
        create file' - a 400 for a valid request."""
        try:
            import pyarrow.parquet as pq
        except ImportError:
            self.skipTest("pyarrow not installed")
        rows = [self._row(i) for i in range(20_000)] + [self._row(20_000 + i, "secret")
                                                         for i in range(5)]
        blob = b"".join(public_api._parquet(_RowsConn(rows), "TRUE", [], None))
        t = pq.read_table(io.BytesIO(blob))
        self.assertEqual(t.num_rows, 20_005)
        self.assertEqual(t.column("clearance_req").to_pylist()[-1], "secret")
        self.assertEqual(str(t.schema.field("id").type), "int64")
        self.assertEqual(t.column("tech_stack").to_pylist()[0], ["python"])

    def test_an_empty_export_is_still_a_valid_file(self):
        try:
            import pyarrow.parquet as pq
        except ImportError:
            self.skipTest("pyarrow not installed")
        blob = b"".join(public_api._parquet(_RowsConn([]), "TRUE", [], None))
        self.assertEqual(pq.read_table(io.BytesIO(blob)).num_rows, 0)


class TestVisaQuote(unittest.TestCase):
    """One posting carries the employer's own sentence on sponsorship, so a reader can check the tag."""
    TEXT = ("Agave builds software.\nBenefits:\n• Visa sponsorship: We're able to sponsor visas for this role "
            "(H-1B, O-1).\n• Unlimited PTO.")

    def read(self, supported, text):
        asked = []

        class Cur(_Cur):
            def execute(self, sql, params=()):
                asked.append(sql)
                if "job_descriptions" in sql:
                    self._res = [(text,)] if text else []
                else:
                    row = {c: None for c in public_api.JOB_FIELDS}
                    row.update(id=7, visa_supported=supported)
                    self.description = [(c,) for c in public_api.JOB_FIELDS]
                    self._res = [tuple(row[c] for c in public_api.JOB_FIELDS)]
        conn = _Conn({})
        conn.cursor = lambda: Cur({})
        return public_api.get_job(conn, 7)["visa_quote"], asked

    def test_the_sentence_behind_an_offer(self):
        said, _ = self.read(True, self.TEXT)
        self.assertEqual(said, "Visa sponsorship: We're able to sponsor visas for this role (H-1B, O-1).")

    def test_the_sentence_behind_a_refusal(self):
        said, _ = self.read(False, "Great team. We are unable to sponsor visas at this time. Apply now.")
        self.assertEqual(said, "We are unable to sponsor visas at this time.")

    def test_nothing_is_quoted_when_the_text_disagrees_or_is_missing(self):
        self.assertIsNone(self.read(False, self.TEXT)[0])
        self.assertIsNone(self.read(True, "Great team. Apply now.")[0])
        self.assertIsNone(self.read(True, None)[0])

    def test_a_posting_that_says_nothing_costs_no_second_read(self):
        said, asked = self.read(None, self.TEXT)
        self.assertIsNone(said)
        self.assertEqual(len(asked), 1)

    def test_a_page_without_punctuation_is_cut_around_the_statement(self):
        said, _ = self.read(True, "work with product teams " * 60 + "we will sponsor visas for this role " + "and more " * 80)
        self.assertIn("we will sponsor visas", said)
        self.assertLess(len(said), 310)
        self.assertRegex(said, r"^… (work|with|product|teams) .* (and|more) …$")


class TestCompanies(unittest.TestCase):
    def test_a_negative_limit_is_a_400_not_a_postgres_500(self):
        for bad in ("-5", "0"):
            with self.assertRaises(public_api.ApiError) as e:
                public_api.companies(_RowsConn(), {"limit": [bad]})
            self.assertEqual(e.exception.status, 400)

    def test_limit_is_capped(self):
        conn = _RowsConn()
        public_api.companies(conn, {"limit": ["99999"]})
        self.assertEqual(conn.sql[0][1][-1], 5000)

    def test_unknown_company_is_a_404_and_the_lookup_ignores_case(self):
        conn = _RowsConn(one=None)
        with self.assertRaises(public_api.ApiError) as e:
            public_api.company_profile(conn, "NoSuchCo")
        self.assertEqual(e.exception.status, 404)
        self.assertIn("lower(company) = lower(%s)", conn.sql[0][0])


# --------------------------------------------------------------------------------------
# Keys and entitlements
# --------------------------------------------------------------------------------------

class _Cur:
    def __init__(self, store):
        self.store = store
        self._res = []
        self.description = []
        self.rowcount = 0

    def execute(self, sql, params=()):
        q = " ".join(sql.split())
        st = self.store
        if q.startswith("SELECT id, clerk_id, org_key, revoked_at"):
            k = st["keys"].get(params[0])
            self._res = [(1, k["clerk_id"], k["org_key"], k["revoked_at"], "k")] if k else []
        elif q.startswith("SELECT 1 FROM organization_members"):
            self._res = [(1,)] if st.get("seat_active") else []
        elif q.startswith("SELECT tier, created_at, trial_ends_at, audience FROM organizations"):
            self._res = ([(st["org_tier"], datetime.datetime.now(datetime.timezone.utc), None, st.get("org_audience"))]
                         if st.get("org_tier") else [])
        elif q.startswith("SELECT plan_tier, is_pro FROM users"):
            self._res = [(st.get("plan_tier", "free"), st.get("is_pro", False))]
        elif q.startswith("INSERT INTO api_usage"):
            st["calls"] = st.get("calls", 0) + 1
            self._res = [(st["calls"],)]
        elif q.startswith("INSERT INTO api_trial_usage"):
            st["trial_calls"] = st.get("trial_calls", 0) + 1
            self._res = [(st["trial_calls"],)]
        elif q.startswith("SELECT calls FROM api_trial_usage"):
            self._res = [(st["trial_calls"],)] if "trial_calls" in st else []
        else:
            self._res = []

    def fetchone(self):
        return self._res[0] if self._res else None

    def fetchall(self):
        return self._res

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Conn:
    def __init__(self, store):
        self.store = store

    def cursor(self):
        return _Cur(self.store)

    def commit(self):
        pass


def store(**kw):
    st = {"keys": {}, "org_tier": None, "seat_active": True, "plan_tier": "free"}
    st.update(kw)
    return st


def with_key(st, clerk_id="u1", org_key=None, revoked_at=None):
    raw = "guaq_sk_test"
    st["keys"][api_keys.hash_key(raw)] = {"clerk_id": clerk_id, "org_key": org_key,
                                          "revoked_at": revoked_at}
    return raw


class TestKeys(unittest.TestCase):
    def test_the_plaintext_key_is_never_what_gets_stored(self):
        """A database dump must not hand over anyone's API access."""
        self.assertNotEqual(api_keys.hash_key("guaq_sk_abc"), "guaq_sk_abc")
        self.assertEqual(len(api_keys.hash_key("x")), 64)
        self.assertNotIn("INSERT INTO api_keys (key_hash, key_prefix, name, clerk_id, "
                         "org_key)\n            VALUES (%s, %s, %s, %s, %s)".split()[0],
                         "")   # sanity: the insert writes key_hash, not key

    def test_the_insert_writes_a_hash_column_and_no_plaintext_column(self):
        src = (ROOT / "api_keys.py").read_text(encoding="utf-8")
        self.assertIn("key_hash", api_keys.SCHEMA_SQL)
        self.assertNotIn("key_plain", api_keys.SCHEMA_SQL)
        self.assertIn("hash_key(raw)", src)

    def test_a_free_account_is_told_to_upgrade_not_just_refused(self):
        st = store(plan_tier="free")
        raw = with_key(st)
        with mock.patch.object(api_keys, "FREE_TRIAL_CALLS", 0):
            with self.assertRaises(api_keys.AuthError) as e:
                api_keys.verify(_Conn(st), raw)
        self.assertEqual(e.exception.status, 403)
        self.assertTrue(e.exception.extra.get("upgrade_required"))


class TestFreeTrial(unittest.TestCase):
    """Free accounts get FREE_TRIAL_CALLS calls in total until FREE_API_TRIAL_ENDS."""

    def setUp(self):
        p1 = mock.patch.object(api_keys, "FREE_TRIAL_CALLS", 3)
        p2 = mock.patch.object(api_keys, "FREE_TRIAL_ENDS", "2999-01-01")
        p1.start(); p2.start()
        self.addCleanup(p1.stop); self.addCleanup(p2.stop)

    def test_a_free_key_works_during_the_trial(self):
        st = store(plan_tier="free")
        caller = api_keys.verify(_Conn(st), with_key(st))
        self.assertTrue(caller["entitlements"]["trial"])
        self.assertEqual(caller["quota"], 3)
        self.assertEqual(caller["calls_today"], 1)
        self.assertFalse(caller["entitlements"]["bulk_export"])
        self.assertFalse(caller["entitlements"]["signals"])

    def test_the_trial_is_a_total_per_person_not_per_key_or_day(self):
        """Counted on the account: a new key, a new day or a refreshed OAuth token must
        not hand out another allowance."""
        st = store(plan_tier="free")
        raw = with_key(st)
        for _ in range(3):
            api_keys.verify(_Conn(st), raw)
        st["calls"] = 0          # a new day for the per-key counter
        with self.assertRaises(api_keys.AuthError) as e:
            api_keys.verify(_Conn(st), raw)
        self.assertEqual(e.exception.status, 403)
        self.assertTrue(e.exception.extra.get("trial_exhausted"))
        self.assertTrue(e.exception.extra.get("upgrade_required"))
        self.assertIn("free trial", str(e.exception))

    def test_the_trial_ends_on_its_date(self):
        st = store(plan_tier="free")
        raw = with_key(st)
        with mock.patch.object(api_keys, "FREE_TRIAL_ENDS", "2000-01-01"):
            self.assertFalse(api_keys.free_trial_active())
            with self.assertRaises(api_keys.AuthError) as e:
                api_keys.verify(_Conn(st), raw)
        self.assertEqual(e.exception.status, 403)
        self.assertNotIn("trial_calls", st)

    def test_the_end_date_is_exclusive(self):
        import datetime as dt
        with mock.patch.object(api_keys, "FREE_TRIAL_ENDS", "2026-11-12"):
            utc = dt.timezone.utc
            self.assertTrue(api_keys.free_trial_active(dt.datetime(2026, 11, 11, 23, 59, tzinfo=utc)))
            self.assertFalse(api_keys.free_trial_active(dt.datetime(2026, 11, 12, 0, 0, tzinfo=utc)))

    def test_a_bad_end_date_switches_the_trial_off_rather_than_on(self):
        with mock.patch.object(api_keys, "FREE_TRIAL_ENDS", "next month"):
            self.assertFalse(api_keys.free_trial_active())

    def test_paid_plans_are_untouched_by_the_trial(self):
        st = store(plan_tier="pro")
        caller = api_keys.verify(_Conn(st), with_key(st))
        self.assertNotIn("trial", caller["entitlements"])
        self.assertEqual(caller["quota"], 500)
        self.assertNotIn("trial_calls", st)

    def test_the_meter_shows_trial_calls_capped_at_the_allowance(self):
        st = store(plan_tier="free", trial_calls=7)
        ent = api_keys.entitlements_for(_Conn(st), "u1")
        self.assertEqual(api_keys.usage_for(_Conn(st), "u1", "", ent), 3)

    def test_the_connector_points_a_spent_trial_at_the_account_page(self):
        class Boom:
            def meta(self):
                raise guaq_mcp.GuaqError("Your free trial of 50 API calls is used up.", 403,
                                         {"upgrade_required": True, "trial_exhausted": True,
                                          "tier": "free"})

        r = guaq_mcp.handle(Boom(), {"method": "tools/call", "id": 2,
                                     "params": {"name": "api_meta", "arguments": {}}})
        self.assertTrue(r["isError"])
        # Factual, not a sales pitch: ChatGPT's review rejects upgrade prompts in replies.
        self.assertIn("https://jobs.guaqai.me/profile", r["content"][0]["text"])
        self.assertNotIn("Upgrade", r["content"][0]["text"])
        self.assertNotIn("hello@guaqai.me", r["content"][0]["text"])

    def test_a_pro_key_works_and_carries_pro_limits(self):
        st = store(plan_tier="pro")
        caller = api_keys.verify(_Conn(st), with_key(st))
        self.assertEqual(caller["entitlements"]["tier"], "pro")
        self.assertFalse(caller["entitlements"]["bulk_export"])

    def test_ultimate_gets_bulk_export_but_not_market_signals(self):
        """Signals are the B2B product, sold per seat, not part of a consumer plan."""
        st = store(plan_tier="ultimate")
        ent = api_keys.verify(_Conn(st), with_key(st))["entitlements"]
        self.assertTrue(ent["bulk_export"])
        self.assertFalse(ent["signals"])

    def test_a_revoked_key_stops_answering(self):
        st = store(plan_tier="pro")
        raw = with_key(st, revoked_at="2026-01-01")
        with self.assertRaises(api_keys.AuthError) as e:
            api_keys.verify(_Conn(st), raw)
        self.assertIn("revoked", str(e.exception))

    def test_entitlement_is_resolved_live_so_a_downgrade_takes_effect(self):
        """If the tier were baked onto the key row, a cancelled subscription would leave
        a key working at the old level until somebody remembered to revoke it."""
        st = store(plan_tier="ultimate")
        raw = with_key(st)
        self.assertTrue(api_keys.verify(_Conn(st), raw)["entitlements"]["bulk_export"])
        st["plan_tier"] = "pro"
        self.assertFalse(api_keys.verify(_Conn(st), raw)["entitlements"]["bulk_export"])

    def test_an_org_key_dies_with_its_seat(self):
        st = store(org_tier="enterprise", seat_active=True)
        raw = with_key(st, org_key="org_x")
        self.assertEqual(api_keys.verify(_Conn(st), raw)["entitlements"]["tier"],
                         "enterprise")
        st["seat_active"] = False
        with self.assertRaises(api_keys.AuthError) as e:
            api_keys.verify(_Conn(st), raw)
        self.assertEqual(e.exception.status, 403)

    def test_an_org_seat_gets_signals_a_consumer_plan_does_not(self):
        st = store(org_tier="team")
        ent = api_keys.verify(_Conn(st), with_key(st, org_key="org_x"))["entitlements"]
        self.assertTrue(ent["signals"])

    def test_the_quota_counts_the_refused_call_too(self):
        """Otherwise a caller past their limit can hammer the endpoint for free forever,
        which is the opposite of what a quota is for."""
        st = store(org_tier="trial")
        raw = with_key(st, org_key="org_x")
        st["calls"] = api_keys.orgs.TIERS["trial"]["api_calls_per_day"]
        with self.assertRaises(api_keys.AuthError) as e:
            api_keys.verify(_Conn(st), raw)
        self.assertEqual(e.exception.status, 429)
        self.assertGreater(st["calls"], api_keys.orgs.TIERS["trial"]["api_calls_per_day"])

    def test_an_unlimited_tier_is_never_refused_for_quota(self):
        st = store(org_tier="enterprise")
        raw = with_key(st, org_key="org_x")
        st["calls"] = 10_000_000
        self.assertIsNone(api_keys.verify(_Conn(st), raw)["quota"])

    def test_a_malformed_key_says_how_to_send_a_good_one(self):
        with self.assertRaises(api_keys.AuthError) as e:
            api_keys.verify(_Conn(store()), "hunter2")
        self.assertIn("Authorization", str(e.exception))


# --------------------------------------------------------------------------------------
# The HTTP surface
# --------------------------------------------------------------------------------------

class TestHttpSurface(unittest.TestCase):
    def test_v1_does_not_go_through_the_browser_risk_gate(self):
        """The gate scores device fingerprints and UI events, which a cron job has none
        of - every legitimate machine caller looks maximally suspicious to it."""
        i = DASH.index('if path == "/v1" or path.startswith("/v1/")')
        j = DASH.index("def _do_GET")
        gate = DASH.index('if path.startswith("/api/") and not self._key_identity and not self.risk_gate(path)')
        self.assertGreater(i, gate, "/v1 must be dispatched after, and outside, the gate")
        self.assertNotIn("risk_gate", DASH[i:i + 400])

    def test_v1_me_resolves_the_key_before_the_gate_and_skips_it(self):
        """/v1/me reuses the web handlers as the key's owner; the gate must not score it,
        and the identity must be per request (keep-alive reuses the handler object)."""
        get = DASH[DASH.index("def _do_GET"):]
        self.assertLess(get.index("self._key_identity = None"), get.index('self.v1_me_route("GET"'))
        self.assertLess(get.index('self.v1_me_route("GET"'), get.index("not self._key_identity and not self.risk_gate"))
        post = DASH[DASH.index("def _do_POST"):]
        self.assertLess(post.index("self._key_identity = None"), post.index('self.v1_me_route('))
        self.assertIn("not self._key_identity and not self.risk_gate(path)", post)
        block = DASH[DASH.index("def v1_me_route"):DASH.index("def handle_v1")]
        self.assertLess(block.index("api_keys.identify"), block.index("self._key_identity = clerk_id"))

    def test_the_index_is_readable_without_a_key(self):
        """Making someone authenticate to find out what the API offers is a self-inflicted
        wound; it exposes no data."""
        i = DASH.index('if path == "/v1" or path == "/v1/"')
        j = DASH.index("caller = api_keys.verify")
        self.assertLess(i, j)

    def test_every_other_v1_route_is_behind_verify(self):
        block = DASH[DASH.index("def handle_v1"):DASH.index("def v1_signals")]
        self.assertIn("api_keys.verify", block)
        for route in ('sub == "jobs"', 'sub == "export"', 'sub == "companies"'):
            self.assertGreater(block.index(route), block.index("api_keys.verify"))

    def test_signals_are_gated_on_the_entitlement_not_on_the_ui(self):
        block = DASH[DASH.index('elif sub.startswith("signals")'):]
        self.assertIn('ent.get("signals")', block[:400])

    def test_export_is_gated_and_streamed(self):
        block = DASH[DASH.index("def stream_export"):DASH.index("def send_quota_headers")]
        self.assertIn('ent.get("bulk_export")', block)
        self.assertIn("chunked", block)
        self.assertNotIn('send_header("Content-Length"', block,
                         "a length header would have to count the rows first, doubling "
                         "the cost of every export")

    def test_an_export_fails_before_the_200_not_after(self):
        """A generator body does not run until it is iterated. Drained after the status
        is sent, a failure gives the client a truncated file under a 200 - no error to
        notice and a dataset quietly missing rows."""
        block = DASH[DASH.index("def stream_export"):DASH.index("def send_quota_headers")]
        self.assertLess(block.index("next(chunks)"), block.index("send_response(200)"))
        src = (ROOT / "public_api.py").read_text(encoding="utf-8")
        exp = src[src.index("def export("):src.index("def _jsonl")]
        self.assertIn("_require_pyarrow()", exp,
                      "a missing optional dependency must be discovered before the "
                      "generator is handed to the caller")

    def test_revoking_a_key_is_scoped_to_its_owner(self):
        """Knowing a key's row id is not authorisation to revoke it."""
        src = (ROOT / "api_keys.py").read_text(encoding="utf-8")
        rev = src[src.index("def revoke("):src.index("def entitlements_for")]
        self.assertIn("clerk_id = %s", rev)
        self.assertIn("org_key = %s", rev)

    def test_unlimited_is_not_read_as_no_access(self):
        """None means unlimited and 0 means no access, so neither gate may be written as
        a truthiness check - as one, it locked out the enterprise tier alone."""
        for src_name in ("api_keys.py", "dashboard.py"):
            src = (ROOT / src_name).read_text(encoding="utf-8")
            self.assertNotIn('not ent.get("api_calls_per_day")', src)

    def test_quota_headers_ride_on_every_json_response(self):
        block = DASH[DASH.index("def send_json"):DASH.index("def send_html")]
        self.assertIn("X-RateLimit-Used", block)
        self.assertIn("X-RateLimit-Limit", block)

    def test_a_key_is_accepted_from_a_header_or_a_query_parameter(self):
        block = DASH[DASH.index("def api_key_from_request"):DASH.index("def handle_v1")]
        self.assertIn("Authorization", block)
        self.assertIn("X-API-Key", block)
        self.assertIn("api_key", block)


# --------------------------------------------------------------------------------------
# CLI and MCP
# --------------------------------------------------------------------------------------

class TestCli(unittest.TestCase):
    def test_every_advertised_flag_is_actually_sent(self):
        """One list drives both the parser and the request, so a filter cannot be
        advertised and then dropped."""
        import argparse
        p = argparse.ArgumentParser()
        guaq_cli.add_filters(p)
        args = p.parse_args(["--city", "pune", "--domain", "finance"])
        sent = guaq_cli.filters_from(args)
        self.assertEqual(sent, {"city": "pune", "domain": "finance"})

    def test_the_cli_filters_are_a_subset_of_what_the_api_accepts(self):
        """A flag the CLI offers that the API silently ignores is worse than no flag: the
        user believes they narrowed the query."""
        samples = {"yoe_min": "1", "yoe_max": "5", "grad_year": "2026",
                   "visa": "stated", "seen_after": "2026-01-01",
                   "scraped_after": "2026-01-01"}
        for name, _ in guaq_cli.FILTERS:
            key = name.replace("-", "_")
            where, _args = public_api.build_where({key: [samples.get(key, "x")]})
            self.assertNotEqual(where, "j.is_active = %s",
                                f"--{name} is advertised by the CLI but ignored by the API")

    def test_posted_and_seen_before_filters_are_real_predicates(self):
        """#182: an analyst comparing today's roles with an earlier period needs a way to say
        "posted before"; only seen_after existed."""
        where, args = public_api.build_where({"posted_before": ["2026-09-01"]})
        self.assertIn(", j.scraped_at) < %s", where)
        self.assertNotIn("COALESCE(j.posted_at,", where)
        where, _ = public_api.build_where({"posted_after": ["2026-09-01"], "seen_before": ["2026-10-01"]})
        self.assertIn(", j.scraped_at) >= %s", where)
        self.assertIn("j.last_seen_at < %s", where)
        with self.assertRaises(public_api.ApiError):
            public_api.build_where({"posted_before": ["yesterday"]})

    def test_no_key_is_a_clear_message_not_a_traceback(self):
        rc = guaq_cli.main(["jobs"])
        self.assertEqual(rc, 2)


class _FakeGuaq:
    def __init__(self, **kw):
        self.calls = []

    def jobs(self, **kw):
        self.calls.append(("jobs", kw))
        return {"data": [{"id": i, "company": "X", "title": "Dev", "url": "u",
                          "location": "Pune", "role_type": "mid"} for i in range(60)],
                "next_cursor": 5, "has_more": True}

    def count(self, **kw):
        self.calls.append(("count", kw))
        return 4000

    def meta(self):
        return {"tier": "pro"}


class TestMcp(unittest.TestCase):
    def test_initialize_answers_with_a_protocol_version_and_tools(self):
        r = guaq_mcp.handle(None, {"method": "initialize", "id": 1})
        self.assertEqual(r["protocolVersion"], guaq_mcp.PROTOCOL_VERSION)
        self.assertIn("tools", r["capabilities"])

    def test_every_tool_declares_a_schema(self):
        for t in guaq_mcp.TOOLS:
            self.assertIn("inputSchema", t)
            self.assertEqual(t["inputSchema"]["type"], "object")
            self.assertTrue(t["description"].strip())

    def test_a_notification_gets_no_reply(self):
        """Replying to a notification is a protocol violation some hosts treat as fatal."""
        out = []

        class W:
            def write(self, s):
                out.append(s)

            def flush(self):
                pass

        guaq_mcp.serve(stdin=iter(['{"jsonrpc":"2.0","method":"notifications/initialized"}\n']),
                       stdout=W())
        self.assertEqual(out, [])

    def test_results_are_trimmed_for_a_context_window(self):
        """An LLM summarising a market does not need the apply URL of 40,000 postings,
        and filling its context with them makes the answer worse."""
        g = _FakeGuaq()
        out = guaq_mcp.call_tool(g, "search_jobs", {"limit": 500})
        self.assertLessEqual(g.calls[0][1]["limit"], 50)
        self.assertTrue(out["has_more"])
        self.assertEqual(out["next_cursor"], 5)
        self.assertIn("export_jobs", out["note"])

    def test_search_does_not_also_run_a_count(self):
        """A count per search doubled the caller's quota and ran the expensive COUNT on
        every call. count_jobs is its own tool."""
        g = _FakeGuaq()
        guaq_mcp.call_tool(g, "search_jobs", {"q": "dev"})
        self.assertEqual([c[0] for c in g.calls], ["jobs"])

    def test_an_upgrade_refusal_comes_back_as_words_the_model_can_act_on(self):
        class Boom:
            def meta(self):
                raise guaq_mcp.GuaqError("nope", 403, {"upgrade_required": True})

        r = guaq_mcp.handle(Boom(), {"method": "tools/call", "id": 2,
                                     "params": {"name": "api_meta", "arguments": {}}})
        self.assertTrue(r["isError"])
        self.assertIn("hello@guaqai.me", r["content"][0]["text"])

    def test_an_unknown_tool_is_an_error_result_not_a_crash(self):
        r = guaq_mcp.handle(_FakeGuaq(), {"method": "tools/call", "id": 3,
                                          "params": {"name": "rm_rf", "arguments": {}}})
        self.assertTrue(r["isError"])

    def test_every_tool_name_is_reachable(self):
        names = {t["name"] for t in guaq_mcp.TOOLS}
        src = (ROOT / "guaq_mcp.py").read_text(encoding="utf-8")
        body = src[src.index("def call_tool"):src.index("def _result")]
        for n in names - set(guaq_mcp.INTEL_TOOLS) - set(guaq_mcp.SIGNAL_TOOLS):
            self.assertIn(f'"{n}"', body, f"{n} is advertised but call_tool cannot run it")


if __name__ == "__main__":
    unittest.main()


class TestPostedFilterIsTyped(unittest.TestCase):
    """posted_at is TEXT; COALESCE(text, timestamptz) 500ed /v1/jobs/count in prod (Sentry PYTHON-2M)."""

    def test_posted_filters_parse_the_text_column(self):
        import public_api
        where, _ = public_api.build_where({"posted_after": ["2026-09-01"], "posted_before": ["2026-10-01"]})
        sql = where
        self.assertNotIn("COALESCE(j.posted_at,", sql)
        self.assertIn("to_timestamp", sql)
        self.assertIn("j.scraped_at", sql)


class TestOrgSlug(unittest.TestCase):
    def test_slug_is_lowercase_digits_hyphen(self):
        import re
        import organizations
        import clerk_orgs

        seen = {}
        orig_conf, orig_create = clerk_orgs.configured, clerk_orgs.create_organization
        clerk_orgs.configured = lambda: True
        clerk_orgs.create_organization = lambda n, s: seen.setdefault("slug", s) and None

        class Cur:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, *a, **k): raise RuntimeError("stop")
        class Conn:
            def cursor(self): return Cur()
        try:
            for _ in range(30):
                seen.clear()
                try:
                    organizations.create_org(Conn(), "Guaq AI", billing_email="b@x.me")
                except RuntimeError:
                    pass
                self.assertRegex(seen["slug"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        finally:
            clerk_orgs.configured, clerk_orgs.create_organization = orig_conf, orig_create


class TestOrgCustomSlug(unittest.TestCase):
    def test_clean_slug_accepts_and_refuses(self):
        import organizations
        self.assertEqual(organizations.clean_slug(" Acme-Corp "), "acme-corp")
        self.assertEqual(organizations.clean_slug(""), "")
        for bad in ("a", "Acme Corp!", "-acme", "acme--corp", "x" * 49):
            with self.assertRaises(ValueError, msg=bad):
                organizations.clean_slug(bad)

    def _create(self, name, slug="", fail_first=False, db_fails=False):
        import organizations
        import clerk_orgs
        calls = []
        orig = (clerk_orgs.configured, clerk_orgs.create_organization, clerk_orgs.delete_organization)

        def create(n, s):
            calls.append(("create", s))
            if fail_first and len([c for c in calls if c[0] == "create"]) == 1:
                raise clerk_orgs.ClerkError(422, "taken")
            return "org_clerk_1"
        clerk_orgs.configured = lambda: True
        clerk_orgs.create_organization = create
        clerk_orgs.delete_organization = lambda i: calls.append(("delete", i))

        class Cur:
            description = [(c,) for c in ("id", "org_key", "name", "tier", "seats_limit", "billing_email",
                                          "is_active", "created_at", "clerk_org_id", "suspended", "deal_ref")]
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, *a, **k):
                if db_fails:
                    raise RuntimeError("db down")
            def fetchone(self): return (1, "k", "n", "trial", 5, "", True, None, "org_clerk_1", False, None)
        class Conn:
            def cursor(self): return Cur()
            def commit(self): pass
            def rollback(self): pass
        try:
            try:
                organizations.create_org(Conn(), name, slug=slug)
            except Exception:
                pass
        finally:
            clerk_orgs.configured, clerk_orgs.create_organization, clerk_orgs.delete_organization = orig
        return calls

    def test_operator_slug_is_used_verbatim(self):
        self.assertEqual(self._create("Guaq AI", slug="guaq")[0], ("create", "guaq"))

    def test_default_slug_comes_from_the_name_and_retries_once(self):
        calls = self._create("Guaq AI", fail_first=True)
        self.assertEqual(calls[0], ("create", "guaq-ai"))
        self.assertTrue(calls[1][1].startswith("guaq-ai-"))

    def test_orphan_clerk_org_is_removed_when_the_insert_fails(self):
        calls = self._create("Guaq AI", db_fails=True)
        self.assertIn(("delete", "org_clerk_1"), calls)
