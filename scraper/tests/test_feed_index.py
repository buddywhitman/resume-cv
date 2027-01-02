"""feed_index.py: the feed's in-memory engine (issue #129).

Built from a handful of synthetic rows through the same loader the deltas use, with a fake
cursor, so no database is needed. What is pinned here is the model the product promises:

  * the profile decides the exact matches, AND-ed across its sections;
  * a filter-pane chip replaces the profile's answer for its own section only, so chips
    narrow and every other section keeps the profile's answer;
  * nothing the person is eligible for is hidden: it sits under the exact matches, closest
    first, each row saying why;
  * eligibility (routes, education, entry level while studying) excludes.

Row-for-row parity with the SQL feed is checked against a prod snapshot by
scripts/audits/feed_index_parity.py, not here.
"""
import datetime
import time
import os
import unittest

import numpy as np

import feed_index as fi

NOW = time.time()
DAY = 86400


def _row(i, title, cat, loc, scope, rt="mid", emp="full_time", arr="", org="", yoe=0,
         inferred=(), visa=None, vlik=None, scopes=None, skills=(), posted_days=3, unpaid=False,
         company=None, agg=False, url=None, edu="unspecified", hglob=None, rloc=None, pay=False, cleared=False, shifts=None):
    posted = datetime.datetime.fromtimestamp(NOW - posted_days * DAY, datetime.timezone.utc).isoformat()
    return (i, company or f"Co{i}", title.lower(), loc.lower(), (url or f"https://boards.greenhouse.io/c{i}/{i}").lower(),
            agg, int(NOW - DAY), int(NOW - posted_days * DAY), posted, rt, emp, edu, yoe, list(inferred),
            scope, scopes if scopes is not None else ([scope] if scope else None), arr, visa, vlik, rloc,
            hglob, cat, org, unpaid, list(skills), "tech", pay, fi.CLEARED if cleared else 0, shifts)


class _Cur:
    def __init__(self, rows):
        self.rows, self.itersize = rows, 0

    def execute(self, sql, params=()):
        if sql.strip().startswith("SELECT id FROM jobs WHERE is_active"):
            self._it = [(r[0],) for r in self.rows]          # LiveIndex.delta's active-id sync
            return
        since = params[0] if params else 0
        self._it = [r for r in self.rows if r[0] > since]

    def __iter__(self):
        return iter(self._it)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Conn:
    def __init__(self, rows):
        self.rows = rows

    def cursor(self, name=None):
        return _Cur(self.rows)

    def set_session(self, **kw):
        pass

    def rollback(self):
        pass


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    def getconn(self):
        return self.conn

    def putconn(self, c):
        pass


def _parse(v):
    try:
        return datetime.datetime.fromisoformat(v)
    except Exception:
        return None


ROWS = [
    # Data roles in Bengaluru / India
    _row(1, "Data Engineering Intern", "data_ai/data/data_eng", "Bengaluru, India", "india", rt="internship", emp="internship", skills=["python", "sql"]),
    _row(2, "Data Scientist", "data_ai/data/data_sci", "Bengaluru, India", "india", rt="new_grad"),
    _row(3, "Data Analyst", "data_ai/data/analytics", "Pune, India", "india", rt="junior", yoe=1),
    _row(4, "ML Engineer Intern", "data_ai/ai_ml/mle", "Hyderabad, India", "india", rt="internship", emp="internship"),
    _row(5, "NLP Research Intern", "data_ai/ai_ml/nlp", "Bengaluru, India", "india", rt="internship", emp="internship"),
    # Software
    _row(6, "Backend Engineer", "engineering/software/backend", "Bengaluru, India", "india", rt="new_grad", arr="remote"),
    _row(7, "Frontend Intern", "engineering/software/frontend", "Remote", "remote", rt="internship", emp="internship", scopes=[]),
    # Abroad
    _row(8, "Data Engineer", "data_ai/data/data_eng", "London, UK", "uk", rt="new_grad", visa=True, vlik=0.9),
    _row(9, "Data Engineer", "data_ai/data/data_eng", "Austin, TX", "us", rt="new_grad", visa=False),
    _row(10, "Data Engineer", "data_ai/data/data_eng", "Berlin, Germany", "de", rt="new_grad", vlik=0.2),
    # Unrelated fields, one using the person's skills
    _row(11, "Video Editor", "media/video", "Bengaluru, India", "india", rt="junior", skills=["premiere pro"]),
    _row(12, "Patent Engineer", "legal/ip", "Bengaluru, India", "india", rt="junior"),
    _row(13, "Staff Nurse", "healthcare/nursing", "Bengaluru, India", "india", rt="junior"),
    # Above entry level, stated
    _row(14, "Senior Data Engineer", "data_ai/data/data_eng", "Bengaluru, India", "india", rt="senior", yoe=6),
    # Part time and unpaid
    _row(15, "Data Entry (part time)", "data_ai/data/analytics", "Bengaluru, India", "india", rt="junior", emp="part_time"),
    _row(16, "Unpaid Data Intern", "data_ai/data/analytics", "Bengaluru, India", "india", rt="internship", emp="internship", unpaid=True),
    # Old posting
    _row(17, "Data Engineering Intern (old)", "data_ai/data/data_eng", "Bengaluru, India", "india", rt="internship", emp="internship", posted_days=60),
]


def _index(rows=ROWS):
    return fi.FeedIndex.load(_Conn(rows), _parse, yield_s=0)


class _Companies:
    def find(self, term, limit=300):
        return []


STUDENT = {"categories": ["data_ai/data", "data_ai/ai_ml"], "cities": ["bengaluru"], "location_countries": ["in"],
           "work_auth": {"in": ["citizen"]}, "employment_types": ["internship", "new_grad_program", "full_time"],
           "education": "bachelors", "education_status": "pursuing", "stage": "in_college", "exp": [0, 1],
           "grad_year": datetime.date.today().year + 1, "grad_month": 6,
           "skills": ["python", "premiere pro", "patent"]}


class EngineCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ix = _index()
        cls.eng = fi.Engine({"bengaluru": ["bengaluru", "bangalore"], "bangalore": ["bengaluru", "bangalore"]},
                            lambda: _Companies(), min_rows=1)

    def run_feed(self, prefs, **chips):
        r = self.eng.run(self.ix, prefs, dict(chips))
        ids = [int(self.ix.id[p]) for p in r.order]
        exact = [int(self.ix.id[p]) for p, e in zip(r.order, r.exact) if e]
        why = {int(self.ix.id[p]): fi.WHY_LABEL[int(w)] for p, w in zip(r.order, r.why)}
        return r, ids, exact, why


class TheProfileIsTheExactSet(EngineCase):
    def test_profile_sections_and_together(self):
        r, ids, exact, _ = self.run_feed(STUDENT)
        # Data/AI roles in India, entry level, paid: the exact matches. No "Posted within"
        # answer, so the old posting (17) is one too.
        self.assertEqual(sorted(exact), [1, 2, 3, 4, 5, 17])
        self.assertEqual(r.exact_total, 6)

    def test_internships_stay_exact_beside_full_time(self):
        """The #58 regression the first loosening draft reintroduced: Internship + Full time
        saved together dropped internships from the exact set (an AND of two columns)."""
        _, _, exact, _ = self.run_feed(STUDENT)
        self.assertIn(1, exact)
        self.assertIn(4, exact)

    def test_nothing_eligible_is_hidden(self):
        r, ids, _, _ = self.run_feed(STUDENT)
        for jid in (6, 7, 11, 12, 13, 15, 16, 17):
            self.assertIn(jid, ids, f"row {jid} is eligible and must be in the feed")
        self.assertEqual(r.total, len(ids))

    def test_eligibility_excludes(self):
        _, ids, _, _ = self.run_feed(STUDENT)
        self.assertNotIn(14, ids, "a stated senior role never reaches a student")
        self.assertNotIn(9, ids, "a US role that will not sponsor never reaches someone without US authorisation")


class SharedAnswers(EngineCase):
    """Two people with the same right to work share one mask, so nobody may write into it."""

    def test_the_route_mask_is_shared_and_read_only(self):
        other = dict(STUDENT, categories=["healthcare"], skills=["nursing"])
        a, b = (self.eng.route_mask(self.ix, p, ("authorized",)) for p in (STUDENT, other))
        self.assertIs(a, b)
        self.assertFalse(a.flags.writeable)
        self.assertIsNot(a, self.eng.route_mask(self.ix, dict(STUDENT, work_auth={"us": ["citizen"]}), ("authorized",)))

    def test_skill_counts_are_per_row(self):
        names = ("python", "sql", "nobody has this")
        want = [sum(1 for c in self.ix.skills_codes[a:b] if self.ix.v_skill.values[c] in names)
                for a, b in zip(self.ix.skills_ptr[:-1], self.ix.skills_ptr[1:])]
        self.assertEqual(self.ix.skill_counts(names).tolist(), want)
        self.assertTrue(any(want))
        self.assertEqual(self.ix.skill_counts(("nobody has this",)).tolist(), [0] * self.ix.n)


class ChipsNarrowTheirOwnSection(EngineCase):
    def test_a_field_chip_narrows_only_the_field(self):
        r, _, exact, why = self.run_feed(STUDENT, categories=["data_ai/data/data_eng"])
        self.assertEqual(sorted(exact), [1, 17])
        # The profile's other fields come right after, labelled as such.
        self.assertEqual(why[2], "Your other fields")

    def test_a_city_chip_narrows_inside_the_profiles_countries(self):
        _, _, exact, why = self.run_feed(STUDENT, cities=["bengaluru"])
        self.assertEqual(sorted(exact), [1, 2, 5, 17])
        self.assertIn(why[3], ("Your other places", "Elsewhere in the country"))

    def test_a_level_chip_narrows_only_the_level(self):
        _, _, exact, why = self.run_feed(STUDENT, role_types=["internship"])
        self.assertEqual(sorted(exact), [1, 4, 5, 17])
        self.assertEqual(why[2], "Different level")

    def test_chips_stack(self):
        _, _, exact, _ = self.run_feed(STUDENT, role_types=["internship"], cities=["bengaluru"])
        self.assertEqual(sorted(exact), [1, 5, 17])

    def test_posted_within_counts_into_the_exact_set(self):
        _, ids, exact, why = self.run_feed(STUDENT, posted_within_hours=24 * 7)
        self.assertNotIn(17, exact)
        self.assertIn(17, ids)
        _, _, exact30, _ = self.run_feed(STUDENT, posted_within_hours=24 * 90, categories=["data_ai/data/data_eng"])
        self.assertIn(17, exact30)

    def test_work_mode_chip(self):
        prof = dict(STUDENT, categories=["engineering/software"])
        _, _, exact, why = self.run_feed(prof, work_modes=["remote"])
        self.assertIn(6, exact)
        self.assertIn(7, exact, "a remote role open everywhere is a place match too")

    def test_shift_chip_keeps_roles_that_state_one_of_the_shifts(self):
        rows = [_row(900 + i, "Staff Nurse", "healthcare/nursing", "Pune, India", "india", shifts=s)
                for i, s in enumerate((["night"], ["day", "evening"], ["weekend"], [], None))]
        ix = fi.FeedIndex.load(_Conn(rows), _parse)
        eng = fi.Engine({}, lambda: _Companies(), min_rows=1)
        prof = {"categories": ["healthcare/nursing"], "work_auth": {"in": ["citizen"]}}

        def exact(**req):
            r = eng.run(ix, prof, req)
            return sorted(int(ix.id[i]) for i, e in zip(r.order, r.exact) if e), r
        self.assertEqual(exact()[0], [900, 901, 902, 903, 904])
        self.assertEqual(exact(shifts=["night"])[0], [900])
        ids, r = exact(shifts=["evening", "weekend"])
        self.assertEqual(ids, [901, 902])
        self.assertEqual(len(r.order), 5, "the others follow as similar roles, nothing is hidden")
        self.assertEqual(r.facets["shifts"], {"day": 1, "evening": 1, "night": 1, "rotating": 0, "weekend": 1, "as_needed": 0})
        # The saved answer ("I can work days") rules out only the role that states other hours.
        prof["shifts"] = ["day"]
        ids, r = exact()
        self.assertEqual(ids, [901, 902, 903, 904])
        why = {int(ix.id[i]): fi.WHY_LABEL[int(w)] for i, w in zip(r.order, r.why)}
        self.assertEqual((why[900], r.sections["shift"]), ("Different shift", "profile"))
        self.assertEqual(exact(shifts=["night"])[0], [900], "a chip wins over the profile")
        for anything in ([], ["day", "evening", "night", "rotating"], ["nonsense"], None):
            prof["shifts"] = anything
            self.assertEqual(len(exact()[0]), 5)

    def test_section_sources_are_reported(self):
        r, _, _, _ = self.run_feed(STUDENT, role_types=["internship"])
        self.assertEqual(r.sections["level"], "chip")
        self.assertEqual(r.sections["field"], "profile")


class DefaultsForUnansweredSections(EngineCase):
    def test_professionals_default_to_full_time_or_permanent(self):
        pro = {"categories": ["data_ai/data"], "location_countries": ["in"], "work_auth": {"in": ["citizen"]},
               "stage": "professional", "exp": [0, 3], "education": "bachelors"}
        _, ids, exact, why = self.run_feed(pro)
        self.assertNotIn(15, exact, "a part-time role is not a default exact match")
        self.assertIn(15, ids)
        self.assertEqual(fi.default_hours(pro), ["full_time", "permanent"])

    def test_students_default_to_no_hours_constraint(self):
        self.assertEqual(fi.default_hours(STUDENT), [])

    def test_unpaid_is_not_a_default_exact_match(self):
        _, ids, exact, why = self.run_feed(STUDENT)
        self.assertNotIn(16, exact)
        self.assertEqual(why[16], "Says it is unpaid")

    def test_signed_out_has_no_exact_line(self):
        r, _, _, _ = self.run_feed({})
        self.assertIsNone(r.exact_total)


class TheLooseningOrder(EngineCase):
    def test_close_before_far_and_skills_lift_far_rows(self):
        _, ids, exact, why = self.run_feed(STUDENT)
        far = [i for i in ids if why.get(i) in ("Matches your skills", "Different field")]
        # Video editor (premiere pro skill) and patent engineer (title word) before the nurse.
        self.assertLess(far.index(11), far.index(13))
        self.assertLess(far.index(12), far.index(13))
        self.assertEqual(why[11], "Matches your skills")
        self.assertEqual(why[13], "Different field")

    def test_a_different_level_weighs_more_than_another_city(self):
        """Narrowed to internships in Bengaluru: an internship in another Indian city is closer
        than a new-grad role in Bengaluru."""
        _, ids, exact, why = self.run_feed(STUDENT, role_types=["internship"], cities=["bengaluru"])
        self.assertNotIn(4, exact)
        self.assertLess(ids.index(4), ids.index(2))

    def test_city_ranks_above_the_rest_of_the_country(self):
        _, ids, exact, _ = self.run_feed(STUDENT)
        self.assertLess(ids.index(2), ids.index(3), "Bengaluru before Pune inside the exact matches")


class Routes(EngineCase):
    def test_profile_routes(self):
        self.assertEqual(fi.profile_routes({"work_auth": {"in": ["citizen"]}, "location_countries": ["in"]}),
                         ["authorized"])
        self.assertEqual(fi.profile_routes({"work_auth": {"in": ["citizen"]}, "location_countries": ["in", "uk"]}),
                         ["authorized", "sponsored"])
        self.assertEqual(fi.profile_routes({"work_auth": {"in": ["citizen"]}, "routes": ["borderless"]}),
                         ["authorized", "borderless"])
        self.assertEqual(fi.profile_routes({}), list(fi.ROUTES))

    def test_sponsored_route_admits_likely_sponsors_only(self):
        prof = dict(STUDENT, location_countries=["in", "uk", "us", "de"], routes=["sponsored"])
        _, ids, _, _ = self.run_feed(prof)
        self.assertIn(8, ids)
        self.assertNotIn(9, ids)
        self.assertNotIn(10, ids)

    def test_a_route_chip_narrows_eligibility(self):
        prof = dict(STUDENT, location_countries=["in", "uk"], routes=["sponsored"])
        _, ids_all, _, _ = self.run_feed(prof)
        _, ids_home, _, _ = self.run_feed(prof, routes=["authorized"])
        self.assertIn(8, ids_all)
        self.assertNotIn(8, ids_home)

    def test_a_cleared_role_needs_a_lasting_status_in_its_country(self):
        job = "Data Engineer", "data_ai/data/data_eng"
        ix = _index([_row(1, *job, "Austin, TX", "us", cleared=True), _row(2, *job, "Remote", "remote", scopes=[], cleared=True),
                     _row(3, *job, "", "unspecified", scopes=[], cleared=True), _row(4, *job, "Austin, TX", "us"),
                     _row(5, *job, "Remote", "remote", scopes=[]), _row(6, *job, "Pune, India", "india", cleared=True),
                     _row(7, *job, "Austin; Pune", "multiple", scopes=["us", "india"], cleared=True),
                     _row(8, *job, "Austin, TX", "us", vlik=0.9, hglob=True, cleared=True)])
        def seen(auth):
            m = self.eng.route_mask(ix, {"work_auth": auth}, fi.ROUTES)
            return None if m is None else [int(i) for i in ix.id[m]]
        self.assertEqual(sorted(seen({"us": ["citizen"]})), [1, 2, 3, 4, 5, 7, 8])
        self.assertEqual(sorted(seen({"us": ["authorised"]})), [1, 2, 3, 4, 5, 7, 8])
        self.assertEqual(sorted(seen({"us": ["f1_opt"]})), [4, 5])
        self.assertEqual(sorted(seen({"us": ["h1b"], "in": ["citizen"]})), [4, 5, 6, 7])
        self.assertEqual(sorted(seen({"in": ["citizen"]})), [5, 6, 7])
        self.assertEqual(sorted(seen({"us": ["need_sponsorship"]})), [5])
        self.assertIsNone(seen({}))

    def test_no_work_auth_means_no_route_restriction(self):
        prof = dict(STUDENT, work_auth={})
        _, ids, _, _ = self.run_feed(prof)
        self.assertIn(9, ids)


class Facets(EngineCase):
    def test_facets_count_what_a_chip_would_leave(self):
        r = self.eng.run(self.ix, STUDENT, {"facet_options": {
            "categories": ["data_ai/data/data_eng", "data_ai/ai_ml"], "cities": ["bengaluru"], "places": ["india"]}})
        self.assertEqual(r.facets["categories"]["data_ai/data/data_eng"], 2)
        self.assertEqual(r.facets["categories"]["data_ai/ai_ml"], 2)
        self.assertEqual(r.facets["cities"]["bengaluru"], 4)
        self.assertEqual(r.facets["levels"]["internship"], 4)


class TitlesAboveEntryLevel(unittest.TestCase):
    def test_sql_and_python_patterns_agree(self):
        import dashboard
        self.assertEqual(fi.SENIOR_TITLE_SQL_FALLBACK, dashboard.SENIOR_TITLE_SQL)

    def test_entry_level_names_are_not_senior(self):
        for title, senior in (("Senior Data Engineer", True), ("Sr. Analyst", True), ("Team Lead - Ops", True),
                              ("Head of Growth", True), ("Staff Software Engineer", True),
                              ("Principal Consultant", True), ("Lead Generation Executive", False),
                              ("Lead Gen Associate", False), ("Staff Nurse", False),
                              ("Staff Accountant", False), ("Data Analyst", False)):
            self.assertEqual(bool(fi.SENIOR_TITLE_RE.search(title)), senior, title)


class FieldOfStudyGates(unittest.TestCase):
    """Who can realistically be considered (feed_index.STRICT_GATES / SOFT_GATES)."""

    @classmethod
    def setUpClass(cls):
        gated = ("education", "education_field")
        rows = [
            _row(201, "Resident Physician", "healthcare/physician", "Bengaluru, India", "india", inferred=gated, edu="bachelors"),
            _row(202, "Medical Receptionist", "healthcare/physician", "Bengaluru, India", "india"),
            _row(203, "Backend Engineer", "engineering/software/backend", "Bengaluru, India", "india", inferred=gated,
                 edu="bachelors", skills=["python", "django"]),
            _row(204, "Frontend Engineer", "engineering/software/frontend", "Bengaluru, India", "india", inferred=gated,
                 edu="bachelors", skills=["react"], org="startup"),
            _row(205, "Graphic Designer", "design/graphic", "Bengaluru, India", "india"),
            _row(206, "IT Support Technician", "engineering/it_support", "Bengaluru, India", "india", inferred=gated, edu="diploma"),
            _row(207, "Associate Advocate", "legal/litigation", "Bengaluru, India", "india", inferred=gated, edu="bachelors"),
        ]
        cls.ix = fi.FeedIndex.load(_Conn(rows), _parse, yield_s=0)
        cls.eng = fi.Engine({}, lambda: _Companies(), min_rows=1)
        cls.base = {"location_countries": ["in"], "work_auth": {"in": ["citizen"]}, "education": "bachelors",
                    "stage": "professional", "exp": [0, 3], "categories": ["design"]}

    def ids(self, **extra):
        r = self.eng.run(self.ix, dict(self.base, **extra), {})
        return {int(self.ix.id[p]) for p in r.order}

    def test_an_engineer_is_open_to_design_but_never_physician_or_advocate(self):
        got = self.ids(field_of_study="cs")
        self.assertTrue({203, 204, 205, 206} <= got)
        self.assertNotIn(201, got)
        self.assertNotIn(207, got)

    def test_support_roles_filed_under_a_gated_field_stay_open(self):
        self.assertIn(202, self.ids(field_of_study="cs"))

    def test_a_humanities_graduate_needs_proof_of_work_for_engineering(self):
        got = self.ids(field_of_study="literature")
        self.assertNotIn(203, got)
        self.assertNotIn(204, got)
        self.assertIn(205, got)
        self.assertIn(206, got, "IT support is hired on certifications, not a degree")

    def test_two_skills_or_a_startup_skill_count_as_proof_of_work(self):
        got = self.ids(field_of_study="literature", skills=["python", "django"])
        self.assertIn(203, got)
        got = self.ids(field_of_study="literature", skills=["react"])
        self.assertIn(204, got, "a startup listing one of their skills considers them")
        self.assertNotIn(203, got)

    def test_a_picked_field_is_never_gated(self):
        self.assertIn(201, self.ids(field_of_study="cs", categories=["healthcare/physician"]))

    def test_unknown_field_of_study_widens(self):
        self.assertTrue({201, 203, 207} <= self.ids())

    def test_gates_are_off_for_the_parity_audit(self):
        eng = fi.Engine({}, lambda: _Companies(), min_rows=1, field_gates=False)
        r = eng.run(self.ix, dict(self.base, field_of_study="cs"), {})
        self.assertIn(201, {int(self.ix.id[p]) for p in r.order})


class WarmUpRuns(unittest.TestCase):
    """The dashboard's warm-up hooks must run to the end: a failure there is only a logged
    warning in production (it once aborted on a NameError, leaving every first feed cold)."""

    def test_build_and_delta_warm_ups_complete(self):
        import dashboard
        ix = _index()
        saved = dashboard._CITY_OPTIONS.get("data")
        dashboard._CITY_OPTIONS["data"] = {"india": [{"value": "bengaluru", "label": "Bengaluru", "count": 9}]}
        try:
            dashboard._warm_feed_index(ix)
            dashboard._warm_rows(ix)
        finally:
            dashboard._CITY_OPTIONS["data"] = saved
        self.assertIn("_sv", ix.__dict__)


class Search(EngineCase):
    def test_search_is_a_hard_filter(self):
        _, ids, _, _ = self.run_feed(STUDENT, search="patent")
        self.assertEqual(ids, [12])


class Shortcuts(unittest.TestCase):
    """The faster forms give exactly what the plain ones do."""

    def test_sort_is_stable(self):
        rng = np.random.default_rng(7)
        for size, top in ((0, 5), (1, 5), (5000, 3), (5000, 2000), (5000, 1 << 62)):
            key = rng.integers(0, top, size)
            np.testing.assert_array_equal(fi._stable_argsort(key), np.argsort(key, kind="stable"))

    def test_copies_keep_the_first(self):
        rng = np.random.default_rng(7)
        ix = fi.FeedIndex()
        ix.n = 3000
        ix._cache, ix._cache_bytes, ix._lock = fi.OrderedDict(), 0, fi.threading.Lock()
        ix.company, ix.title, ix.loc = (rng.integers(0, 12, ix.n).astype(np.int32) for _ in range(3))
        ix.alive = rng.random(ix.n) < 0.9
        order = rng.permutation(np.flatnonzero(ix.alive))
        seen, want = set(), []
        for row in order:
            k = (ix.company[row], ix.title[row], ix.loc[row])
            if k not in seen:
                seen.add(k)
                want.append(row)
        self.assertLess(len(want), len(order))
        np.testing.assert_array_equal(fi._drop_copies(order, ix.copy_groups()), want)

    def test_skill_counts(self):
        rows = [["python", "sql"], [], ["go"], ["sql", "python", "go"], []]
        ix = fi.FeedIndex()
        ix.n = len(rows)
        ix._cache, ix._cache_bytes, ix._lock = fi.OrderedDict(), 0, fi.threading.Lock()
        ix.v_skill = fi._Vocab()
        ix.skills_codes = np.array([ix.v_skill.code(s) for r in rows for s in r], dtype=np.int32)
        ix.skills_ptr = np.cumsum([0] + [len(r) for r in rows])
        self.assertEqual(ix.skill_counts(("python", "sql", "cobol")).tolist(), [2, 0, 0, 2, 0])
        ix.skills_codes, ix.skills_ptr = ix.skills_codes[:0], np.zeros(ix.n + 1, dtype=np.int64)
        ix._cache.clear()
        self.assertEqual(ix.skill_counts(("python",)).tolist(), [0] * ix.n)


class Deltas(unittest.TestCase):
    def test_a_delta_appends_new_rows_and_sync_drops_closed_ones(self):
        base = _index(ROWS[:10])
        ix = fi.FeedIndex.load(_Conn(ROWS), _parse, base=base, yield_s=0)
        self.assertEqual(ix.n, len(ROWS))
        dropped = ix.sync_alive(np.array([r[0] for r in ROWS if r[0] != 2]))
        self.assertEqual(dropped, 1)
        eng = fi.Engine({}, lambda: _Companies(), min_rows=1)
        r = eng.run(ix, STUDENT, {})
        self.assertNotIn(2, [int(ix.id[p]) for p in r.order])


class LiveDeltaKeepsServing(unittest.TestCase):
    """Prod, 2026-10-10: a minute after the first build, every index request failed with
    "index ... out of bounds" and fell back to SQL. The delta carried the base snapshot's
    cached lookup tables (sized to the old vocabularies) into the new snapshot, whose rows
    use codes the delta had just appended (a new category, country, title, skill)."""

    def test_requests_work_after_a_delta_that_adds_new_vocabulary(self):
        rows = list(ROWS)
        conn = _Conn(rows)
        live = fi.LiveIndex(_Pool(conn), _parse)
        live.current = fi.FeedIndex.load(conn, _parse, yield_s=0)
        eng = fi.Engine({"bengaluru": ["bengaluru"]}, lambda: _Companies(), min_rows=1)
        req = {"facet_options": {"categories": ["data_ai/data", "data_ai/ai_ml"], "cities": ["bengaluru"],
                                 "places": ["india"]}}
        eng.run(live.current, STUDENT, dict(req))                 # warms the base's tables
        eng.run(live.current, STUDENT, {"search": "data"})
        rows += [
            _row(101, "Research Scientist, Speech", "data_ai/research/speech", "Singapore", "sg",
                 rt="new_grad", skills=["kaldi", "python"], visa=True, vlik=0.9),
            _row(102, "Quantum Software Intern", "engineering/quantum", "Zurich", "ch",
                 rt="internship", emp="internship", scopes=["ch", "de"], visa=True, vlik=0.9),
        ]
        live.delta()
        ix = live.current
        self.assertEqual(ix.n, len(rows))
        r = eng.run(ix, dict(STUDENT, location_countries=["in", "sg", "ch"]), dict(req))
        ids = [int(ix.id[p]) for p in r.order]
        self.assertIn(101, ids)
        r2 = eng.run(ix, dict(STUDENT, location_countries=["in", "ch"]), {"search": "quantum"})
        self.assertEqual([int(ix.id[p]) for p in r2.order], [102])


class SnapshotSurvivesRestart(unittest.TestCase):
    """Prod, 2026-12-10: every restart (each deploy, 15 that day) left the feed without its
    index for 400-650 s while a full build ran; the SQL fallback could not keep up and people
    saw "Couldn't load jobs". The last full build is now kept on disk and served at start."""

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "feed_index.pkl")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def _live(self, conn, **kw):
        return fi.LiveIndex(_Pool(conn), _parse, snapshot_path=self.path, **kw)

    def test_restart_serves_the_saved_build_then_applies_the_delta(self):
        rows = list(ROWS)
        conn = _Conn(rows)
        first = self._live(conn)
        ix = fi.FeedIndex.load(conn, _parse, yield_s=0)
        first.save_snapshot(ix)
        self.assertTrue(os.path.exists(self.path))
        rows.append(_row(101, "Research Scientist, Speech", "data_ai/research/speech", "Singapore",
                         "sg", rt="new_grad", skills=["kaldi", "python"], visa=True, vlik=0.9))
        second = self._live(conn)
        self.assertTrue(second.restore())
        self.assertTrue(second.ready())
        self.assertEqual(second.current.n, len(rows))       # the delta ran after the restore
        eng = fi.Engine({"bengaluru": ["bengaluru"]}, lambda: _Companies(), min_rows=1)
        r = eng.run(second.current, dict(STUDENT, location_countries=["in", "sg"]), {})
        self.assertIn(101, [int(second.current.id[p]) for p in r.order])

    def test_an_old_or_foreign_snapshot_is_not_used(self):
        conn = _Conn(list(ROWS))
        live = self._live(conn, snapshot_max_age_s=60)
        ix = fi.FeedIndex.load(conn, _parse, yield_s=0)
        ix.built_at -= 3600
        live.save_snapshot(ix)
        self.assertIsNone(live.load_snapshot())
        ix.built_at += 3600
        live.save_snapshot(ix)
        import pickle
        with open(self.path, "rb") as f:
            payload = pickle.load(f)
        payload["key"] = "other code"
        with open(self.path, "wb") as f:
            pickle.dump(payload, f)
        self.assertIsNone(live.load_snapshot())

    def test_no_path_means_no_snapshot(self):
        live = fi.LiveIndex(_Pool(_Conn(list(ROWS))), _parse)
        self.assertFalse(live.restore())



class LevelWindowForRanking(unittest.TestCase):
    """profile_level_window: "Full time" expands to the whole ladder, but a five-year
    professional's exact set should not hold junior and new-grad roles (PersonaBench g2,
    research/results/personabench-offline-baseline-2027-01-02-g2.md). Ranking only."""
    ALL = {"new_grad", "junior", "mid", "senior", "lead_exec", "founding_engineer"}

    def test_floor_rises_with_years(self):
        self.assertEqual(fi.profile_level_window({"exp": [4, 8]}, self.ALL),
                         {"mid", "senior", "founding_engineer"})
        self.assertEqual(fi.profile_level_window({"exp": [2, 3]}, self.ALL),
                         {"junior", "mid", "senior", "lead_exec", "founding_engineer"} - {"lead_exec"})
        self.assertEqual(fi.profile_level_window({"exp": [9, 15]}, self.ALL),
                         {"senior", "lead_exec", "founding_engineer"})

    def test_students_and_leadership_track_keep_their_levels(self):
        stud = {"stage": "in_college", "exp": [0, 1]}
        self.assertEqual(fi.profile_level_window(stud, {"internship", "junior"}), {"internship", "junior"})
        lead = {"exp": [5, 8], "leadership_track": True}
        self.assertIn("lead_exec", fi.profile_level_window(lead, self.ALL))

    def test_never_empties_and_ignores_unstated_years(self):
        self.assertEqual(fi.profile_level_window({"exp": [6, 8]}, {"junior"}), {"junior"})
        self.assertEqual(fi.profile_level_window({}, self.ALL), self.ALL)


SENIOR_ROWS = [
    _row(101, "Junior Software Engineer", "engineering/software/backend", "Bengaluru, India", "india", rt="junior", yoe=1),
    _row(102, "Senior Data Engineer", "data_ai/data/data_eng", "Bengaluru, India", "india", rt="senior", yoe=8),
    _row(103, "Data Engineer", "data_ai/data/data_eng", "Bengaluru, India", "india", rt="mid", yoe=2,
         inferred=("seniority", "experience")),
    _row(104, "Software Engineer", "engineering/software/backend", "Bengaluru, India", "india", rt="mid", yoe=5),
    _row(105, "Staff Backend Engineer", "engineering/software/backend", "Bengaluru, India", "india", rt="senior", yoe=10),
]
SENIOR = {"categories": ["engineering/software"], "cities": ["bengaluru"], "location_countries": ["in"],
          "work_auth": {"in": ["citizen"]}, "employment_types": ["full_time"], "education": "masters",
          "education_status": "completed", "stage": "professional", "exp": [9, 15]}


class LevelDistanceOrdersTheCloseRows(unittest.TestCase):
    """PersonaBench g2: a level two rungs off is further than a neighbouring field at their level,
    and a guessed level is not charged as a miss for someone past their first two years."""
    @classmethod
    def setUpClass(cls):
        cls.ix = fi.FeedIndex.load(_Conn(SENIOR_ROWS), _parse, yield_s=0)
        cls.eng = fi.Engine({}, lambda: _Companies(), min_rows=1)

    def order(self, prefs):
        r = self.eng.run(self.ix, prefs, {})
        return [int(self.ix.id[p]) for p in r.order], [int(self.ix.id[p]) for p, e in zip(r.order, r.exact) if e]

    def test_senior_order(self):
        ids, exact = self.order(SENIOR)
        self.assertEqual(exact, [105])
        # own field one rung off, then the neighbouring field (stated senior, guessed mid),
        # then own field two rungs off
        self.assertLess(ids.index(104), ids.index(102))
        self.assertLess(ids.index(102), ids.index(101))
        self.assertLess(ids.index(103), ids.index(101))


class HoursOnlyProfilesStillHaveALevel(unittest.TestCase):
    def test_part_time_returner_gets_levels_from_years(self):
        p = {"employment_types": ["part_time"], "exp": [4, 8], "stage": "professional",
             "education_status": "completed", "categories": ["healthcare/nursing"], "location_countries": ["ca"]}
        sec = fi.section_values(p, {}, None)
        self.assertEqual(sec["kind"], (["founding_engineer", "mid", "senior"], ["part_time"]))
        self.assertEqual(sec["_src"]["level"], "default")

    def test_no_years_no_level(self):
        p = {"employment_types": ["part_time"], "stage": "professional", "categories": ["healthcare/nursing"]}
        self.assertIsNone(fi.section_values(p, {}, None)["_src"]["level"])


class OneEmployerDoesNotFillTheScreen(unittest.TestCase):
    def test_spread_inside_a_block_only(self):
        order = np.arange(8)
        company = np.array([1, 1, 1, 1, 1, 2, 3, 1])
        block = np.array([0, 0, 0, 0, 0, 0, 0, 5])          # the last row is a looser block
        out = fi._spread_employers(order, company, block, 2).tolist()
        self.assertEqual(out, [0, 1, 5, 6, 2, 3, 4, 7])
        self.assertEqual(out[-1], 7, "a looser row never climbs into a closer block")

    def test_blocks_keep_their_order_whatever_their_keys(self):
        out = fi._spread_employers(np.arange(4), np.array([1, 1, 2, 2]), np.array([9, 9, 3, 3]), 1).tolist()
        self.assertEqual(out, [0, 1, 2, 3])

    def test_off(self):
        self.assertEqual(fi._spread_employers(np.arange(3), np.array([1, 1, 1]), np.zeros(3), 0).tolist(), [0, 1, 2])
ABROAD_ROWS = [
    _row(201, "Data Analyst", "data_ai/data/analytics", "Berlin, Germany", "de", rt="junior"),
    _row(202, "Data Analyst", "data_ai/data/analytics", "Amsterdam, Netherlands", "nl", rt="junior", vlik=0.7),
    _row(203, "Data Analyst", "data_ai/data/analytics", "London, UK", "uk", rt="junior", vlik=0.7),
    _row(204, "Product Analyst", "product/biz_analysis", "Munich, Germany", "de", rt="junior"),
]
ABROAD = {"categories": ["data_ai/data"], "cities": ["berlin"], "location_countries": ["de", "nl"],
          "work_auth": {"de": ["citizen"], "nl": ["need_sponsorship"]}, "employment_types": ["full_time"],
          "education": "bachelors", "education_status": "completed", "stage": "professional", "exp": [1, 3]}


class SponsorshipWhereTheyAsked(unittest.TestCase):
    """A role reached only by sponsorship in a country the person did not name sits in the far
    band (PersonaBench: most Leak@50 rows were UK roles shown to people asking about one other
    country). Still in the feed: eligibility is unchanged."""
    @classmethod
    def setUpClass(cls):
        cls.ix = fi.FeedIndex.load(_Conn(ABROAD_ROWS), _parse, yield_s=0)
        cls.eng = fi.Engine({}, lambda: _Companies(), min_rows=1)

    def test_unnamed_country_is_far(self):
        r = self.eng.run(self.ix, ABROAD, {})
        band = {int(self.ix.id[p]): int(b) for p, b in zip(r.order, r.band)}
        self.assertIn(203, band, "still eligible through the sponsored route")
        self.assertEqual(band[203], 2)
        self.assertLessEqual(band[202], 1, "the country they asked sponsorship for stays close")
        ids = [int(self.ix.id[p]) for p in r.order]
        self.assertLess(ids.index(204), ids.index(203), "a home role in a neighbouring field comes first")

if __name__ == "__main__":
    unittest.main(verbosity=2)
