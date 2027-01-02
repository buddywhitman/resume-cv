"""The feed's in-memory index: every active job as numpy columns, queried without SQL.

Why this exists. Until October 2026 every filter-pane click rebuilt the feed in Postgres: a
COUNT and a ranked page over ~540k rows with a long CASE expression per row. Measured on prod
(Axiom, 3 days): p50 2.9 s, p95 44 s for an uncached build, 16 s for a search, against a
browser that gives up at 15 s. People clicked a chip, saw nothing change for several seconds,
clicked more chips (each one queueing another build), and concluded the filters did nothing.

Here the active rows are loaded once into dictionary-encoded numpy columns (about 60 MB for
540k rows), refreshed in the background, and every request is a handful of vectorised masks
over them: eligibility, the exact set, the loosening ladder, the order and the facet counts
all come from memory in tens of milliseconds. Postgres is touched only to read the ~200 cards
on the page, by primary key.

The feed model this implements (issue #129):

  * Eligibility excludes, and only eligibility: a stated degree above the person's, stated
    years or level above their range, entry level only while studying, work-authorisation
    routes, sources they turned off, and the search box. Same rules as
    dashboard.build_scored_jobs, which stays as the fallback and the reference.
  * Exact matches: every section of the profile AND-ed (field, place, level and hours, work
    mode, company type, pay, posted within). A filter-pane chip replaces the profile's answer
    for its own section only, so chips narrow and everything not touched in the pane keeps
    the profile's answer. A section the profile never answered uses a sensible default
    (full time or permanent for anyone past study, paid roles) or no constraint.
  * Everything else the person is eligible for follows the exact matches, closest first:
    their other picks, related fields and nearby places, then skill matches in unrelated
    fields, then the rest. Nothing eligible is ever hidden.
"""
from __future__ import annotations

import array
import ctypes
import datetime
import gc
import os
import hashlib
import json
import logging
import pickle
import re
import threading
import time
from collections import OrderedDict

import numpy as np

import feed_relax
import feed_search
import inference
import shift_tags
import taxonomy
import work_history
from suitability_scorer import wanted_role_types, is_fresher, _full_time_for

log = logging.getLogger("job_scraper.feed_index")

STRICT_COLUMNS = {"domain": ("v_dom", "dom", "tech"), "role_type": ("v_rt", "rt", "internship"),
                  "location_scope": ("v_scope", "scope", "unspecified"), "work_mode": ("v_arr", "arr", "unspecified")}
INF_BITS = {"education": 1, "experience": 2, "seniority": 4, "work_arrangement": 8, "education_field": 16,
            "location_scope": 32}
_GRADE_RE = re.compile(r"\b(ii|iii|iv)\b", re.I)
# A title stating it is above entry, written once for Postgres (\m/\M) and read by Python as \b.
# dashboard.SENIOR_TITLE_SQL is this same string (a test pins them together).
#  * an entry marker anywhere in the title wins over the rank words around it ("Junior Art
#    Director", "Entry Level Marketing Lead", "Jr/Sr Engineer"), except ranks that are never
#    entry (vp, vice president, chief, head of);
#  * ordinary senses of rank words do not count: "Senior Living Specialist", "Principal's
#    Office Assistant", "Lead Generation Associate", "Staff Nurse", "Staff Accountant".
_ENTRY_WORDS_SQL = (r"(?:junior|jr|entry[\s-]?level|trainee|fresher|new\s+grad(?:uate)?|recent\s+grad(?:uate)?"
                    r"|graduate\s+(?:engineer|analyst|program\w*|scheme)|early[\s-]?career|intern|beginner)")
SENIOR_TITLE_SQL_FALLBACK = (
    r"\m(?:vp|chief)\M|\mvice president\M|\mhead of\M|\mmanaging director\M"
    r"|^(?!.*\m" + _ENTRY_WORDS_SQL + r"\M).*(?:"
    r"\m(?:senior(?!\s+(?:living|care|citizens?|center|centre|housing|lifestyle|companion|adults?)\M)|sr|principal(?![\u2019\x27]s)|director|architect"
    r"|distinguished|lead(?!\s*gen))\M"
    r"|\mgeneral manager\M|\mengineering manager\M|\mgroup (?:product )?manager\M"
    r"|\mstaff\s+(?:software|data|machine|ml|research|product|security|site|platform|backend|frontend|full"
    r"|mobile|systems|hardware|cloud|devops|engineer|scientist|designer|architect))")
SENIOR_TITLE_RE = re.compile(SENIOR_TITLE_SQL_FALLBACK.replace(r"\m", r"\b").replace(r"\M", r"\b"),
                             re.I | re.S)
# Titles naming a role with direct reports (taxonomy._TITLE_MANAGER) for Postgres: \b is a
# backspace in its regex dialect, \y the word boundary. Bit 4 of `grade`.
MANAGER_TITLE_SQL = taxonomy._TITLE_MANAGER.pattern.replace(r"\b", r"\y").replace("'", "''")
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#.&\-]*")
NULL = "~null~"                # a NULL text column, kept apart from '' and 'unspecified'

# Hours & contract (employment_type) chips. Everything else onboarding offers in the same list
# (internship, new grad programme, campus hire, trainee, apprenticeship) is a level, read by
# suitability_scorer.wanted_role_types.
HOURS_KINDS = ("full_time", "part_time", "permanent", "contract", "freelance", "volunteer")
NOT_FULL_TIME = ("part_time", "part-time", "parttime", "volunteer", "freelance")
NOT_PERMANENT = ("contract", "freelance", "volunteer", "fellowship", "postdoc",
                 "apprenticeship", "internship", "trainee")
EDUCATION_LADDER = ("high_school", "diploma", "bachelors", "masters", "phd")
EDUCATION_ALIASES = {"md": "phd", "jd": "phd"}
NEW_GRAD_HORIZON_MONTHS = 18
STALE_AGGREGATOR_S = 7 * 86400
# Every other row too: the 8-hourly scrape re-stamps `last_seen_at` on each row a board lists. A row
# nobody has re-seen for this long was dropped from its board, or sits past a read cap / on a board
# that cannot be read (Citi's Workday board is capped and often rate limited), and the liveness
# sweep has not confirmed it. It stays in the table for the sweep, but is not shown as a live role.
STALE_ROW_S = int(float(os.environ.get("FEED_STALE_DAYS", "6")) * 86400)
SOURCE_PLATFORMS = (("linkedin", "linkedin.com"), ("unstop", "unstop.com"))
ROUTES = ("authorized", "sponsored", "borderless")

# Insurance agencies that post the same commission sales seat under hundreds of titles ("Remote
# Benefits Coordinator", "Customer Service Representative"): 232 of one person's first 560 exact
# matches. Their rows stay findable but never count as exact. The parent "Globe Life" is not matched.
_COMMISSION_AGENCY_RE = re.compile(
    r"\bao globe life\b|\bglobe life (?:ao|ail)\b|\bamerican income life\b|\bspade recruiting\b", re.I)

# Why a row sits under the similar-roles card, most important first.
WHY = {
    "field_profile": "Your other fields", "field_root": "Same field, broader role",
    "field_adjacent": "Related field", "field_skills": "Matches your skills",
    "field_far": "Different field", "place_profile": "Your other places",
    "place_country": "Elsewhere in the country", "place_unknown": "Location not stated",
    "place_near": "Nearby country", "place_region": "Nearby region", "place_far": "Farther away",
    "level": "Different level", "hours": "Different hours or contract", "mode": "Different work mode",
    "shift": "Shift not stated or different", "shift_other": "Different shift",
    "org": "Different company type", "pay": "Says it is unpaid", "agency": "Commission insurance sales", "fresh": "Posted earlier",
}


WHY_KEYS = [""] + list(WHY)
WHY_CODE = {k: i for i, k in enumerate(WHY_KEYS)}
WHY_LABEL = [""] + [WHY[k] for k in WHY]


class _Vocab:
    """String -> small int, in first-seen order."""
    __slots__ = ("codes", "values", "norm")

    def memo(self, name: str) -> dict:
        """A per-vocabulary cache keyed by code (normalised text for the D1 twin check). A
        snapshot pickled before the slot existed gets an empty one."""
        try:
            d = self.norm
        except AttributeError:
            d = self.norm = {}
        return d.setdefault(name, {})

    def __init__(self, first=()):
        self.codes, self.values = {}, []
        for v in first:
            self.code(v)

    def code(self, v):
        if self.codes is None:            # append-only: duplicates are harmless here
            self.values.append(v)
            return len(self.values) - 1
        c = self.codes.get(v)
        if c is None:
            c = self.codes[v] = len(self.values)
            self.values.append(v)
        return c

    def append_only(self):
        """Drop the lookup dict (titles: 325k entries, ~40 MB). Matching on these columns goes
        through pyarrow over `values`, never by code lookup, so only new rows need a code."""
        self.codes = None

    def has(self, v):
        return self.codes is not None and v in self.codes

    def find(self, wanted) -> np.ndarray:
        """The codes of `wanted`. An append-only vocabulary has no lookup dict (append_only), and walking its
        350,000 strings took 16 ms, four times for one map page: this looks the strings up by checksum (8 bytes each)
        and compares only the few that share one."""
        if self.codes is not None:
            return np.array(sorted({self.codes[v] for v in wanted if v in self.codes}), dtype=np.int64)
        import zlib
        n, kept = len(self.values), self.memo("by_sum")
        made = kept.get("at")
        if made is None or n - made[0] > 5000:         # new strings are appended; the few since are walked below
            sums = np.fromiter((zlib.crc32(v.encode("utf-8", "surrogatepass")) for v in self.values[:n]), np.uint32, n)
            order = np.argsort(sums, kind="stable").astype(np.int32)
            made = kept["at"] = (n, sums[order], order)
        upto, sums, order = made
        want = {v for v in wanted if isinstance(v, str)}
        out = [c for c in range(upto, n) if self.values[c] in want]
        for v in want:
            s = np.uint32(zlib.crc32(v.encode("utf-8", "surrogatepass")))
            a, b = np.searchsorted(sums, s, "left"), np.searchsorted(sums, s, "right")
            out += [int(c) for c in order[a:b] if self.values[c] == v]
        return np.array(sorted(out), dtype=np.int64)

    def mask(self, wanted) -> np.ndarray:
        """Boolean table over the vocabulary: True for the codes of `wanted`."""
        t = np.zeros(len(self.values) + 1, dtype=bool)
        if self.codes is None:
            want = set(wanted)
            for i, v in enumerate(self.values[:]):
                if v in want:
                    t[i] = True
            return t
        for v in wanted:
            c = self.codes.get(v)
            if c is not None:
                t[c] = True
        return t


_TABLE_BUDGET = int(os.environ.get("FEED_INDEX_TABLE_MB", "48")) << 20


from role_identity import norm_company as _norm_company, norm_title as _norm_title  # noqa: E402  (one rule, shared with ingest)


def _nbytes(v) -> int:
    if isinstance(v, np.ndarray):
        return int(v.nbytes)
    if isinstance(v, tuple):
        return sum(_nbytes(x) for x in v)
    try:
        return int(v.nbytes)            # pyarrow arrays
    except Exception:
        return 1024


def _text_match_arr(arr, variant: str) -> np.ndarray:
    """Bool table (+1 trailing slot) over a pyarrow string array: feed_search._text_match's rule
    (short or non-alphanumeric variants match whole words, longer ones anywhere)."""
    import pyarrow.compute as pc
    t = np.zeros(len(arr) + 1, dtype=bool)
    if not len(arr):
        return t
    if len(variant) <= 3 or not re.fullmatch(r"[a-z0-9 ]+", variant):
        m = pc.match_substring_regex(arr, "(^|[^a-z0-9])" + re.escape(variant) + "($|[^a-z0-9])")
    else:
        m = pc.match_substring(arr, variant)
    t[:len(arr)] = m.to_numpy(zero_copy_only=False)
    return t


def _active_ids(conn) -> np.ndarray:
    """Every active job id, through COPY into numpy: iterating ~550k rows as Python tuples
    every minute held the GIL long enough to stall requests on the edge's one core."""
    import io
    buf = io.BytesIO()
    with conn.cursor() as cur:
        if hasattr(cur, "copy_expert"):
            cur.copy_expert("COPY (SELECT id FROM jobs WHERE is_active) TO STDOUT", buf)
        else:                                    # test doubles
            cur.execute("SELECT id FROM jobs WHERE is_active")
            return np.fromiter((r[0] for r in cur), dtype=np.int64)
    if not buf.getbuffer().nbytes:
        return np.zeros(0, dtype=np.int64)
    import pyarrow as pa
    import pyarrow.csv as pcsv
    buf.seek(0)
    tbl = pcsv.read_csv(buf, read_options=pcsv.ReadOptions(column_names=["id"]),
                        convert_options=pcsv.ConvertOptions(column_types={"id": pa.int64()}))
    return tbl.column(0).to_numpy()


def _csr_any(ptr: np.ndarray, codes: np.ndarray, table: np.ndarray) -> np.ndarray:
    """Per row: does any of its array values hit `table`? (`location_scopes && arr`)."""
    if not len(codes):
        return np.zeros(len(ptr) - 1, dtype=bool)
    hit = table[codes].astype(np.int32)
    csum = np.concatenate(([0], np.cumsum(hit)))
    return (csum[ptr[1:]] - csum[ptr[:-1]]) > 0


def _csr_permute(ptr: np.ndarray, codes: np.ndarray, order: np.ndarray):
    """(ptr, codes) with the rows taken in `order`, vectorised."""
    lens = (ptr[1:] - ptr[:-1])[order].astype(np.int64)
    new_ptr = np.concatenate(([0], np.cumsum(lens))).astype(ptr.dtype)
    if not len(codes) or not lens.sum():
        return new_ptr, codes[:0] if not len(codes) else codes[:0].copy()
    starts = ptr[:-1][order].astype(np.int64)
    within = np.arange(int(lens.sum()), dtype=np.int64) - np.repeat(new_ptr[:-1].astype(np.int64), lens)
    return new_ptr, codes[np.repeat(starts, lens) + within]


def _csr_count(ptr: np.ndarray, codes: np.ndarray, table: np.ndarray) -> np.ndarray:
    if not len(codes):
        return np.zeros(len(ptr) - 1, dtype=np.int32)
    hit = table[codes].astype(np.int32)
    csum = np.concatenate(([0], np.cumsum(hit)))
    return (csum[ptr[1:]] - csum[ptr[:-1]]).astype(np.int32)


# --- loading -------------------------------------------------------------------------------

LOAD_SQL = """
SELECT id, company, LOWER(title), LOWER(COALESCE(location, '')), LOWER(url),
       COALESCE(is_aggregator, FALSE),
       COALESCE(EXTRACT(EPOCH FROM COALESCE(last_seen_at, scraped_at)), 0)::bigint,
       COALESCE(EXTRACT(EPOCH FROM scraped_at), 0)::bigint,
       posted_at, LOWER(role_type), LOWER(employment_type), LOWER(education_req), yoe_min,
       inferred_signals, LOWER(location_scope), location_scopes, LOWER(COALESCE(work_arrangement, '')),
       visa_supported, visa_likelihood, requires_local_residence, hires_globally, category_path,
       LOWER(COALESCE(org_type, '')), pay_kind IS NOT NULL, tech_stack,
       LOWER(COALESCE(industry_domain, '')), (salary_min IS NOT NULL OR salary_max IS NOT NULL),
       8 * (COALESCE(clearance_req, 'none') <> 'none')::int
         + CASE citizenship_req WHEN 'resident' THEN 16 WHEN 'citizen' THEN 32 ELSE 0 END,      -- CLEARED, RESIDENT, CITIZEN
       shifts
FROM jobs_now WHERE is_active AND id > %s ORDER BY id
"""


# The full build: Postgres computes every numeric and derived column and streams them out with
# COPY ... CSV into a temp file, pyarrow parses that in C++ (0.5 s for 540k rows) and
# dictionary-encodes the strings, and Python only ever touches distinct values. Almost none of
# it is CPU in this process, which matters: the dashboard container has half a core. The
# per-row Python path (`FeedIndex.load`, LOAD_SQL) stays for the small minute-by-minute deltas.
# No ORDER BY: nothing needs the rows sorted, and sorting by id forced an index scan.
FAST_SQL = r"""
SELECT id, COALESCE(company, ''), LOWER(COALESCE(title, '')), LOWER(COALESCE(location, '')),
       CASE WHEN is_aggregator IS TRUE THEN
            CASE WHEN LOWER(url) LIKE '%linkedin.com%' THEN 1 WHEN LOWER(url) LIKE '%unstop.com%' THEN 2 ELSE 3 END
            ELSE 0 END,
       CASE WHEN is_aggregator IS TRUE THEN 1 ELSE 0 END,
       COALESCE(EXTRACT(EPOCH FROM COALESCE(last_seen_at, scraped_at)), 0)::bigint,
       COALESCE(EXTRACT(EPOCH FROM scraped_at), 0)::bigint,
       COALESCE(posted_at, ''),
       COALESCE(LOWER(role_type), '~null~'), COALESCE(LOWER(employment_type), '~null~'),
       COALESCE(LOWER(education_req), '~null~'), COALESCE(LEAST(GREATEST(yoe_min, -1), 32000), -1),
       ('education' = ANY(COALESCE(inferred_signals, '{}')))::int
         + 2 * ('experience' = ANY(COALESCE(inferred_signals, '{}')))::int
         + 4 * ('seniority' = ANY(COALESCE(inferred_signals, '{}')))::int
         + 8 * ('work_arrangement' = ANY(COALESCE(inferred_signals, '{}')))::int
         + 16 * ('education_field' = ANY(COALESCE(inferred_signals, '{}')))::int
         + 32 * ('location_scope' = ANY(COALESCE(inferred_signals, '{}')))::int,
       COALESCE(LOWER(location_scope), '~null~'), LOWER(COALESCE(array_to_string(location_scopes, '|'), '')),
       LOWER(COALESCE(work_arrangement, '')),
       CASE WHEN visa_supported IS TRUE THEN 1 WHEN visa_supported IS FALSE THEN 0 ELSE -1 END,
       COALESCE(visa_likelihood, 'NaN'::real),
       CASE WHEN requires_local_residence IS TRUE THEN 1 WHEN requires_local_residence IS FALSE THEN 0 ELSE -1 END,
       CASE WHEN hires_globally IS TRUE THEN 1 WHEN hires_globally IS FALSE THEN 0 ELSE -1 END,
       COALESCE(category_path, '~null~'), LOWER(COALESCE(org_type, '')), (pay_kind IS NOT NULL)::int,
       LOWER(COALESCE(array_to_string(tech_stack, '|'), '')), LOWER(COALESCE(industry_domain, '')),
       (COALESCE(title, '') ~* '\m(ii|iii|iv)\M')::int
         + 2 * (COALESCE(title, '') ~* '__SENIOR__')::int
         + 4 * (COALESCE(title, '') ~* '__MANAGER__')::int
         + 8 * (COALESCE(clearance_req, 'none') <> 'none')::int
         + CASE citizenship_req WHEN 'resident' THEN 16 WHEN 'citizen' THEN 32 ELSE 0 END,
       (salary_min IS NOT NULL OR salary_max IS NOT NULL)::int,
       (CASE WHEN shifts IS NULL THEN 0 ELSE ('day' = ANY(shifts))::int + 2 * ('evening' = ANY(shifts))::int
         + 4 * ('night' = ANY(shifts))::int + 8 * ('rotating' = ANY(shifts))::int + 16 * ('weekend' = ANY(shifts))::int
         + 32 * ('as_needed' = ANY(shifts))::int END)
FROM jobs_now WHERE is_active
"""
_FAST_COLS = ("id", "company", "title", "loc", "host", "agg", "seen", "scraped", "posted", "rt", "emp",
              "edu", "yoe", "inf", "scope", "scopes", "arr", "visa", "vlik", "rloc", "hglob", "cat",
              "org", "unpaid", "skills", "dom", "grade", "paid", "shift")
_FAST_NUM = {"id": np.int32, "host": np.int8, "agg": np.int8, "seen": np.int32, "scraped": np.int32,
             "yoe": np.int16, "inf": np.int8, "visa": np.int8, "vlik": np.float32, "rloc": np.int8,
             "hglob": np.int8, "unpaid": np.int8, "grade": np.int8, "paid": np.int8, "shift": np.int8}
_FAST_STR = {"company": "v_company", "title": "v_title", "loc": "v_loc", "rt": "v_rt", "emp": "v_emp",
             "edu": "v_edu", "scope": "v_scope", "arr": "v_arr", "cat": "v_cat", "org": "v_org",
             "dom": "v_dom"}
_FAST_DTYPE = {"company": np.int32, "title": np.int32, "loc": np.int32, "rt": np.int16, "emp": np.int16,
               "edu": np.int16, "scope": np.int16, "arr": np.int16, "cat": np.int16, "org": np.int16,
               "dom": np.int16, "posted": np.int32}


# Bits of `grade`: the posting asks for a security clearance, for citizens or permanent residents, for citizens only.
CLEARED, RESIDENT, CITIZEN = 8, 16, 32


def _by_norm(values) -> dict:
    out: dict = {}
    for code, v in enumerate(values):
        out.setdefault(_norm_company(v or ""), []).append(code)
    return out


class FeedIndex:
    """A read-only snapshot. Built by `load()`; replaced, never mutated, by refreshes (except
    `alive`, which the deactivation sync flips in place)."""

    def __init__(self):
        self.n = 0
        self.built_at = 0.0
        self.max_id = 0

    # ---- building ----
    @classmethod
    def load(cls, conn, parse_posted, base: "FeedIndex" = None, chunk: int = 20000,
             yield_s: float = 0.002) -> "FeedIndex":
        """A full snapshot, or `base` plus the rows added since it (id > base.max_id)."""
        self = cls()
        if base is not None:
            # Share the vocabularies: codes already in base columns stay valid.
            for k in ("v_company", "v_title", "v_loc", "v_rt", "v_emp", "v_edu", "v_scope",
                      "v_arr", "v_cat", "v_org", "v_skill", "v_dom"):
                setattr(self, k, getattr(base, k))
        else:
            self.v_company, self.v_title, self.v_loc = _Vocab(), _Vocab(), _Vocab()
            self.v_rt, self.v_emp, self.v_edu = _Vocab([NULL]), _Vocab([NULL]), _Vocab([NULL])
            self.v_scope, self.v_arr, self.v_cat = _Vocab([NULL]), _Vocab(), _Vocab([NULL])
            self.v_org, self.v_skill, self.v_dom = _Vocab(), _Vocab(), _Vocab()
        cols = {k: array.array(t) for k, t in (
            ("id", "i"), ("company", "i"), ("title", "i"), ("loc", "i"), ("host", "b"),
            ("agg", "b"), ("seen", "i"), ("scraped", "i"), ("posted", "i"), ("rt", "h"),
            ("emp", "h"), ("edu", "h"), ("yoe", "h"), ("inf", "b"), ("scope", "h"),
            ("arr", "h"), ("visa", "b"), ("vlik", "f"), ("rloc", "b"), ("hglob", "b"),
            ("cat", "h"), ("org", "h"), ("unpaid", "b"), ("dom", "h"), ("grade", "b"), ("paid", "b"), ("shift", "b"))}
        scopes_ptr, scopes_codes = array.array("i", [0]), array.array("h")
        skills_ptr, skills_codes = array.array("i", [0]), array.array("i")
        tri = {None: -1, False: 0, True: 1}
        since = base.max_id if base is not None else 0
        with conn.cursor(name=f"feed_index_{int(time.time() * 1000)}") as cur:
            cur.itersize = chunk
            cur.execute(LOAD_SQL, (since,))
            n = 0
            for (jid, company, title, loc, url, agg, seen, scraped, posted_at, rt, emp, edu, yoe,
                 inferred, scope, scopes, arr, visa, vlik, rloc, hglob, cat, org, unpaid, skills,
                 dom, paid, asks, shifts) in cur:
                cols["id"].append(jid)
                cols["company"].append(self.v_company.code(company or ""))
                title = title or ""
                cols["title"].append(self.v_title.code(title))
                cols["loc"].append(self.v_loc.code(loc or ""))
                host = 0
                if agg:
                    host = 3
                    u = url or ""
                    for i, (_, dom_pat) in enumerate(SOURCE_PLATFORMS, 1):
                        if dom_pat in u:
                            host = i
                            break
                cols["host"].append(host)
                cols["agg"].append(1 if agg else 0)
                cols["seen"].append(int(seen or 0))
                cols["scraped"].append(int(scraped or 0))
                pdt = parse_posted(posted_at)
                cols["posted"].append(int(pdt.timestamp()) if pdt else -1)
                cols["rt"].append(self.v_rt.code(rt if rt is not None else NULL))
                cols["emp"].append(self.v_emp.code(emp if emp is not None else NULL))
                cols["edu"].append(self.v_edu.code(edu if edu is not None else NULL))
                cols["yoe"].append(-1 if yoe is None else max(-1, min(int(yoe), 32000)))
                bits = 0
                for s in inferred or ():
                    bits |= INF_BITS.get(s, 0)
                cols["inf"].append(bits)
                cols["scope"].append(self.v_scope.code(scope if scope is not None else NULL))
                for s in scopes or ():
                    scopes_codes.append(self.v_scope.code(str(s).lower()))
                scopes_ptr.append(len(scopes_codes))
                cols["arr"].append(self.v_arr.code(arr or ""))
                cols["visa"].append(tri.get(visa, -1))
                cols["vlik"].append(float(vlik) if vlik is not None else float("nan"))
                cols["rloc"].append(tri.get(rloc, -1))
                cols["hglob"].append(tri.get(hglob, -1))
                cols["cat"].append(self.v_cat.code(cat if cat is not None else NULL))
                cols["org"].append(self.v_org.code(org or ""))
                cols["unpaid"].append(1 if unpaid else 0)
                cols["dom"].append(self.v_dom.code(dom or ""))
                cols["paid"].append(1 if paid else 0)
                cols["shift"].append(shift_tags.mask(shifts))
                cols["grade"].append((1 if _GRADE_RE.search(title) else 0)
                                     | (2 if SENIOR_TITLE_RE.search(title) else 0)
                                     | (4 if taxonomy.names_people_management(title) else 0)
                                     | int(asks or 0))
                for s in skills or ():
                    s = str(s).strip().lower()
                    if s:
                        skills_codes.append(self.v_skill.code(s))
                skills_ptr.append(len(skills_codes))
                n += 1
                if yield_s and n % chunk == 0:
                    time.sleep(yield_s)      # let request threads have the GIL
        np_cols = {k: np.frombuffer(v, dtype=v.typecode).copy() if len(v) else
                   np.zeros(0, dtype=v.typecode) for k, v in cols.items()}
        sp = np.frombuffer(scopes_ptr, dtype=np.int32).copy()
        sc = np.frombuffer(scopes_codes, dtype=np.int16).copy() if len(scopes_codes) else np.zeros(0, np.int16)
        kp = np.frombuffer(skills_ptr, dtype=np.int32).copy()
        kc = np.frombuffer(skills_codes, dtype=np.int32).copy() if len(skills_codes) else np.zeros(0, np.int32)
        if base is not None:
            for k, v in np_cols.items():
                np_cols[k] = np.concatenate((getattr(base, k), v))
            sp = np.concatenate((base.scopes_ptr, sp[1:] + base.scopes_ptr[-1]))
            sc = np.concatenate((base.scopes_codes, sc))
            kp = np.concatenate((base.skills_ptr, kp[1:] + base.skills_ptr[-1]))
            kc = np.concatenate((base.skills_codes, kc))
        for k, v in np_cols.items():
            setattr(self, k, v)
        self.scopes_ptr, self.scopes_codes = sp, sc
        self.skills_ptr, self.skills_codes = kp, kc
        self.n = len(self.id)
        self.alive = np.ones(self.n, dtype=bool)
        if base is not None:
            self.alive[:base.n] = base.alive
        self.max_id = int(self.id.max()) if self.n else since
        self.built_at = base.built_at if base is not None else time.time()
        self.loaded_at = time.time()
        self._derive(base)
        return self

    @classmethod
    def load_fast(cls, conn, parse_posted, tmp_dir: str = None, block: int = 8 << 20,
                  yield_s: float = 0.005) -> "FeedIndex":
        """A full snapshot through COPY + pyarrow. Same columns and codes as `load`."""
        import os
        import tempfile
        import pyarrow as pa
        import pyarrow.compute as pc
        import pyarrow.csv as pcsv
        self = cls()
        self.v_company, self.v_title, self.v_loc = _Vocab(), _Vocab(), _Vocab()
        self.v_rt, self.v_emp, self.v_edu = _Vocab([NULL]), _Vocab([NULL]), _Vocab([NULL])
        self.v_scope, self.v_arr, self.v_cat = _Vocab([NULL]), _Vocab(), _Vocab([NULL])
        self.v_org, self.v_skill, self.v_dom = _Vocab(), _Vocab(), _Vocab()
        parts = {k: [] for k in _FAST_COLS if k not in ("scopes", "skills")}
        csr = {"scopes": ([np.zeros(1, np.int64)], [], self.v_scope),
               "skills": ([np.zeros(1, np.int64)], [], self.v_skill)}
        csr_end = {"scopes": 0, "skills": 0}
        posted_cache = {}

        def encode(arr, vocab):
            arr = arr.dictionary_encode()
            mapping = np.fromiter((vocab.code(v) for v in arr.dictionary.to_pylist()),
                                  dtype=np.int64, count=len(arr.dictionary))
            idx = arr.indices.to_numpy(zero_copy_only=False)
            return mapping[idx] if len(mapping) else np.zeros(len(idx), np.int64)

        fd, path = tempfile.mkstemp(prefix="feed_index_", suffix=".csv", dir=tmp_dir)
        os.close(fd)
        try:
            sql = (FAST_SQL.strip().replace("__SENIOR__", SENIOR_TITLE_SQL_FALLBACK)
                   .replace("__MANAGER__", MANAGER_TITLE_SQL))
            with open(path, "wb") as f, conn.cursor() as cur:
                cur.copy_expert("COPY (" + sql + ") TO STDOUT WITH (FORMAT csv)", f)
            types = {k: pa.string() for k in _FAST_COLS}
            for k in _FAST_NUM:
                types[k] = pa.float32() if k == "vlik" else pa.int64()
            reader = pcsv.open_csv(
                path, read_options=pcsv.ReadOptions(column_names=list(_FAST_COLS), block_size=block),
                convert_options=pcsv.ConvertOptions(column_types=types, strings_can_be_null=False,
                                                    quoted_strings_can_be_null=False))
            for batch in reader:
                col = {k: batch.column(i) for i, k in enumerate(_FAST_COLS)}
                for k, dt in _FAST_NUM.items():
                    parts[k].append(col[k].to_numpy(zero_copy_only=False).astype(dt))
                for k, vname in _FAST_STR.items():
                    parts[k].append(encode(col[k], getattr(self, vname)).astype(_FAST_DTYPE[k]))
                # posted_at: parse each distinct string once.
                parr = col["posted"].dictionary_encode()
                ep = []
                for v in parr.dictionary.to_pylist():
                    e = posted_cache.get(v)
                    if e is None:
                        dt_ = parse_posted(v) if v else None
                        e = posted_cache[v] = int(dt_.timestamp()) if dt_ else -1
                    ep.append(e)
                ep = np.array(ep, dtype=np.int64)
                parts["posted"].append(ep[parr.indices.to_numpy(zero_copy_only=False)] if len(ep)
                                       else np.full(len(parr), -1, np.int64))
                # "a|b" arrays -> CSR (ptr, codes).
                for k in ("scopes", "skills"):
                    ptrs, codes, vocab = csr[k]
                    a = col[k]
                    a = pc.if_else(pc.equal(a, ""), pa.scalar(None, pa.string()), a)
                    lst = pc.split_pattern(a, "|")
                    lens = pc.fill_null(pc.list_value_length(lst), 0).to_numpy(zero_copy_only=False)
                    flat = pc.list_flatten(lst)
                    if len(flat):
                        codes.append(encode(pc.utf8_trim_whitespace(flat), vocab))
                    ptrs.append(csr_end[k] + np.cumsum(lens, dtype=np.int64))
                    csr_end[k] += int(lens.sum())
                if yield_s:
                    time.sleep(yield_s)     # let request threads have the GIL
            del reader
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        for k, v in parts.items():
            dt = _FAST_NUM.get(k) or _FAST_DTYPE.get(k) or np.int64
            setattr(self, k, np.concatenate(v).astype(dt) if v else np.zeros(0, dt))
        self.scopes_ptr = np.concatenate(csr["scopes"][0]).astype(np.int32)
        self.scopes_codes = (np.concatenate(csr["scopes"][1]).astype(np.int16) if csr["scopes"][1]
                             else np.zeros(0, np.int16))
        self.skills_ptr = np.concatenate(csr["skills"][0]).astype(np.int32)
        self.skills_codes = (np.concatenate(csr["skills"][1]).astype(np.int32) if csr["skills"][1]
                             else np.zeros(0, np.int32))
        # Rows in id order. COPY returns them in heap order, which differs between builds, and
        # rows that tie on every sort key fall back to row position: in id order they break
        # the same way in every snapshot (a delta appends higher ids), so a rebuild landing
        # between two pages of someone's feed does not reshuffle the ties across pages.
        order = np.argsort(self.id, kind="stable")
        if len(order) and not np.all(order[:-1] < order[1:]):
            for k in parts:
                setattr(self, k, getattr(self, k)[order])
            self.scopes_ptr, self.scopes_codes = _csr_permute(self.scopes_ptr, self.scopes_codes, order)
            self.skills_ptr, self.skills_codes = _csr_permute(self.skills_ptr, self.skills_codes, order)
        self.n = len(self.id)
        self.alive = np.ones(self.n, dtype=bool)
        self.max_id = int(self.id.max()) if self.n else 0
        self.built_at = self.loaded_at = time.time()
        self._derive(None)
        return self

    _VOCABS = ("v_company", "v_title", "v_loc", "v_rt", "v_emp", "v_edu", "v_scope", "v_arr",
               "v_cat", "v_org", "v_skill", "v_dom")
    # Which vocabulary each kind of cached table is sized to. A delta carries a table over when
    # that vocabulary did not grow (almost always: new categories or countries are rare).
    _TABLE_VOCAB = {"cat": "v_cat", "catdepth": "v_cat", "scope": "v_scope", "titletok": "v_title"}

    def _derive(self, base):
        """Lookup tables that depend only on the vocabularies."""
        self._cache = OrderedDict()
        self._cache_bytes = 0
        self._lock = threading.Lock()
        # The vocabularies are shared with the snapshot a delta grew from and keep growing, so
        # their sizes at build time are recorded here.
        self._vlens = {v: len(getattr(self, v).values) for v in self._VOCABS}
        # Top-level field per category code, as small ints (root names in self.roots).
        cats = self.v_cat.values[:]
        self.roots = sorted({c.split("/", 1)[0] for c in cats if c not in (NULL, "")})
        rcode = {r: i for i, r in enumerate(self.roots)}
        self.cat_root = np.array([rcode.get(c.split("/", 1)[0], -1) if c not in (NULL, "") else -1
                                  for c in cats] + [-1], dtype=np.int16)
        # Title tokens -> title codes, for skill matches in the title ("Patent Engineer"). A full
        # build packs them into numpy arrays (~1.6M postings: Python int lists cost ~60 MB, these
        # ~7 MB); a delta keeps the base's arrays and puts its own titles in a small dict.
        titles = self.v_title.values[:]
        if base is not None and hasattr(base, "title_tokens"):
            self.title_tokens = base.title_tokens
            pend = {k: list(v) for k, v in base.title_pending.items()}
            for code in range(base._tok_titles, len(titles)):
                for w in set(_TOKEN_RE.findall(titles[code])):
                    pend.setdefault(w, []).append(code)
            self.title_pending = pend
        else:
            tok = {}
            for code, t in enumerate(titles):
                for w in set(_TOKEN_RE.findall(t)):
                    tok.setdefault(w, []).append(code)
            self.title_tokens = {w: np.array(v, dtype=np.int32) for w, v in tok.items()}
            del tok
            self.title_pending = {}
            self.v_title.append_only()
            self.v_loc.append_only()
        self._tok_titles = len(titles)

    def agg_twin_mask(self) -> np.ndarray:
        """Job-board (aggregator) rows we also hold from the employer's own board (D1, #443): the
        same employer and title after normalising, in the same location scope (or any scope when
        the re-post states none). The feed shows the employer's own posting and drops the
        re-post; a re-post with no direct twin stays, labelled "via a job board".

        Only employers that have aggregator rows are examined, so this costs a few ms even on
        the full index. Cached per snapshot; sync_alive clears it, so a twin that closes lets
        its re-post back in."""
        def build():
            out = np.zeros(self.n, dtype=bool)
            agg = self.agg == 1
            if not agg.any():
                return out
            # Normalise each distinct company and title once, then work on dense integer keys.
            # The vocabularies are append-only and shared by every delta built on them, so the
            # normalised text is memoised on the vocabulary: a refresh normalises only new values.
            def dense(codes, vocab, fn):
                memo = vocab.memo(fn.__name__)
                vals = vocab.values
                uniq, inv = np.unique(codes, return_inverse=True)
                ids, norm = {}, np.empty(len(uniq), dtype=np.int64)
                for j, code in enumerate(uniq):
                    code = int(code)
                    k = memo.get(code)
                    if k is None:
                        k = memo[code] = fn(vals[code])
                    norm[j] = ids.setdefault(k, len(ids)) if k else -1
                return norm[inv]
            live = np.flatnonzero(self.alive)
            cn_live = dense(self.company[live], self.v_company, _norm_company)
            agg_cn = cn_live[(self.agg[live] == 1) & (cn_live >= 0)]
            keep = np.isin(cn_live, agg_cn)             # employers (by normalised name) with a re-post
            idx, cn = live[keep], cn_live[keep]
            if not len(idx):
                return out
            tn = dense(self.title[idx], self.v_title, _norm_title)
            sc = self.scope[idx].astype(np.int64)
            ok = (cn >= 0) & (tn >= 0)
            # Multipliers sized from the data: distinct companies x titles x scopes stays far
            # below 2^63 (10^6 x 10^6 x 10^3 = 10^15).
            pair = cn * (int(tn.max()) + 1) + tn
            scoped = pair * (int(sc.max()) + 1) + sc
            is_agg = self.agg[idx] == 1
            direct = ok & ~is_agg
            hit = np.isin(scoped, scoped[direct])
            null_scope = self.v_scope.code(NULL)
            hit |= (sc == null_scope) & np.isin(pair, pair[direct])
            out[idx[ok & is_agg & hit]] = True
            return out
        return self._cached(("aggtwin",), build)

    def skill_counts(self, skills: tuple) -> np.ndarray:
        """Per row, how many of `skills` it names. Kept per snapshot: every filter click by the
        same person asks for the same count, and it took a third of a narrow feed's time."""
        def build():
            # A running total read at each row's two ends: 34 ms whatever the skills are. Looking up the row of every
            # hit took 134 ms for twelve common skills (810,000 rows).
            wanted = self.v_skill.mask(skills)
            if not wanted.any():
                return np.zeros(self.n, dtype=np.int16)
            upto = np.zeros(len(self.skills_codes) + 1, dtype=np.int32)
            np.cumsum(wanted[self.skills_codes], out=upto[1:], dtype=np.int32)
            return (upto[self.skills_ptr[1:]] - upto[self.skills_ptr[:-1]]).astype(np.int16)
        return self._cached(("skillcount", skills), build)

    def copy_groups(self) -> np.ndarray:
        """Per row, a number shared by the live rows with the same employer, title and place, or
        -1 where there is no other. Worked out once per snapshot, so a request only looks at the
        copies: finding them among 650,000 sorted rows was a quarter of its time."""
        def build():
            out = np.full(self.n, -1, dtype=np.int32)
            live = np.flatnonzero(self.alive)
            key = np.zeros(len(live), dtype=np.int64)
            for c in (self.company, self.title, self.loc):
                key = key * np.int64(1000003) + c[live].astype(np.int64)    # wraps; collisions negligible
            _, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
            more = cnt[inv] > 1
            out[live[more]] = inv[more]
            return out
        return self._cached(("copies",), build)

    def sync_alive(self, active_ids: np.ndarray):
        """Flip rows that are no longer active (the stale sweep, a deactivation)."""
        if not self.n:
            return 0
        active_ids = np.sort(active_ids)
        pos = np.searchsorted(active_ids, self.id)
        pos[pos >= len(active_ids)] = 0
        alive = active_ids[pos] == self.id if len(active_ids) else np.zeros(self.n, dtype=bool)
        dropped = int(np.count_nonzero(self.alive & ~alive))
        self.alive = alive
        with self._lock:
            self._cache.clear()
        return dropped

    # ---- vocabulary-level masks, cached ----
    def _cached(self, key, fn):
        """Memoised per snapshot, within a byte budget (FEED_INDEX_TABLE_MB, oldest out first):
        a search mask or a per-scope overlap is a bool per row, 0.5 MB each."""
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None:
                self._cache.move_to_end(key)
        if hit is None:
            hit = fn()
            size = _nbytes(hit)
            with self._lock:
                if key not in self._cache:
                    self._cache[key] = hit
                    self._cache_bytes += size
                    while self._cache_bytes > _TABLE_BUDGET and len(self._cache) > 1:
                        _, old = self._cache.popitem(last=False)
                        self._cache_bytes -= _nbytes(old)
        return hit

    def agency_table(self) -> np.ndarray:
        values = self.v_company.values
        return self._cached(("agency", len(values)), lambda: np.array(
            [bool(_COMMISSION_AGENCY_RE.search(v or "")) for v in values] + [False], dtype=bool))

    def cat_table(self, paths, prefix=True) -> np.ndarray:
        """Over category codes: path in `paths` or (prefix) under one of them."""
        paths = tuple(sorted(set(paths)))

        def build():
            vals = self.v_cat.values[:]
            t = np.zeros(len(vals) + 1, dtype=bool)
            for code, c in enumerate(vals):
                if c == NULL:
                    continue
                for p in paths:
                    if c == p or (prefix and c.startswith(p + "/")):
                        t[code] = True
                        break
            return t
        return self._cached(("cat", paths, prefix), build)

    def company_named(self, names) -> np.ndarray:
        """Over company codes: the employers whose normalised name is in `names`."""
        values = self.v_company.values
        codes = self._cached(("company_norm", len(values)), lambda: _by_norm(values))
        t = np.zeros(len(values) + 1, dtype=bool)
        for n in names:
            t[codes.get(n, [])] = True
        return t

    def cat_depth_table(self, paths) -> np.ndarray:
        """Over category codes: depth (1..3) of the deepest of `paths` the category falls under."""
        paths = tuple(sorted(set(paths)))

        def build():
            vals = self.v_cat.values[:]
            t = np.zeros(len(vals) + 1, dtype=np.int8)
            for code, c in enumerate(vals):
                if c == NULL:
                    continue
                best = 0
                for p in paths:
                    if c == p or c.startswith(p + "/"):
                        best = max(best, p.count("/") + 1)
                t[code] = best
            return t
        return self._cached(("catdepth", paths), build)

    def root_table(self, roots) -> np.ndarray:
        """Over root codes (+1 slot for -1 = none): the root is one of `roots`."""
        t = np.zeros(len(self.roots) + 1, dtype=bool)
        for i, r in enumerate(self.roots):
            if r in roots:
                t[i] = True
        return t

    def _pa_values(self, vocab_name: str):
        """The vocabulary as a pyarrow string array (C++ substring/regex matching), cached per
        vocabulary size. Company names are matched lowercased, as the search SQL does."""
        import pyarrow as pa
        vocab = getattr(self, vocab_name)
        n = len(vocab.values)
        # Held on the snapshot, not in the budgeted table cache: three arrays (~35 MB together)
        # that every search needs; evicting them made the next search rebuild them.
        store = self.__dict__.setdefault("_pa", {})
        hit = store.get(vocab_name)
        if hit is not None and hit[0] == n:
            return hit[1]
        vals = vocab.values[:n]
        if vocab_name == "v_company":
            vals = [v.lower() for v in vals]
        arr = pa.array(vals, type=pa.string())
        store[vocab_name] = (n, arr)
        return arr

    def _pa_match(self, vocab_name: str, substrings=(), regex: str = None) -> np.ndarray:
        """Boolean table over a vocabulary: contains any of `substrings`, or matches `regex`."""
        import pyarrow.compute as pc
        arr = self._pa_values(vocab_name)
        t = np.zeros(len(arr) + 1, dtype=bool)
        for sub in substrings:
            t[:len(arr)] |= pc.match_substring(arr, sub).to_numpy(zero_copy_only=False)
        if regex:
            t[:len(arr)] |= pc.match_substring_regex(arr, regex).to_numpy(zero_copy_only=False)
        return t

    def loc_city_table(self, cities, variants: dict) -> np.ndarray:
        """Over location codes: names one of these cities (dashboard._city_text_sql rules)."""
        pats = set()
        for c in cities:
            key = str(c).replace("\x00", "").strip().lower()
            if not key:
                continue
            for v in variants.get(key, [key]):
                pats.add(v.lower())
                pats.add(feed_search.fold(v))
        pats = tuple(sorted(pats))

        def build():
            long = [p for p in pats if len(p) > 4]
            short = [p for p in pats if len(p) <= 4]
            rx = ("(^|[^a-z])(" + "|".join(re.escape(x) for x in short) + ")($|[^a-z])") if short else None
            # The codes, not a bool per location: a city matches a few hundred of ~90k location
            # strings, and the warm-up caches over a thousand cities.
            return np.flatnonzero(self._pa_match("v_loc", long, rx)).astype(np.int32)
        # Kept in their own store, outside the byte-budgeted table cache: a city is a few hundred
        # location codes, the warm-up builds ~1,100 of them, and in the shared cache the bigger
        # search tables evicted them (prod: 2.2 s rebuilding 111 city tables on a first feed).
        store = self.__dict__.setdefault("_cities", {})
        codes = store.get(pats)
        if codes is None:
            codes = store[pats] = build()
        t = np.zeros(len(self.v_loc.values) + 1, dtype=bool)
        t[codes[codes < len(t)]] = True
        return t

    def scope_table(self, scopes, null_as=None) -> np.ndarray:
        """Over scope codes: value in `scopes`; a NULL scope counts as `null_as` if given."""
        scopes = tuple(sorted({str(s).lower() for s in scopes}))

        def build():
            t = self.v_scope.mask(scopes)
            if null_as is not None and null_as in scopes:
                t[self.v_scope.codes[NULL]] = True
            return t
        return self._cached(("scope", scopes, null_as), build)

    def title_table_for(self, terms_) -> np.ndarray:
        """Over title codes: how many of `terms_` the title contains as whole words/phrases."""
        terms_ = tuple(sorted({t for t in terms_ if t}))

        def build():
            titles = self.v_title.values[:]
            counts = np.zeros(len(titles) + 1, dtype=np.int8)
            for term in terms_:
                words = _TOKEN_RE.findall(term)
                if not words:
                    continue
                # Sorted numpy postings intersected in C: a common word ("engineer") has tens
                # of thousands of titles, and Python sets of them made a new profile's first
                # feed take seconds on the edge.
                cand = None
                for w in words:
                    post = self.title_tokens.get(w)
                    extra = self.title_pending.get(w)
                    if post is None and not extra:
                        cand = None
                        break
                    here = post if post is not None else np.zeros(0, np.int32)
                    if extra:
                        here = np.union1d(here, np.asarray(extra, dtype=np.int32))
                    cand = here if cand is None else np.intersect1d(cand, here, assume_unique=True)
                    if not len(cand):
                        break
                if cand is None or not len(cand):
                    continue
                cand = cand[cand < len(titles)]
                if len(words) > 1:
                    rx = re.compile(r"(^|[^a-z0-9])" + re.escape(" ".join(words)) + r"($|[^a-z0-9])")
                    cand = np.array([c for c in cand.tolist() if rx.search(titles[c])], dtype=np.int64)
                idx = cand.astype(np.int64)
                counts[idx] = np.minimum(counts[idx] + 1, 100)
            return counts
        return self._cached(("titletok", terms_), build)

    def text_table(self, vocab_name: str, variant: str) -> np.ndarray:
        """feed_search._text_match over one column's vocabulary. Cached as the matching codes
        (a bool per title is ~330 KB; most words match a few hundred titles)."""
        def build():
            arr = self._pa_values(vocab_name)
            return (len(arr), np.flatnonzero(_text_match_arr(arr, variant)[:len(arr)]).astype(np.int32))
        n, codes = self._cached(("text", vocab_name, variant), build)
        t = np.zeros(len(getattr(self, vocab_name).values) + 1, dtype=bool)
        t[codes[codes < len(t)]] = True
        return t

    def company_scope_table(self, scopes) -> np.ndarray:
        """Over company codes: has any live row whose location_scope is one of `scopes`."""
        scopes = tuple(sorted(scopes))

        def build():
            st = self.scope_table(scopes)
            rows = self.alive & st[self.scope]
            t = np.zeros(len(self.v_company.values) + 1, dtype=bool)
            t[np.unique(self.company[rows])] = True
            return t
        return self._cached(("coscope", scopes), build)


# --- the request ---------------------------------------------------------------------------

def _months_until(grad_year, grad_month):
    try:
        y = int(grad_year)
    except (TypeError, ValueError):
        return None
    try:
        m = int(grad_month)
    except (TypeError, ValueError):
        m = 6
    if not (1 <= m <= 12) or not (2000 <= y <= 2100):
        return None
    today = datetime.date.today()
    return (y - today.year) * 12 + (m - today.month)


def still_studying(p: dict) -> bool:
    """Mirror of dashboard.still_studying."""
    p = p or {}
    studying = (str(p.get("stage") or "") == "in_college"
                or str(p.get("status") or "").strip().lower() == "student"
                or str(p.get("education_status") or "") == "pursuing")
    if not studying:
        m = _months_until(p.get("grad_year"), p.get("grad_month"))
        studying = m is not None and m > 0
    exp = p.get("exp") or []
    try:
        lo = float(exp[0]) if exp else 0.0
    except (TypeError, ValueError):
        lo = 0.0
    return studying and lo < 2


def authorised_countries(p: dict) -> list:
    auth = p.get("work_auth") or {}
    if not isinstance(auth, dict):
        return []
    return sorted({str(c).strip().lower() for c, st in auth.items()
                   if st and any(s != "need_sponsorship" for s in st)})


def authorised_scopes(p: dict) -> list:
    return sorted({taxonomy.COUNTRY_TO_SCOPE[c] for c in authorised_countries(p)
                   if c in taxonomy.COUNTRY_TO_SCOPE})


def _scopes_where(p: dict, holds) -> list:
    auth = p.get("work_auth") or {}
    if not isinstance(auth, dict):
        return []
    return sorted({taxonomy.COUNTRY_TO_SCOPE[c] for c, st in ((str(k).strip().lower(), v) for k, v in auth.items())
                   if c in taxonomy.COUNTRY_TO_SCOPE and any(holds(s) for s in st or ())})


def clearable_scopes(p: dict) -> list:
    """Countries where this person could hold a security clearance, or a role open to citizens and permanent
    residents: a status there that does not run out."""
    return _scopes_where(p, lambda s: s not in taxonomy.TEMPORARY_STATUSES)


def citizen_scopes(p: dict) -> list:
    """Countries whose citizens-only roles this person could hold. "I can work here" says nothing either way, so it
    keeps them."""
    return _scopes_where(p, lambda s: s in taxonomy.CITIZEN_STATUSES)


def needs_sponsorship_everywhere(p: dict) -> bool:
    auth = p.get("work_auth") or {}
    if not isinstance(auth, dict) or authorised_scopes(p):
        return False
    return any("need_sponsorship" in (st or []) for st in auth.values())


# Level rungs for ranking distance: new-grad and junior are one rung (the first full-time job).
_RUNGS = {"internship": 0, "new_grad": 1, "junior": 1, "mid": 2, "senior": 3, "lead_exec": 4,
          "founding_engineer": 3}


def _rung_gap(ix, sub, levels) -> np.ndarray:
    """Over `sub`: rungs from the row's level to the nearest of `levels` (0 for a level off the
    ladder or unset: nothing to measure)."""
    want = [_RUNGS[str(w).strip().lower()] for w in levels if str(w).strip().lower() in _RUNGS]
    vals = ix.v_rt.values
    t = np.zeros(len(vals) + 1, dtype=np.int8)
    if want:
        for code, v in enumerate(vals):
            r = _RUNGS.get(str(v).lower())
            if r is not None:
                t[code] = min(abs(r - w) for w in want)
    return t[ix.rt[sub]]


def _stated_years(p: dict) -> bool:
    exp = p.get("exp") or []
    return isinstance(exp, list) and len(exp) > 1 and all(isinstance(x, (int, float)) for x in exp[:2])


def profile_level_window(p: dict, levels) -> set:
    """The profile's levels narrowed to the rungs around the years they stated, for ranking only.

    "Full time" expands to the whole ladder above a few years (suitability_scorer._full_time_for),
    so a five-year engineer's exact set held junior and new-grad roles level with mid and senior
    ones, with the same level points. Eligibility is untouched: those roles stay in the feed and
    only leave the exact set. A level chip (the person picking levels by hand) is never narrowed,
    and neither is a leadership track above the floor. The window (PersonaBench g2 / RUBRIC.md r1):
    two or more years takes new-grad programmes out, four or more junior roles too, nine or more mid
    roles too, and at most eight years without a leadership track takes lead and executive roles out.
    """
    levels = set(levels or ())
    if still_studying(p):
        return levels
    exp = p.get("exp") or []
    try:
        lo, hi = float(exp[0]), float(exp[1])
    except (IndexError, TypeError, ValueError):
        return levels
    out = set(levels)
    if lo >= 2:
        out.discard("new_grad")
    if lo >= 4:
        out.discard("junior")
    if lo >= 9:
        out.discard("mid")
    if hi <= 8 and not p.get("leadership_track"):
        out.discard("lead_exec")
    return out or levels


def profile_routes(p: dict) -> list:
    """The routes the profile asked for (the browser's defaultRoutes, server-side): always
    "where I can already work" once a country is named, plus what they chose for abroad."""
    authed = authorised_countries(p)
    if not authed:
        return list(ROUTES)
    stated = [r for r in (p.get("routes") or p.get("eligibility_routes") or []) if r in ROUTES]
    if stated:
        return stated if "authorized" in stated else ["authorized"] + stated
    out = ["authorized"]
    if any(str(c).lower() not in authed for c in (p.get("location_countries") or [])):
        out.append("sponsored")
    wants_remote = ("remote" in feed_relax.normalize_work_modes(p.get("modes") or [])
                    or any(str(c).lower() == "remote" for c in (p.get("cities") or [])))
    if wants_remote:
        out.append("borderless")
    return out


def education_allowed(level: str) -> list:
    level = EDUCATION_ALIASES.get((level or "").strip().lower(), (level or "").strip().lower())
    if level not in EDUCATION_LADDER:
        return []
    allowed = ["unspecified"] + list(EDUCATION_LADDER[:EDUCATION_LADDER.index(level) + 1])
    allowed += [a for a, canon in EDUCATION_ALIASES.items() if canon in allowed]
    return allowed


def field_picks(p: dict) -> list:
    picks = [c for c in (p.get("categories") or []) if c in taxonomy.CATEGORY_INDEX]
    return picks or taxonomy.categories_for_fields(p.get("fields"))


def profile_hours(p: dict) -> list:
    return [k for k in (str(x) for x in (p.get("employment_types") or [])) if k in HOURS_KINDS]


# The default for anyone past study who never answered hours: full time AND permanent (not
# stated as part time or as a contract). Chips the person picks are OR-ed within the group;
# this default is both at once, because "full time, permanent" is one answer.
FT_AND_PERMANENT = "_full_time_and_permanent"


def default_hours(p: dict) -> list:
    """No hours answer: full time and permanent for anyone past study; a student takes any
    engagement that fits around a degree, so nothing is assumed for them."""
    return [] if still_studying(p) else ["full_time", "permanent"]


def section_values(p: dict, chips: dict, field_domains=None) -> dict:
    """The effective answer per section: the chip if the pane set one, else the profile's,
    else the default. {"source": "chip"|"profile"|"default"|None} per section too."""
    out, src = {}, {}
    picks = field_picks(p)
    if chips.get("categories"):
        out["field"], src["field"] = ("paths", sorted(set(chips["categories"]))), "chip"
    elif picks:
        leaves = [c for c in picks if not any(o.startswith(c + "/") for o in picks)]
        implied = sorted(set(taxonomy.widen_leaves(leaves)) - set(picks))
        out["field"], src["field"] = ("profile", sorted(set(picks)), implied), "profile"
    else:
        doms = sorted(field_domains(p)) if field_domains else []
        out["field"], src["field"] = (("domains", doms), "profile") if doms else (None, None)
    cities = [c for c in chips.get("cities") or [] if str(c).strip()]
    places = [c for c in chips.get("location_scopes") or [] if str(c).strip()]
    if cities or places:
        out["place"], src["place"] = (cities, places), "chip"
    else:
        pc = [c for c in p.get("cities") or [] if str(c).strip() and str(c).lower() != "remote"]
        pl = [taxonomy.COUNTRY_TO_SCOPE.get(str(c).lower(), str(c).lower())
              for c in p.get("location_countries") or [] if str(c).strip()]
        if pc or pl:
            out["place"], src["place"] = (pc, pl), "profile"
        elif authorised_scopes(p):
            out["place"], src["place"] = ([], authorised_scopes(p)), "default"
        else:
            out["place"], src["place"] = None, None
    levels = sorted(set(chips.get("role_types") or []))
    if levels:
        src["level"] = "chip"
    else:
        levels = sorted(profile_level_window(p, wanted_role_types(p.get("kinds"), p.get("employment_types"), p)))
        if levels:
            src["level"] = "profile"
        elif still_studying(p):
            levels, src["level"] = ["internship", "junior", "new_grad"], "default"
        else:
            # A profile that saved only hours ("Part time") asks for no level, so an experienced
            # returner's feed ranked a junior technician level with a mid nursing role. Their
            # stated years give the level, as full-time would have (PersonaBench edge persona).
            levels = sorted(profile_level_window(p, _full_time_for(p))) if _stated_years(p) else []
            src["level"] = "default" if levels else None
    hours = sorted(set(chips.get("employment_kinds") or []))
    if hours:
        src["hours"] = "chip"
    else:
        hours = profile_hours(p)
        src["hours"] = "profile" if hours else None
        if not hours:
            hours = [FT_AND_PERMANENT] if default_hours(p) else []
            src["hours"] = "default" if hours else None
    out["kind"] = (levels, hours)
    modes = feed_relax.normalize_work_modes(chips.get("work_modes") or [])
    src["mode"] = "chip" if modes else None
    if not modes:
        modes = feed_relax.normalize_work_modes(p.get("modes") or [])
        src["mode"] = "profile" if modes else None
    out["mode"] = modes if len(set(modes)) == 1 else []
    org = {str(o).strip().lower() for o in (chips.get("org_types") or [])} & {"startup", "mnc"}
    src["org"] = "chip" if org else None
    if not org:
        org = {str(o).strip().lower() for o in (p.get("org_types") or [])} & {"startup", "mnc"}
        src["org"] = "profile" if org else None
    out["org"] = sorted(org) if len(org) == 1 else []
    out["shift"] = [s for s in shift_tags.SHIFTS if s in set(chips.get("shifts") or [])]
    src["shift"] = "chip" if out["shift"] else None
    if not out["shift"]:
        out["shift"] = shift_tags.wanted(p.get("shifts"))
        src["shift"] = "profile" if out["shift"] else None
    wants_unpaid = bool({"volunteer"} & set(p.get("employment_types") or []) |
                        {"volunteer"} & set(chips.get("employment_kinds") or []))
    out["pay"] = not wants_unpaid
    src["pay"] = "default"
    out["fresh"] = chips.get("posted_within_hours")
    src["fresh"] = "chip" if out["fresh"] else None
    out["_src"] = src
    return out


# Sort-key packing (Engine.run): rank is offset into 18 bits, age is seconds before a fixed
# far-future epoch so newer rows sort first.
_RANK_OFFSET = 1000
_RANK_SPAN = 1 << 18
_EPOCH_HI = 4102444800          # 2100-01-01
# Best match: points a posting loses as it ages, listed on the employer's site or not, so a
# role being hired for now outranks a slightly better-matched one that has sat for months.
# Days upper bounds, then the points. The percentage on the card has its own, smaller
# penalty (suitability_scorer.age_penalty).
_RECENCY_DAYS = np.array([3, 7, 14, 30, 60, 120])
_RECENCY_PTS = np.array([0, -6, -12, -18, -24, -36, -48], dtype=np.int32)
_RECENCY_BY_DAY = _RECENCY_PTS[np.searchsorted(_RECENCY_DAYS, np.arange(_RECENCY_DAYS[-1] + 2))]
# Points alone did not stop a 140-day-old posting leading Best match, so within each match group
# anything listed in the last STALE_LISTING_DAYS goes ahead of anything older.
STALE_LISTING_DAYS = 60


# --- who can realistically be considered: field-of-study gates ------------------------------
# A degree level is not the whole story. An engineer is considered for design, sales, media or
# operations roles all the time (open fields), and for software at a startup with no CS degree
# if their skills show it, but never for a physician, pharmacist or advocate role: those need
# the qualification itself. One direction, too: a literature graduate is not considered for a
# backend role on the degree alone, though their skills can get them there.
#
#   strict  the study field is required; nothing substitutes for it.
#   soft    the study field, OR proof of work (two or more of their skills in the posting or
#           its title), OR a startup that lists one of their skills.
#   open    everything else: no field gate at all.
#
# A gate applies only to rows whose requirement is real: the classifier filed the row's
# education as field-gated (inferred_signals 'education_field', see inference._FIELD_REQUIRES)
# or the posting states an education level. A receptionist filed under healthcare/physician
# carries neither. Never applied to a category the person picked themselves (their call), nor
# when the profile has no field of study (an unknown must widen, never narrow).
STUDY_TOPS = {top for top, _name, _kids in taxonomy.FIELDS_OF_STUDY}
STUDY_SUBS = {sub: top for top, _name, kids in taxonomy.FIELDS_OF_STUDY for sub, _n in kids}
STUDY_NAMES = {name.lower(): top for top, name, _kids in taxonomy.FIELDS_OF_STUDY}
STUDY_NAMES.update({n.lower(): sub for top, _name, kids in taxonomy.FIELDS_OF_STUDY for sub, n in kids})
_LAW = {"law"}
STRICT_GATES = {
    "healthcare/physician": {"mbbs"},
    "healthcare/nursing": {"nursing", "mbbs"},
    "healthcare/pharma": {"pharmacy", "chemistry", "biology", "biotech_eng", "chem_eng", "mbbs"},
    "healthcare/biotech": {"biology", "biotech_eng", "chemistry", "chem_eng", "pharmacy", "mbbs",
                           "food_sci", "animal_sci", "agronomy"},
    "healthcare/veterinary": {"veterinary"},
    "legal/counsel": _LAW, "legal/litigation": _LAW,
}
_QUANT = {"engineering", "maths", "statistics", "physics", "economics", "business", "finance", "commerce"}
SOFT_GATES = {
    "engineering": {"engineering", "sciences"},
    "data_ai": {"engineering", "sciences", "economics", "finance", "commerce", "management"},
    "finance/ib": _QUANT, "finance/markets": _QUANT, "finance/research_fin": _QUANT,
    "finance/am": _QUANT, "finance/pe_vc": _QUANT, "finance/corpfin": _QUANT,
    "finance/credit_risk": _QUANT,
    "finance/accounting": {"finance", "commerce", "economics", "management", "business"},
    "finance/tax": {"finance", "commerce", "economics", "management", "business", "law"},
}
OPEN_INSIDE = (                             # certifications and experience, not a degree
    "engineering/it_support", "healthcare/nursing/care_assistant", "healthcare/veterinary/pet_care",
    "legal/litigation/courts", "finance/accounting/bookkeeping", "finance/accounting/ap_ar")


def study_field(p: dict):
    """(family, sub) for the profile's field of study, or (None, None) when unknown."""
    raw = str((p or {}).get("field_of_study") or "").strip().lower()
    if not raw:
        return None, None
    if raw in STUDY_SUBS:
        return STUDY_SUBS[raw], raw
    if raw in STUDY_TOPS:
        return raw, None
    hit = STUDY_NAMES.get(raw)
    if hit:
        return (STUDY_SUBS[hit], hit) if hit in STUDY_SUBS else (hit, None)
    for name, code in STUDY_NAMES.items():
        if raw in name or name in raw:
            return (STUDY_SUBS[code], code) if code in STUDY_SUBS else (code, None)
    return None, None


def _allowed(study, allowed) -> bool:
    family, sub = study
    return bool(allowed & {family, sub})


# --- search helpers: vocabulary, typo correction, suggestions ------------------------------
def search_vocab(ix: "FeedIndex") -> dict:
    """Per snapshot: title-word frequencies (by live rows), the most common titles and
    companies, for typo correction and suggestions. Built once, on first use."""
    sv = ix.__dict__.get("_sv")
    if sv is not None:
        return sv
    import pyarrow as pa
    alive = ix.alive
    n_t = len(ix.v_title.values)
    per_title = np.bincount(ix.title[alive], minlength=n_t).astype(np.int64)
    freq = {}
    for w, post in ix.title_tokens.items():
        post = post[post < n_t]
        c = int(per_title[post].sum())
        if c:
            freq[w] = c
    for w, extra in ix.title_pending.items():
        freq[w] = freq.get(w, 0) + len(extra)
    common = sorted(freq, key=freq.get, reverse=True)[:60000]
    top = np.argsort(-per_title)[:60000]
    top = top[per_title[top] > 0]
    titles = [ix.v_title.values[i] for i in top]
    per_co = np.bincount(ix.company[alive], minlength=len(ix.v_company.values))
    top_co = np.argsort(-per_co)[:20000]
    top_co = top_co[per_co[top_co] > 0]
    sv = {
        "freq": freq, "common": common,
        "titles": pa.array(titles, type=pa.string()), "title_rows": per_title[top],
        "companies": [ix.v_company.values[i] for i in top_co], "company_rows": per_co[top_co],
    }
    sv["companies_lower"] = pa.array([c.lower() for c in sv["companies"]], type=pa.string())
    ix.__dict__["_sv"] = sv
    return sv


_WORD_RE = re.compile(r"[a-z0-9][a-z0-9+#&.\-]*")
_COMMON_MIN = 20          # a word seen in fewer live roles than this may be a typo itself


def _common_sorted(sv):
    cs = sv.get("common_sorted")
    if cs is None:
        cs = sv["common_sorted"] = sorted(w for w in sv["common"] if sv["freq"][w] >= _COMMON_MIN)
    return cs


def _is_prefix_of_common(sv, w) -> bool:
    import bisect
    cs = _common_sorted(sv)
    i = bisect.bisect_left(cs, w)
    return i < len(cs) and cs[i].startswith(w)


def correct_query(ix: "FeedIndex", query: str, known=()) -> tuple:
    """(query, corrected?) with misspelt words replaced by the closest common title word
    ("enginer" -> "engineer", "marketng" -> "marketing"). A word is left alone when it is common
    (in at least _COMMON_MIN live roles), the start of a common word ("nurs" finds nurse and
    nursing as it is), a synonym, stop word, company or city (`known`), or under four letters."""
    try:
        from rapidfuzz import fuzz, process
    except Exception:
        return query, False
    sv = search_vocab(ix)
    words = _WORD_RE.findall(feed_search.fold(query))
    if not words:
        return query, False
    known = set(known) | feed_search.STOP | set(feed_search._PHRASES) | feed_search.REMOTE \
        | set(feed_search.LEVEL) | set(feed_search.EMPLOYMENT)
    skills = ix.v_skill.codes or {}
    out, changed = [], False
    for w in words:
        f = sv["freq"].get(w, 0)
        if len(w) < 4 or w.isdigit() or w in known or w in skills:
            out.append(w)
            continue
        if f < _COMMON_MIN:
            if _is_prefix_of_common(sv, w):          # still typing: "nurs" finds nurse/nursing
                out.append(w)
                continue
            hit = process.extractOne(w, _common_sorted(sv), scorer=fuzz.ratio, score_cutoff=80)
        elif len(w) >= 6:
            # A real but rare word next to a far more common one ("analist" in 42 Spanish and
            # Dutch roles, "analyst" in thousands): the common one, as search engines do.
            hit = process.extractOne(w, [c for c in _common_sorted(sv) if not c.startswith(w)],
                                     scorer=fuzz.ratio, score_cutoff=85)
            if hit and sv["freq"].get(hit[0], 0) < 100 * f:
                hit = None
        else:
            hit = None
        if hit and hit[0] != w:
            out.append(hit[0])
            changed = True
        else:
            out.append(w)
    return (" ".join(out), True) if changed else (query, False)


def _field_rows(ix: "FeedIndex") -> dict:
    fr = ix.__dict__.get("_field_rows")
    if fr is None:
        b = np.bincount(ix.cat[ix.alive], minlength=len(ix.v_cat.values) + 1)
        fr = {path: int(b[ix.cat_table([path])[:len(b)]].sum()) for path in taxonomy.CATEGORY_INDEX}
        ix.__dict__["_field_rows"] = fr
    return fr


def suggest(ix: "FeedIndex", query: str, cities=(), limit: int = 8) -> list:
    """Completions for the search box, the way a search engine ranks them: every candidate
    (live titles, employers, fields, cities, and the spellings a synonym stands for) scored by
    how many live roles carry it, doubled when it starts with what was typed; at most five
    titles, three employers, two fields and two cities. Nothing matches: a corrected spelling."""
    import pyarrow.compute as pc
    q = " ".join(feed_search.fold(query).split())
    if len(q) < 2:
        return []
    sv = search_vocab(ix)
    rx = "(^|[^a-z0-9])" + re.escape(q)
    cand = []                       # (score, text, kind, count)
    m = pc.match_substring_regex(sv["titles"], rx).to_numpy(zero_copy_only=False)
    idx = np.flatnonzero(m)
    if len(idx):
        st = pc.starts_with(sv["titles"], q).to_numpy(zero_copy_only=False)
        rows = sv["title_rows"][idx]
        top = idx[np.argsort(-(rows * (1 + st[idx])), kind="stable")[:15]]
        for i in top:
            n = int(sv["title_rows"][int(i)])
            cand.append((n * (2 if st[int(i)] else 1), sv["titles"][int(i)].as_py().title(), "title", n))
    cm = pc.match_substring_regex(sv["companies_lower"], rx).to_numpy(zero_copy_only=False)
    cst = pc.starts_with(sv["companies_lower"], q).to_numpy(zero_copy_only=False)
    for i in np.flatnonzero(cm)[:30]:
        n = int(sv["company_rows"][int(i)])
        cand.append((n * (3 if cst[int(i)] else 1), sv["companies"][int(i)], "company", n))
    fr = _field_rows(ix)
    for path, node in taxonomy.CATEGORY_INDEX.items():
        name = node.get("name", "")
        if re.search(rx, feed_search.fold(name)):
            n = fr.get(path, 0)
            cand.append((n * (2 if feed_search.fold(name).startswith(q) else 1), name, "field", n))
    for label, count in cities:
        if feed_search.fold(label).startswith(q):
            cand.append((int(count) * 2, label, "city", int(count)))
    # A synonym typed in full ("blr", "swe", "bpo") suggests what it stands for.
    for alt in sorted(feed_search._PHRASES.get(q, ()), key=len, reverse=True):
        if alt != q:
            for label, count in cities:
                if feed_search.fold(label) == alt:
                    cand.append((10 ** 9 + int(count), label, "city", int(count)))
            # The abbreviation typed in full: what it stands for leads (longest spelling first).
            cand.append((10 ** 8 + len(alt), alt, "synonym", 0))
    caps = {"title": 5, "company": 3, "field": 2, "city": 2, "synonym": 2}
    used, out, seen = {}, [], set()
    for score, text, kind, n in sorted(cand, key=lambda c: -c[0]):
        key = text.lower()
        if key in seen or used.get(kind, 0) >= caps[kind]:
            continue
        seen.add(key)
        used[kind] = used.get(kind, 0) + 1
        out.append({"text": text, "kind": kind, "count": n})
        if len(out) >= limit:
            break
    if not out or all(o["kind"] == "title" and o["count"] < 3 for o in out):
        fixed, changed = correct_query(ix, q)
        if changed:
            better = suggest(ix, fixed, cities, limit)
            return [dict(o, did_you_mean=True) for o in better] or \
                [{"text": fixed, "kind": "did_you_mean", "count": 0, "did_you_mean": True}]
    return out


def prewarm_search(ix: "FeedIndex", n: int = 200):
    """Builds the search tables for the most common title words, so common searches never
    start cold after a build."""
    sv = search_vocab(ix)
    for w in sv["common"][:n]:
        if len(w) >= 3:
            ix.text_table("v_title", w)


def _spread_employers(order: np.ndarray, company: np.ndarray, block: np.ndarray, run: int) -> np.ndarray:
    """`order` with each employer's rows spread out inside its block (a run of rows with the same
    `block` value in `order`: tier, band and closeness), `run` at a time:
    every employer's first `run` rows keep their order, then every employer's next `run`, and so on.

    One employer with many openings filled whole first screens (PersonaBench: 19 of a feed's top 20
    from one hospital group; 4.8 of 20 on average). Rows never leave their block, so no looser match
    climbs above a closer one, and each employer's own rows keep their order. `run` <= 0 turns it off.
    """
    if run <= 0 or len(order) < 2:
        return order
    c = company[order].astype(np.int64)
    key = block[order].astype(np.int64)
    # A block is a run of equal keys in the order as given, numbered in that order, so blocks
    # keep their sequence whatever their key values.
    b = np.concatenate(([0], np.cumsum(key[1:] != key[:-1]))).astype(np.int64)
    pos = np.arange(len(order), dtype=np.int64)
    # k-th row of its employer within its block, counted in order
    g = np.lexsort((pos, c, b))
    gb, gc = b[g], c[g]
    start = np.ones(len(g), dtype=bool)
    start[1:] = (gb[1:] != gb[:-1]) | (gc[1:] != gc[:-1])
    first = np.maximum.accumulate(np.where(start, np.arange(len(g)), 0))
    k = np.empty(len(g), dtype=np.int64)
    k[g] = np.arange(len(g)) - first
    return order[np.lexsort((pos, k // run, b))]


def _drop_copies(order: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """`order` without the rows whose group (FeedIndex.copy_groups, by position) came earlier."""
    g = groups[order]
    at = np.flatnonzero(g >= 0)
    if not len(at):
        return order
    _, first = np.unique(g[at], return_index=True)
    keep = np.ones(len(order), dtype=bool)
    keep[at] = False
    keep[at[first]] = True
    return order[keep]


def _stable_argsort(key: np.ndarray) -> np.ndarray:
    """np.argsort(key, kind="stable") for int64, about three times faster: numpy's default sort
    uses the processor's vector instructions, and only equal keys then need putting in order."""
    order = np.argsort(key)
    if len(order) < 2:
        return order
    s = key[order]
    same = s[1:] == s[:-1]
    if same.any():
        run = np.concatenate(([0], np.cumsum(~same)))
        at = np.flatnonzero(np.concatenate((same, [False])) | np.concatenate(([False], same)))
        order[at] = np.sort((run[at] << 32) | order[at]) & 0xFFFFFFFF
    return order


def _lru_key(cache_key) -> str:
    """What the result cache keeps for a caller's key: its SHA-256, never the key itself."""
    return hashlib.sha256(str(cache_key).encode("utf-8", "surrogatepass")).hexdigest()


class Result:
    __slots__ = ("total", "exact_total", "order", "exact", "band", "why", "rank", "tier",
                 "skill_hits", "relaxed", "facets", "option_totals", "sections", "ms", "gated")


class Engine:
    """Answers feed requests from a FeedIndex. Stateless apart from a small result LRU."""

    def __init__(self, city_variants: dict, companies_fn, min_rows: int = 20, field_domains=None,
                 field_gates: bool = True):
        self.city_variants = city_variants or {}
        self.companies_fn = companies_fn          # -> feed_search.CompanyIndex
        # prefs -> industry domains, for profiles from the older onboarding that saved broad
        # fields ("Sales") rather than categories (dashboard._field_domains).
        self.field_domains = field_domains
        # Field-of-study gates (study_gate). Off only for the parity audit against the SQL
        # feed, which has no notion of them.
        self.field_gates = field_gates
        # Under this many roles the person may take, work authorisation ranks instead of
        # excluding (the never-empty floor dashboard.build_feed_relaxed also applies).
        self.min_rows = min_rows
        self._lru: OrderedDict = OrderedDict()
        self._lru_lock = threading.Lock()
        self._lru_bytes = 0
        self.cache_bytes = int(os.environ.get("FEED_INDEX_CACHE_MB", "32")) << 20

    # ---- pieces ----
    def eligibility(self, ix: FeedIndex, p: dict, req: dict, now: float):
        """(mask, tier) over all rows: the rows this person may apply to, and for the
        never-empty fallback the tier (0 can take it, 1 only by loosened routes)."""
        at = now - now % 600              # the ages below are in days; to ten minutes, so everybody shares the answer

        def listed():
            m = ix.alive & ~((ix.agg == 1) & (ix.seen < at - STALE_AGGREGATOR_S))
            m &= ~ix.agg_twin_mask()      # D1: the employer's own posting wins over its re-post
            return m & ~((ix.seen > 0) & (ix.seen < at - STALE_ROW_S))
        m = ix._cached(("listed", at), listed).copy()
        allowed = education_allowed(p.get("education") or "")
        if allowed:
            edu_t = ix.v_edu.mask(allowed)
            if "unspecified" in allowed:
                edu_t[ix.v_edu.codes[NULL]] = True
            m &= edu_t[ix.edu] | ((ix.inf & INF_BITS["education"]) > 0)
        exp = p.get("exp") or []
        rt = ix.rt
        seniority = (ix.inf & INF_BITS["seniority"]) > 0
        experience = (ix.inf & INF_BITS["experience"]) > 0
        is_mid = rt == ix.v_rt.codes.get("mid", -9)
        if isinstance(exp, list) and len(exp) > 1 and isinstance(exp[1], (int, float)):
            hi = int(exp[1])
            # One year over the stated ceiling still gets considered ("2+ years" for someone
            # with one): applying to a stretch role is the person's call.
            # No slack at all for someone with at most a year: "2+ years" is a stretch of
            # double their experience, and a seeker who stated 0-1 reported seeing 2, 3 and 4+.
            slack = 0 if hi <= 1 else 1
            m &= ((ix.yoe < 0) | (ix.yoe <= hi + slack) | (experience & seniority)
                  | (is_mid & (ix.yoe == 2) & seniority))
            if hi <= 2 and not still_studying(p):
                # A title above entry (senior, lead, a manager with reports) is not a stretch
                # for someone with a year or two, whatever placeholder years the row carries.
                top = ix.v_rt.mask(["senior", "lead_exec", "founding_engineer"])[rt]
                m &= ~(((ix.grade & 6) > 0) | top) | (rt == ix.v_rt.codes.get("internship", -9))
        if still_studying(p):
            code = ix.v_rt.codes.get
            is_intern = rt == code("internship", -9)
            is_ng = rt == code("new_grad", -9)
            is_jr = rt == code("junior", -9)
            yoe0 = np.where(ix.yoe < 0, 0, ix.yoe)
            plain = (ix.grade & 7) == 0          # no roman grade, no senior title (bits 1 and 2)
            entry = is_intern | ((is_ng | (is_jr & (yoe0 <= 1))) & plain)
            unstated = ((is_jr | is_mid) & seniority & (experience | (is_mid & (ix.yoe == 2)))
                        & plain)
            ok = entry | unstated
            gigs = sorted({str(k).strip().lower() for k in
                           (req.get("employment_kinds") or p.get("employment_types") or [])}
                          & {"freelance", "volunteer"})
            if gigs:
                senior = ix.v_rt.mask(["senior", "lead_exec", "founding_engineer"])[rt]
                ok |= ix.v_emp.mask(gigs)[ix.emp] & ~senior & (~is_mid | seniority)
            m &= ok
        asked = {str(r).strip().lower() for r in (req.get("role_types") or [])}
        mt = _months_until(p.get("grad_year"), p.get("grad_month"))
        lo_ = exp[0] if isinstance(exp, list) and exp else 0
        experienced = isinstance(lo_, (int, float)) and lo_ >= 2 and not still_studying(p)
        if (experienced or not (mt is None or mt <= NEW_GRAD_HORIZON_MONTHS)) and "new_grad" not in asked:
            m &= rt != ix.v_rt.codes.get("new_grad", -9)
        if "internship" not in asked and not still_studying(p):
            lo = exp[0] if isinstance(exp, list) and exp else 0
            if isinstance(lo, (int, float)) and lo >= 1:
                m &= rt != ix.v_rt.codes.get("internship", -9)
        # The older one-value filters (?work_mode=remote, ?domain=data), from saved links and API callers. Unlike a
        # chip these match strictly, and a row that says nothing counts as the value the SQL feed gives it.
        for key, wanted in (req.get("strict") or {}).items():
            if key == "visa":
                m &= ix.visa == 1
                continue
            vocab, col, silent = STRICT_COLUMNS[key]
            names, vocab = {str(v).lower() for v in wanted}, getattr(ix, vocab)
            if silent in names:
                names |= {NULL, ""}              # a column keeps its blanks as one or the other
            t = vocab.mask([v for v in vocab.values if str(v).lower() in names])
            m &= t[getattr(ix, col)]
        if req.get("exclude_aggregators"):
            m &= ix.agg == 0
        excl = set(req.get("excluded_sources") or [])
        if "direct" in excl:
            m &= ix.agg == 1
        for i, (slug, _) in enumerate(SOURCE_PLATFORMS, 1):
            if slug in excl:
                m &= ~((ix.agg == 1) & (ix.host == i))
        if "other" in excl:
            m &= ~((ix.agg == 1) & (ix.host == 3))
        if req.get("search"):
            m &= self.search_mask(ix, req["search"])
        route = self.route_mask(ix, p, req.get("routes") or profile_routes(p))
        return m, route

    def study_gate(self, ix: FeedIndex, p: dict, sub: np.ndarray, skill_hits: np.ndarray) -> np.ndarray:
        """Over `sub`: True where this person can realistically be considered (see STRICT_GATES)."""
        ok = np.ones(len(sub), dtype=bool)
        study = study_field(p)
        if not self.field_gates or study == (None, None):
            return ok
        picks = field_picks(p)
        cat = ix.cat[sub]
        real = (((ix.inf[sub] & INF_BITS["education_field"]) > 0)
                | (~ix.v_edu.mask(["unspecified", NULL])[ix.edu[sub]]
                   & ((ix.inf[sub] & INF_BITS["education"]) == 0)))
        picked = ix.cat_table(picks)[cat] if picks else np.zeros(len(sub), dtype=bool)
        if picks:
            # A pick also covers rows filed at its ancestors: someone who picked Surgery is
            # not gated out of rows filed at Physician itself.
            picked |= ix.cat_table(sorted({a for pk in picks for a in taxonomy.category_ancestors(pk)}),
                                   prefix=False)[cat]
        startup = ix.org[sub] == ix.v_org.codes.get("startup", -9)
        proof = (skill_hits >= 2) | (startup & (skill_hits >= 1))
        open_inside = ix.cat_table(OPEN_INSIDE)[cat]
        for path, allowed in STRICT_GATES.items():
            if _allowed(study, allowed):
                continue
            ok &= ~(ix.cat_table([path])[cat] & real & ~picked)
        for path, allowed in SOFT_GATES.items():
            if _allowed(study, allowed):
                continue
            ok &= ~(ix.cat_table([path])[cat] & real & ~picked & ~proof & ~open_inside)
        return ok

    def route_mask(self, ix: FeedIndex, p: dict, routes) -> np.ndarray | None:
        """dashboard.eligibility_route_sql over the columns; None for no restriction. The same for everybody with the
        same right to work, so kept per snapshot."""
        auth = authorised_scopes(p)
        if not auth and not needs_sponsorship_everywhere(p):
            return None
        routes = [r for r in routes if r in ROUTES] or list(ROUTES)
        may = clearable_scopes(p), citizen_scopes(p)
        key = ("route", tuple(sorted(auth)), tuple(sorted(set(routes))), tuple(sorted(may[0])), tuple(sorted(may[1])))

        def build():
            out = self._route_mask(ix, auth, routes, *may)
            out.flags.writeable = False         # shared between requests
            return out
        return ix._cached(key, build)

    def _route_mask(self, ix: FeedIndex, auth, routes, clearable, citizen) -> np.ndarray:
        visa_not_false = ix.visa != 0
        rloc_not_true = ix.rloc != 1
        null_scope = ix.v_scope.codes[NULL]
        out = np.zeros(ix.n, dtype=bool)
        auth_t = ix.scope_table(auth)
        in_auth_u = auth_t[ix.scope] | ((ix.scope == null_scope) & ("unspecified" in auth))
        overlap = _scopes_any_full(ix, auth_t)
        remote_or_unspec = ix.scope_table(("remote", "unspecified"))[ix.scope]
        if "authorized" in routes:
            # A "remote" role that says you must already live in some country (a US-resident
            # remote job) is not open to someone authorised elsewhere: same refusal test as
            # the sponsored route. Keep in step with dashboard.eligibility_route_sql.
            out |= in_auth_u | overlap | (remote_or_unspec & visa_not_false & rloc_not_true)
            # A remote or unplaced role that refuses sponsorship, or asks you to live there
            # already, names no country, so the test above hid it from everyone, the people who
            # could take it included (about 9,500 roles on 2 Jan 2027). Its employer's other
            # live roles say where it hires: it is open to someone authorised in one of those
            # countries. Keep in step with dashboard.eligibility_route_sql.
            if auth:
                refuses = (ix.visa == 0) | (ix.rloc == 1)
                home_co = ix.company_scope_table(auth)[ix.company]
                out |= remote_or_unspec & refuses & home_co
        if "sponsored" in routes:
            # A NULL scope reads as '' here, neither remote nor unspecified, so it passes the
            # scope tests exactly as in SQL.
            # float64, as Postgres does: visa_likelihood is a 4-byte REAL, and REAL 0.45 is
            # 0.4499999881 against the NUMERIC threshold, so rows stored at exactly 0.45 fail it
            # in SQL. numpy 2 would cast the threshold down to float32 and let them through.
            lik = np.nan_to_num(ix.vlik.astype(np.float64), nan=0.0)
            out |= (~in_auth_u & ~remote_or_unspec & visa_not_false & rloc_not_true
                    & ((ix.visa == 1) | (lik >= inference.SPONSOR_FEED_THRESHOLD)))
        if "borderless" in routes:
            out |= visa_not_false & rloc_not_true & ((ix.scope == ix.v_scope.codes.get("remote", -9))
                                                     | (ix.hglob == 1))
        for bits, may in ((CLEARED | RESIDENT, clearable), (CITIZEN, citizen)):
            asks = (ix.grade & bits) > 0
            if not asks.any():
                continue
            may_t = ix.scope_table(may)
            ok = may_t[ix.scope] | _scopes_any_full(ix, may_t)
            if set(may) & set(taxonomy.CLEARANCE_SCOPES):
                ok |= remote_or_unspec | (ix.scope == null_scope)
            out &= ~asks | ok
        return out

    def search_mask(self, ix: FeedIndex, query: str) -> np.ndarray:
        """feed_search.search_sql over the columns: every term matches somewhere."""
        q = " ".join(str(query).lower().split())

        def build():
            companies = self.companies_fn()
            m = np.ones(ix.n, dtype=bool)
            for term in feed_search.terms(q, companies):
                variants = ({term} | feed_search._PHRASES.get(term, set())
                            | set(self.city_variants.get(term, [])))
                t = np.zeros(ix.n, dtype=bool)
                for v in sorted(variants):
                    t |= ix.text_table("v_title", v)[ix.title]
                    t |= ix.text_table("v_company", v)[ix.company]
                    t |= ix.text_table("v_loc", v)[ix.loc]
                paths = sorted({pp for v in variants for pp in feed_search._category_paths(v)})
                if paths:
                    t |= ix.cat_table(paths)[ix.cat]
                if term in feed_search.COUNTRY_ALIASES and term not in feed_search.STOP:
                    code = feed_search.COUNTRY_ALIASES[term]
                    st = ix.scope_table([code])
                    t |= st[ix.scope] | _csr_any(ix.scopes_ptr, ix.scopes_codes, st)
                if term in feed_search.REMOTE:
                    t |= (ix.scope == ix.v_scope.codes.get("remote", -9)) | (ix.arr == ix.v_arr.codes.get("remote", -9))
                if term in feed_search.LEVEL:
                    t |= ix.v_rt.mask(feed_search.LEVEL[term])[ix.rt]
                if term in feed_search.EMPLOYMENT:
                    t |= ix.v_emp.mask(feed_search.EMPLOYMENT[term])[ix.emp]
                hits = companies.find(term)
                if hits:
                    t |= ix.v_company.mask(hits)[ix.company]
                t |= _csr_any(ix.skills_ptr, ix.skills_codes, ix.v_skill.mask(sorted(variants)))
                m &= t
            return m
        return ix._cached(("search", q), build)

    def role_type_mask(self, ix, sub, want):
        """dashboard.role_type_condition (not broad) over the subset `sub`."""
        want = {str(r).strip().lower() for r in want}
        rt = ix.rt[sub]
        t = ix.v_rt.mask(want)
        if "internship" in want:
            t[ix.v_rt.codes[NULL]] = True          # COALESCE(role_type, 'internship')
        m = t[rt]
        if "new_grad" in want:
            yoe0 = np.where(ix.yoe[sub] < 0, 0, ix.yoe[sub])
            m |= (rt == ix.v_rt.codes.get("junior", -9)) & (yoe0 <= 1)
        return m

    def employment_mask(self, ix, sub, kinds):
        """dashboard.employment_condition over `sub`; None when nothing was asked."""
        wanted = [str(k).strip().lower() for k in kinds or [] if str(k).strip()]
        if not wanted:
            return None
        emp_ft = ix.emp[sub]
        null_emp = ix.v_emp.codes[NULL]
        not_intern = ix.rt[sub] != ix.v_rt.codes.get("internship", -9)
        if wanted == [FT_AND_PERMANENT]:
            # Neither stated as part time / freelance nor as a contract or other fixed term.
            ex = ix.v_emp.mask(tuple(NOT_FULL_TIME) + tuple(NOT_PERMANENT))
            return not_intern & ~ex[emp_ft]
        out = np.zeros(len(emp_ft), dtype=bool)
        for chip, excluded in (("full_time", NOT_FULL_TIME), ("permanent", NOT_PERMANENT)):
            if chip in wanted:
                ex = ix.v_emp.mask(excluded)
                if "full_time" in excluded:
                    ex[null_emp] = True
                out |= not_intern & ~ex[emp_ft]      # NULL employment reads as full_time: kept
        rest = [k for k in wanted if k not in ("full_time", "permanent")]
        if rest:
            vals = taxonomy.employment_type_values(rest)
            t = ix.v_emp.mask(vals)
            if "full_time" in vals:
                t[null_emp] = True
            out |= t[emp_ft]
        return out

    def kind_mask(self, ix, sub, levels, hours):
        """Level and hours as one condition: internships, OR (the other levels AND the hours).

        Once levels are given, only those levels count: "Internship" alone is internships, even
        when the profile saved "full time" (hours describe the job levels, not a level of their
        own). With no level at all, the hours alone decide. None: nothing to apply."""
        levels = sorted({str(r).strip().lower() for r in levels or [] if str(r).strip()})
        jobs = [r for r in levels if r != "internship"]
        emp = self.employment_mask(ix, sub, hours)
        if not levels:
            return emp
        out = self.role_type_mask(ix, sub, ["internship"]) if "internship" in levels else None
        if jobs:
            job = self.role_type_mask(ix, sub, jobs)
            if emp is not None:
                job &= emp
            out = job if out is None else (out | job)
        return out

    def place_masks(self, ix, sub, cities, scopes):
        """(city_hit, country_hit, remote_hit) over `sub` for a place answer."""
        city_hit = np.zeros(len(sub), dtype=bool)
        covered = set()
        if cities:
            by_scope = {}
            for c in cities:
                by_scope.setdefault(_city_scope(c), []).append(c)
            loc = ix.loc[sub]
            for sc, cs in by_scope.items():
                hit = ix.loc_city_table(cs, self.city_variants)[loc]
                if sc:
                    covered.add(sc)
                    st = ix.scope_table([sc, "unspecified", "multiple"], null_as=None)
                    ok = st[ix.scope[sub]] | _csr_any_sub(ix, sub, ix.scope_table([sc]))
                    hit &= ok
                city_hit |= hit
        scopes = sorted({str(s).lower() for s in scopes if str(s).lower() != "remote"})
        country_hit = np.zeros(len(sub), dtype=bool)
        if scopes:
            st = ix.scope_table(scopes)
            country_hit = st[ix.scope[sub]] | _csr_any_sub(ix, sub, st)
        chosen = sorted(set(scopes) | covered)
        in_chosen = country_hit
        if covered - set(scopes):
            ct = ix.scope_table(chosen)
            in_chosen = ct[ix.scope[sub]] | _csr_any_sub(ix, sub, ct)
        remote_code = ix.v_scope.codes.get("remote", -9)
        is_remote = (ix.scope[sub] == remote_code) | (ix.arr[sub] == ix.v_arr.codes.get("remote", -9))
        no_country = (ix.scopes_ptr[sub + 1] - ix.scopes_ptr[sub]) == 0
        remote_hit = is_remote & (no_country | in_chosen)
        return city_hit, country_hit, remote_hit

    # ---- the request ----
    def run(self, ix: FeedIndex, p: dict, req: dict) -> Result:
        t0 = time.perf_counter()
        key = None
        if req.get("cache_key"):
            # Only a digest is kept. The caller's key names the whole feed, profile included,
            # and used to carry a person's résumé text in full: up to 256 of them sat in this
            # cache for as long as the process ran, tens of KB each. Equal keys still meet.
            key = (_lru_key(req["cache_key"]), ix.loaded_at, id(ix.alive))
            with self._lru_lock:
                hit = self._lru.get(key)
                if hit is not None:
                    self._lru.move_to_end(key)
                    return hit[0]
        now = time.time()
        elig, route = self.eligibility(ix, p, req, now)
        tier_all = np.zeros(ix.n, dtype=np.int8)
        relaxed = []
        if route is not None:
            strict = elig & route
            if req.get("search") or int(np.count_nonzero(strict)) >= self.min_rows:
                elig = strict
            else:
                tier_all = np.where(route, 0, 1).astype(np.int8)
                if int(np.count_nonzero(elig)) > int(np.count_nonzero(strict)):
                    relaxed = ["work authorisation"]
                else:
                    elig = strict
        sub = np.flatnonzero(elig)
        # Skills: the person's skills found in the row's tags or title (proof of work for the
        # field gates, and the order of the far rows below the card).
        skills = sorted({str(s).strip().lower() for s in (p.get("skills") or []) if str(s).strip()})
        skill_hits = np.zeros(len(sub), dtype=np.int16)
        if skills:
            skill_hits = ix.skill_counts(tuple(skills))[sub]
            tt = ix.title_table_for(tuple(s for s in skills if len(s) >= 3))
            skill_hits = skill_hits + tt[ix.title[sub]].astype(np.int16)
        gate = self.study_gate(ix, p, sub, skill_hits)
        r = Result()
        r.gated = int(len(sub) - np.count_nonzero(gate))
        if r.gated:
            sub, skill_hits = sub[gate], skill_hits[gate]
        r.relaxed = relaxed
        r.total = len(sub)
        sec = section_values(p, req, self.field_domains)
        r.sections = sec["_src"]
        tier = tier_all[sub]
        cat = ix.cat[sub]
        # Field
        field_ok = np.ones(len(sub), dtype=bool)
        field_pts = np.zeros(len(sub), dtype=np.int16)
        fd = np.zeros(len(sub), dtype=np.int8)
        f = sec["field"]
        active_paths, profile_paths = [], field_picks(p)
        if f is not None:
            if f[0] == "paths":
                active_paths = f[1]
                field_ok = ix.cat_table(active_paths)[cat]
                field_pts = ix.cat_depth_table(active_paths)[cat].astype(np.int16) * 12
            elif f[0] == "profile":
                active_paths = f[1] + f[2]
                field_ok = ix.cat_table(active_paths)[cat]
                field_pts = np.maximum(ix.cat_depth_table(f[1])[cat].astype(np.int16) * 12,
                                       ix.cat_depth_table(f[2])[cat].astype(np.int16) * 12 - 6)
            else:
                doms = f[1]
                field_ok = ix.v_dom.mask(doms)[ix.dom[sub]]
            if f[0] in ("paths", "profile"):
                fd = np.where(field_ok, 0, 6).astype(np.int8)
                if f[0] == "paths" and profile_paths:
                    prof_all = profile_paths + sorted(set(taxonomy.widen_leaves(profile_paths)))
                    fd = np.where(~field_ok & ix.cat_table(prof_all)[cat], 1, fd).astype(np.int8)
                # Rows filed at an ANCESTOR of what was picked ("Project Engineer" filed at
                # engineering for someone who picked mechanical) are the parent category: as
                # close as a sibling of a pick, ahead of the rest of the same field.
                parents = sorted({a for pk in (active_paths + (profile_paths or []))
                                  for a in taxonomy.category_ancestors(pk) if a != pk})
                if parents:
                    at_parent = ix.cat_table(parents, prefix=False)[cat]
                    fd = np.where(~field_ok & at_parent & (fd > 1), 1, fd).astype(np.int8)
                dist = taxonomy.root_distances(active_paths + (profile_paths or []))
                roots = ix.cat_root[cat]
                for hops, d in ((0, 2), (1, 3), (2, 4), (3, 5)):
                    rs = {k for k, h in dist.items() if h == hops}
                    if rs:
                        hit = ix.root_table(rs)[roots]
                        fd = np.where((fd > d) & hit, d, fd).astype(np.int8)
            else:
                fd = np.where(field_ok, 0, 4).astype(np.int8)
        # Place
        place_ok = np.ones(len(sub), dtype=bool)
        place_pts = np.zeros(len(sub), dtype=np.int16)
        place_named = np.zeros(len(sub), dtype=bool)
        remote_hit_all = np.zeros(len(sub), dtype=bool)
        pd = np.zeros(len(sub), dtype=np.int8)
        pl = sec["place"]
        mode_allows_remote = sec["mode"] != ["office"]
        if pl is not None:
            cities, scopes = pl
            city_hit, country_hit, remote_hit = self.place_masks(ix, sub, cities, scopes)
            # A country the employer's other postings suggest (not the posting) is "same
            # country", never an exact place match.
            loc_guess = (ix.inf[sub] & INF_BITS["location_scope"]) > 0
            city_hit &= ~loc_guess
            country_hit &= ~loc_guess
            if not mode_allows_remote:
                remote_hit = np.zeros(len(sub), dtype=bool)
            # Any of the places named: a city, a whole country, or a remote role open to them.
            place_ok = city_hit | country_hit | remote_hit
            remote_hit_all = remote_hit
            place_pts = np.where(city_hit, 60, np.where(country_hit, 45, np.where(remote_hit, 35, 0))).astype(np.int16)
            place_named = city_hit | country_hit
            # Loosening distance
            pd = np.where(place_ok, 0, 5).astype(np.int8)
            if sec["_src"].get("place") == "chip":
                pc = [c for c in p.get("cities") or [] if str(c).strip()]
                pls = [taxonomy.COUNTRY_TO_SCOPE.get(str(c).lower(), str(c).lower())
                       for c in p.get("location_countries") or []] or authorised_scopes(p)
                if pc or pls:
                    a, b, c_ = self.place_masks(ix, sub, pc, pls)
                    pd = np.where(~place_ok & (a | b | c_), 1, pd).astype(np.int8)
            chosen = sorted({_city_scope(c) for c in cities} - {None} | set(scopes))
            if chosen:
                same = ix.scope_table(chosen)
                pd = np.where((pd > 2) & (same[ix.scope[sub]] | _csr_any_sub(ix, sub, same)), 2, pd).astype(np.int8)
            unk = ix.scope_table(("unspecified", "multiple"), null_as="unspecified")
            pd = np.where((pd > 2) & unk[ix.scope[sub]], 2, pd).astype(np.int8)
            dist = taxonomy.scope_distances(chosen)
            for level, d in ((1, 3), (2, 4)):
                ss = sorted(k for k, v in dist.items() if v == level)
                if ss:
                    st = ix.scope_table(ss)
                    pd = np.where((pd > d) & (st[ix.scope[sub]] | _csr_any_sub(ix, sub, st)), d, pd).astype(np.int8)
        home = authorised_scopes(p)
        if home:
            ht = ix.scope_table(home)
            in_home = ht[ix.scope[sub]] | _csr_any_sub(ix, sub, ht)
            place_pts = place_pts + np.where(in_home, 3, 0).astype(np.int16)
            # A city or country the person named but may not work in (a wished-for move abroad)
            # ranks below the same-country roles and below an open remote role, whatever the
            # place chip's own points: someone authorised in India saw Singapore and US roles
            # level with Bengaluru ones.
            place_pts = place_pts - np.where(place_named & ~in_home, 30, 0).astype(np.int16)
        # Level and hours
        levels, hours = sec["kind"]
        kind_ok = self.kind_mask(ix, sub, levels, hours)
        if kind_ok is None:
            kind_ok = np.ones(len(sub), dtype=bool)
        guessed = (ix.inf[sub] & INF_BITS["seniority"]) > 0
        level_pts = np.zeros(len(sub), dtype=np.int16)
        if levels:
            lv = self.role_type_mask(ix, sub, levels)
            level_pts = np.where(lv & ~guessed, 30, np.where(lv, 10, 0)).astype(np.int16)
        # Work mode
        modes = sec["mode"]
        remote_row = ((ix.arr[sub] == ix.v_arr.codes.get("remote", -9))
                      | (ix.scope[sub] == ix.v_scope.codes.get("remote", -9)))
        mode_ok = np.ones(len(sub), dtype=bool)
        mode_pts = np.zeros(len(sub), dtype=np.int16)
        if modes == ["remote"]:
            mode_ok = remote_row
            mode_pts = np.where(remote_row, 20, 0).astype(np.int16)
        elif modes == ["office"]:
            mode_ok = ~remote_row
            stated = ix.v_arr.mask(["on_site", "hybrid"])[ix.arr[sub]]
            mode_pts = np.where(stated, 20, np.where(remote_row, 0, 10)).astype(np.int16)
        # Company type
        org_ok = np.ones(len(sub), dtype=bool)
        org_pts = np.zeros(len(sub), dtype=np.int16)
        if sec["org"]:
            want = sec["org"][0]
            org_ok = ix.org[sub] == ix.v_org.codes.get(want, -9)
            other = ix.org[sub] == ix.v_org.codes.get("mnc" if want == "startup" else "startup", -9)
            org_pts = np.where(org_ok, 20, np.where(other, 0, 10)).astype(np.int16)
        # Shift: a role that states one of those picked in the filter pane
        shift_ok = np.ones(len(sub), dtype=bool)
        if sec["shift"]:
            shift_ok = (ix.shift[sub] & shift_tags.mask(sec["shift"])) != 0
            if sec["_src"]["shift"] == "profile":       # what they can work: only a role that states other hours is out
                shift_ok |= (ix.shift[sub] & shift_tags.mask(shift_tags.CLOCK)) == 0
        # Pay
        pay_ok = (ix.unpaid[sub] == 0) if sec["pay"] else np.ones(len(sub), dtype=bool)
        agency = ix.agency_table()[ix.company[sub]]
        pay_ok &= ~agency
        # Posted within
        posted = ix.posted[sub]
        # A date more than 400 days old is still the employer's date: falling back to the scrape
        # time there made a year-old posting look as new as the day we first read it.
        valid_post = (posted > 0) & (now - posted >= -86400)
        age_s = np.where(valid_post, now - posted, now - ix.scraped[sub])
        fresh_ok = np.ones(len(sub), dtype=bool)
        if sec["fresh"]:
            fresh_ok = age_s <= float(sec["fresh"]) * 3600
        # Exact matches and the loosening ladder.
        others = [("level", kind_ok), ("mode", mode_ok), ("shift", shift_ok), ("org", org_ok), ("pay", pay_ok),
                  ("fresh", fresh_ok)]
        exact = field_ok & place_ok
        for _, mk in others:
            exact &= mk
        # With nothing answered and nothing picked (a signed-out visitor) there is no line to
        # draw: every row is as good a match as any other, so no card and no "Y of X".
        has_exact_sections = any(v in ("chip", "profile") for v in sec["_src"].values()) or             sec["_src"].get("place") == "default"
        exact &= tier == 0
        # How far a row sits from the exact set, as one score (lower is closer): field and place
        # distance plus a weight for each other section it misses. A different level weighs
        # more than "elsewhere in the country" (a five-year engineer should see senior roles in
        # another city before internships in their own); hours, work mode, company type and
        # posting date weigh least.
        f_w = np.array([0, 1, 2, 4, 6, 8, 10], dtype=np.int16)[np.minimum(fd, 6)]
        p_w = np.array([0, 1, 2, 4, 6, 8], dtype=np.int16)[np.minimum(pd, 5)]
        weights = {"level": 3, "mode": 1, "shift": 2, "org": 1, "pay": 2, "fresh": 1}
        closeness = (f_w + p_w).astype(np.int16)
        for name, mk in others:
            closeness += np.where(mk, 0, weights[name]).astype(np.int16)
        # A level two or more rungs from every level asked for (a junior role for someone with
        # twelve years, a director role for someone with two) is further than a neighbouring
        # field at their level: one rung off costs 3, two or more cost 6, against 4 for the
        # neighbouring field (PersonaBench g2; RUBRIC.md r1 "a level one step off").
        if levels:
            gap = _rung_gap(ix, sub, levels)
            closeness += np.where(~kind_ok & ~guessed & (gap >= 2), 3, 0).astype(np.int16)
            # A level the classifier only guessed ("Data Engineer" filed mid) is no evidence of a
            # mismatch for someone past their first two years: their hours decide alone, so a
            # neighbouring field's untitled role is not charged a level miss it may not have.
            # Early careers keep the charge (their guessed mid goes to the far band below).
            exp_w = p.get("exp") or []
            settled = (not still_studying(p) and isinstance(exp_w, list) and len(exp_w) > 1
                       and isinstance(exp_w[1], (int, float)) and exp_w[1] > 2)
            if settled:
                emp_ok = self.employment_mask(ix, sub, hours)
                if emp_ok is None:
                    emp_ok = np.ones(len(sub), dtype=bool)
                closeness -= np.where(~kind_ok & guessed & emp_ok, weights["level"], 0).astype(np.int16)
        mismatch = np.zeros(len(sub), dtype=np.int8)
        for _, mk in others:
            mismatch += (~mk).astype(np.int8)
        # Band: 0 exact, 1 close (their other picks, a related field, a nearby place, or only
        # a level/hours/mode/company/pay/date difference), 2 further out.
        far = (fd >= 4) | (pd >= 4)
        # Someone early in their career (studying, or at most two years in): a role that only
        # carries the classifier's placeholder "mid" is a guess at their level, so it sits
        # with the far rows, and roles that state an entry level (graduate, trainee, junior,
        # intern) come first among those. The real user this was built for was shown managers
        # and sales leads ahead of graduate trainee posts in fields he had not picked.
        exp_ = p.get("exp") or []
        early = still_studying(p) or (isinstance(exp_, list) and len(exp_) > 1
                                      and isinstance(exp_[1], (int, float)) and exp_[1] <= 2)
        rt_sub = ix.rt[sub]
        entry_stated = np.zeros(len(sub), dtype=bool)
        mid_guess = np.zeros(len(sub), dtype=bool)
        if early:
            entry_stated = ix.v_rt.mask(["new_grad", "junior", "internship"])[rt_sub]
            mid_guess = (rt_sub == ix.v_rt.codes.get("mid", -9)) & ((ix.inf[sub] & INF_BITS["seniority"]) > 0)
        # A role reached only by sponsorship, in a country the person neither works in nor named
        # (someone in Germany asking for sponsorship in the Netherlands, shown a UK role that
        # would sponsor), is a far place however near the country: they asked about one move.
        unnamed_abroad = np.zeros(len(sub), dtype=bool)
        if home and pl is not None and "sponsored" in (req.get("routes") or profile_routes(p)):
            ht_ = ix.scope_table(home)
            abroad_ = (~ht_[ix.scope[sub]] & ~_csr_any_sub(ix, sub, ht_)
                       & ~ix.scope_table(("remote", "unspecified", "multiple"))[ix.scope[sub]]
                       & (ix.scope[sub] != ix.v_scope.codes[NULL]))
            unnamed_abroad = abroad_ & ~place_named & ~remote_hit_all
            far = far | unnamed_abroad
        band = np.where(exact, 0, np.where(far | mid_guess, 2, 1)).astype(np.int8)
        sk_bucket = np.minimum(skill_hits + 2 * entry_stated, 3)
        # Skills reorder only the far band: among unrelated fields and far-off places, the
        # roles that use what the person can do come first. Closer rows keep their distance
        # order (their other picks before related fields before nearby places).
        sk_key = np.where(band == 2, -sk_bucket, 0)
        # Rank inside a group (higher first).
        rank = (field_pts + place_pts + level_pts + mode_pts + org_pts
                + np.minimum(skill_hits, 3) * 8).astype(np.int32)
        # The jobs they have had (work_history.py) lift roles in the same work (half as much for work
        # next to it, a little more at an employer they know) among those in the field they asked for. At most 8 points: no more than one
        # matched skill, and less than one step of field depth.
        history = p.get("work_history")
        if history:
            lift = np.zeros(len(sub), dtype=np.int32)
            for path, pts in work_history.field_points(history).items():
                lift = np.maximum(lift, np.where(ix.cat_table([path])[cat], pts, 0))
            past = work_history.employers(history)
            if past:
                lift += np.where((lift > 0) & ix.company_named(past)[ix.company[sub]], work_history.EMPLOYER_POINTS, 0)
            rank += np.where(field_ok, lift, 0).astype(np.int32)
        exp = p.get("exp") or []
        if isinstance(exp, list) and len(exp) > 1 and all(isinstance(x, (int, float)) for x in exp[:2]):
            ys = ix.yoe[sub]
            rank += np.where((ys >= int(exp[0])) & (ys <= int(exp[1]))
                             & ((ix.inf[sub] & INF_BITS["experience"]) == 0), 5, 0).astype(np.int32)
        routes = req.get("routes") or profile_routes(p)
        if home and "sponsored" in routes:
            ht = ix.scope_table(home)
            abroad = (~ht[ix.scope[sub]] & ~_csr_any_sub(ix, sub, ht)
                      & ~ix.scope_table(("remote", "unspecified"))[ix.scope[sub]]
                      & (ix.scope[sub] != ix.v_scope.codes[NULL]))
            local_co = ix.company_scope_table(home)[ix.company[sub]]
            rank += np.where(abroad & (ix.visa[sub] == 1), 8,
                             np.where(abroad & local_co, -300, 0)).astype(np.int32)
        if sec["pay"]:
            rank += np.where(ix.unpaid[sub] == 1, -200, 0).astype(np.int32)
        rank += np.where(agency, -200, 0).astype(np.int32)
        tracked = req.get("tracked") or []
        if tracked:
            rank += np.where(ix.v_company.mask(tracked)[ix.company[sub]], 5000, 0).astype(np.int32)
        scraped = ix.scraped[sub]
        ids = ix.id[sub]
        sort = req.get("sort") or "match"
        if sort == "lucky":
            groups = [g for g in (active_paths or profile_paths)]
            if groups:
                own_roots = sorted({g.split("/", 1)[0] for g in groups})
                adj = [a for a in taxonomy.adjacent_roots(groups) if a not in own_roots]
                roots = ix.cat_root[cat]
                offbeat = np.where(ix.root_table(set(own_roots))[roots], 2,
                                   np.where(ix.root_table(set(adj))[roots], 1, 0))
            else:
                offbeat = np.zeros(len(sub), dtype=np.int8)
            offbeat = np.where(cat == ix.v_cat.codes[NULL], 3, offbeat)
            seed = int(hashlib.sha1(f"{req.get('seed', '')}:{datetime.date.today()}".encode()).hexdigest()[:8], 16)
            h = (ids.astype(np.uint64) * np.uint64(2654435761) + np.uint64(seed)) & np.uint64(0xFFFFFFFF)
            h = (h ^ (h >> np.uint64(13))) * np.uint64(0x5bd1e995) & np.uint64(0xFFFFFFFF)
            order = np.lexsort((ids, h, offbeat, tier))
        elif sort == "fresh":
            # Newest first means newest first: by the employer's posting date where it states
            # one, else when we first saw the role (the same age the card shows). Only the
            # eligibility tier stays on top, so roles the person cannot take by any normal
            # route never sit among the ones they can. Exact matches are NOT a group here: a
            # newer looser role used to sit below an older exact one, so "Newest" was not.
            age = np.clip(age_s.astype(np.int64), 0, (1 << 30) - 1)
            skey = (tier.astype(np.int64) << 40) | age
            order = _stable_argsort(skey)
        else:
            # One packed int64 key, one stable argsort (a lexsort over eight keys cost several
            # times more on the widest feeds). Most significant first:
            #   tier 1 bit | band 2 | old listing 1 | skills 2 | closeness 9 | rank 18 (descending) | age 30
            # Exact rows carry zeros in the loosening fields, so they order by rank then age.
            loose = np.where(exact, 0, np.minimum(closeness.astype(np.int64), 511))
            k_sk = np.where(exact, 0, 3 + sk_key).astype(np.int64)          # 0..3, skills first
            # Age is the posting date where the employer states one, else when we first saw it.
            age = np.clip(age_s.astype(np.int64), 0, (1 << 30) - 1)
            days = age // 86400
            fresh_rank = rank + _RECENCY_BY_DAY[np.minimum(days, len(_RECENCY_BY_DAY) - 1)]
            k_rank = (_RANK_SPAN - 1 - np.clip(fresh_rank.astype(np.int64) + _RANK_OFFSET, 0, _RANK_SPAN - 1))
            old = (days > STALE_LISTING_DAYS).astype(np.int64)
            skey = ((tier.astype(np.int64) << 62) | (band.astype(np.int64) << 60) | (old << 59) | (k_sk << 57)
                   | (loose << 48) | (k_rank << 30) | age)
            order = _stable_argsort(skey)
        # One row per identical posting. An employer that posts the same role several times
        # (JazzHR: five "Appointment Setter" ads, same title and place, five apply links) filled
        # a feed with copies, which read as a broken, random list. Keep the best-ranked copy.
        order = _drop_copies(order, ix.copy_groups()[sub])
        if sort not in ("fresh", "lucky"):
            # Blocks are tier, band and closeness: only equally close rows trade places.
            blk = (((tier.astype(np.int64) << 2) | band) << 10) | np.where(exact, 0, np.minimum(closeness, 1023))
            order = _spread_employers(order, ix.company[sub], blk, int(os.environ.get("FEED_EMPLOYER_RUN", "3")))
        # Compact dtypes: a result is cached per feed, and the widest feeds run to 500k rows.
        r.order = sub[order].astype(np.int32)
        r.exact = exact[order]
        r.band = band[order].astype(np.int8)
        r.rank = rank[order].astype(np.int32)
        r.tier = tier[order].astype(np.int8)
        r.skill_hits = np.minimum(skill_hits[order], 127).astype(np.int8)
        r.exact_total = int(np.count_nonzero(exact)) if has_exact_sections else None
        # Why each non-exact row is there (only computed for the order; cheap enough).
        why = np.zeros(len(sub), dtype=np.int8)
        sk_far = (band == 2) & (fd >= 4) & (skill_hits > 0)
        reasons = [
            ("level", mid_guess),
            ("fresh", ~fresh_ok), ("pay", ~pay_ok), ("agency", agency), ("org", ~org_ok), ("mode", ~mode_ok), ("shift_other" if sec["_src"]["shift"] == "profile" else "shift", ~shift_ok),
            ("level", ~kind_ok),
            ("place_far", pd == 5), ("place_region", pd == 4), ("place_near", pd == 3),
            ("place_unknown", (pd == 2) & ix.scope_table(("unspecified", "multiple"), null_as="unspecified")[ix.scope[sub]]),
            ("place_country", pd == 2), ("place_profile", pd == 1),
            ("field_far", fd >= 4), ("field_adjacent", fd == 3), ("field_root", fd == 2),
            ("field_profile", fd == 1), ("field_skills", sk_far),
        ]
        loose_row = ~exact
        for name, mk in reasons:          # later entries win: field before place before chips
            np.putmask(why, mk & loose_row, WHY_CODE[name])
        r.why = why[order]
        # Facets: how many exact matches each pane option would give, other sections as they are.
        r.facets, r.option_totals = self.facets(ix, p, req, sub, sec, {
            "field": field_ok, "place": place_ok, "level": kind_ok, "mode": mode_ok, "shift": shift_ok,
            "org": org_ok, "pay": pay_ok, "fresh": fresh_ok}, tier, cat)
        r.ms = round((time.perf_counter() - t0) * 1000, 1)
        if key is not None:
            size = sum(getattr(r, a).nbytes for a in ("order", "exact", "band", "rank", "tier", "skill_hits", "why"))
            with self._lru_lock:
                self._lru[key] = (r, size)
                self._lru_bytes += size
                # Bounded by bytes, not entries: one widest feed is ~6 MB, a typical one under 1.
                while self._lru and (self._lru_bytes > self.cache_bytes or len(self._lru) > 256):
                    _, (_, old) = self._lru.popitem(last=False)
                    self._lru_bytes -= old
        return r

    def facets(self, ix, p, req, sub, sec, oks, tier, cat):
        """{section: {option: exact count if this option were picked}} and the eligible count
        per option (so the pane can drop chips with almost nothing behind them)."""
        out, totals = {}, {}
        base0 = tier == 0

        def rest(skip):
            m = base0.copy()
            for k, v in oks.items():
                if k != skip:
                    m &= v
            return m
        opts = req.get("facet_options") or {}
        # Field
        paths = [x for x in opts.get("categories", []) if x in taxonomy.CATEGORY_INDEX]
        if paths:
            rm = rest("field")
            out["categories"], totals["categories"] = {}, {}
            ncat = len(ix.v_cat.values) + 1
            b_all = np.bincount(cat, minlength=ncat)
            b_rest = np.bincount(cat[rm], minlength=ncat)
            for path in paths:
                t = ix.cat_table([path])[:ncat]
                out["categories"][path] = int(b_rest[t].sum())
                totals["categories"][path] = int(b_all[t].sum())
        # Place
        cities = opts.get("cities", [])
        places = opts.get("places", [])
        if cities or places:
            # The count on a place chip is what clicking it gives: rows in that place, plus remote
            # roles open there (no country named, or that country among theirs), unless the
            # work-mode answer is "office".
            rm = rest("place")
            out["cities"], out["places"], totals["cities"], totals["places"] = {}, {}, {}, {}
            nloc = len(ix.v_loc.values) + 1
            loc = ix.loc[sub]
            allow_remote = sec["mode"] != ["office"]
            is_remote = ((ix.scope[sub] == ix.v_scope.codes.get("remote", -9))
                         | (ix.arr[sub] == ix.v_arr.codes.get("remote", -9)))
            no_country = (ix.scopes_ptr[sub + 1] - ix.scopes_ptr[sub]) == 0

            def remote_in(sc):
                if not allow_remote:
                    return np.zeros(len(sub), dtype=bool)
                if not sc:
                    return is_remote & no_country
                st = ix.scope_table([sc])
                return is_remote & (no_country | st[ix.scope[sub]] | _csr_any_sub(ix, sub, st))

            by_scope = {}
            for c in cities[:200]:
                by_scope.setdefault(_city_scope(c), []).append(c)
            for sc, cs in by_scope.items():
                if sc:
                    st = ix.scope_table([sc, "unspecified", "multiple"])
                    ok = st[ix.scope[sub]] | _csr_any_sub(ix, sub, ix.scope_table([sc]))
                else:
                    ok = np.ones(len(sub), dtype=bool)
                rem = remote_in(sc)
                b_all = np.bincount(loc[ok & ~rem], minlength=nloc)
                b_rest = np.bincount(loc[ok & rm & ~rem], minlength=nloc)
                n_rem_all, n_rem_rest = int(np.count_nonzero(rem)), int(np.count_nonzero(rem & rm))
                for c in cs:
                    t = ix.loc_city_table([c], self.city_variants)[:nloc]
                    out["cities"][c] = int(b_rest[t].sum()) + n_rem_rest
                    totals["cities"][c] = int(b_all[t].sum()) + n_rem_all
            for sc in places[:80]:
                st = ix.scope_table([sc])
                sh = (st[ix.scope[sub]] | _csr_any_sub(ix, sub, st)) | remote_in(sc)
                out["places"][sc] = int(np.count_nonzero(rm & sh))
                totals["places"][sc] = int(np.count_nonzero(sh))
        # Level and hours
        levels, hours = sec["kind"]
        rsub = sub[rest("level")]
        lv_opts = {"internship": ["internship"], "new_grad": ["new_grad"],
                   "experienced": ["junior", "mid", "senior", "lead_exec", "founding_engineer"]}
        out["levels"], totals["levels"] = {}, {}
        nrt = len(ix.v_rt.values) + 1
        b_rt = np.bincount(ix.rt[sub], minlength=nrt)
        for k, want in lv_opts.items():
            km = self.kind_mask(ix, rsub, want, hours if k != "internship" else [])
            out["levels"][k] = int(np.count_nonzero(km)) if km is not None else 0
            t = ix.v_rt.mask(want)[:nrt]
            if "internship" in want:
                t[ix.v_rt.codes[NULL]] = True
            totals["levels"][k] = int(b_rt[t].sum())
        out["hours"], totals["hours"] = {}, {}
        nemp = len(ix.v_emp.values) + 1
        b_emp = np.bincount(ix.emp[sub], minlength=nemp)
        for k in ("full_time", "part_time", "permanent", "contract", "freelance"):
            km = self.kind_mask(ix, rsub, levels, [k])
            out["hours"][k] = int(np.count_nonzero(km)) if km is not None else 0
            # Rows that state this engagement. "Full time" and "permanent" keep every row that
            # does not state the opposite, so their totals are the rest of the set.
            if k in ("full_time", "permanent"):
                ex = ix.v_emp.mask(NOT_FULL_TIME if k == "full_time" else NOT_PERMANENT)[:nemp]
                totals["hours"][k] = int(b_emp[~ex].sum())
            else:
                totals["hours"][k] = int(b_emp[ix.v_emp.mask(taxonomy.employment_type_values([k]))[:nemp]].sum())
        # Work mode / company
        rm = rest("mode")
        remote_row = ((ix.arr[sub] == ix.v_arr.codes.get("remote", -9))
                      | (ix.scope[sub] == ix.v_scope.codes.get("remote", -9)))
        out["modes"] = {"remote": int(np.count_nonzero(rm & remote_row)), "office": int(np.count_nonzero(rm & ~remote_row))}
        totals["modes"] = {"remote": int(np.count_nonzero(remote_row)), "office": int(np.count_nonzero(~remote_row))}
        rm, sh = rest("shift"), ix.shift[sub]
        out["shifts"] = {k: int(np.count_nonzero(rm & ((sh & b) != 0))) for k, b in shift_tags.BITS.items()}
        totals["shifts"] = {k: int(np.count_nonzero(sh & b)) for k, b in shift_tags.BITS.items()}
        rm = rest("org")
        out["org"], totals["org"] = {}, {}
        for k in ("startup", "mnc"):
            hit = ix.org[sub] == ix.v_org.codes.get(k, -9)
            out["org"][k] = int(np.count_nonzero(rm & hit))
            totals["org"][k] = int(np.count_nonzero(hit))
        return out, totals


def _csr_any_sub(ix, sub, table):
    """Per row of `sub`: does its location_scopes array hit `table`? The full-index answer is
    computed once per table (tables come from FeedIndex.scope_table's cache, so the same object
    recurs) and indexed by `sub` after that."""
    if not len(ix.scopes_codes):
        return np.zeros(len(sub), dtype=bool)
    return _scopes_any_full(ix, table)[sub]


def _scopes_any_full(ix, table):
    """Full-index "location_scopes overlaps `table`", memoised by table identity (the tables
    themselves come from FeedIndex.scope_table's cache, so the same object recurs)."""
    key = ("scopes_any", id(table))
    full = ix._cached(key, lambda: (table, _csr_any(ix.scopes_ptr, ix.scopes_codes, table)))
    if full[0] is not table:          # an id reused after eviction: recompute
        full = (table, _csr_any(ix.scopes_ptr, ix.scopes_codes, table))
    return full[1]


_CITY_SCOPE_MEMO: dict = {}
_CITY_VARIANTS_FALLBACK: dict = {}


def _city_variants():
    """city spelling -> every spelling of it (dashboard._CITY_VARIANTS, built the same way)."""
    if not _CITY_VARIANTS_FALLBACK:
        out = {}
        for canonical, variants in (getattr(taxonomy, "CITY_ALIASES", {}) or {}).items():
            group = sorted({str(canonical).lower(), *(str(v).lower() for v in variants)})
            for v in group:
                out.setdefault(v, set()).update(group)
        _CITY_VARIANTS_FALLBACK.update({k: sorted(v) for k, v in out.items()})
    return _CITY_VARIANTS_FALLBACK


def _city_scope(city):
    """The country a picked city is in (dashboard._city_scope's rules), memoised."""
    key = str(city).strip().lower()
    if key in _CITY_SCOPE_MEMO:
        return _CITY_SCOPE_MEMO[key]
    hit = None
    for v in [key] + _city_variants().get(key, []):
        if v in taxonomy.CITY_TO_SCOPE:
            hit = taxonomy.CITY_TO_SCOPE[v]
            break
    if hit is None:
        import sector_adapters
        w = sector_adapters.world_city(key)
        hit = w[0] if w else None
    _CITY_SCOPE_MEMO[key] = hit
    return hit


# --- the live index ------------------------------------------------------------------------

def _release_writable(pool, conn):
    """Return a connection to the pool writable. set_session refuses to run inside an open
    (or aborted) transaction, so a failed build used to leave the flag on and hand a read-only
    connection to the next request: "cannot execute INSERT in a read-only transaction" on
    /api/user/onboarding (Sentry PYTHON-S). Roll back first; if the reset still fails, close
    the connection rather than pool a poisoned one."""
    bad = False
    try:
        conn.rollback()
        conn.set_session(readonly="DEFAULT")       # not False: a replica refuses "read write"
    except Exception:
        bad = True
    try:
        pool.putconn(conn, close=bad)
    except Exception:
        pass


def _rss_mb() -> int:
    """This process's resident memory in MB, or 0 where /proc is not there."""
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") >> 20
    except (OSError, ValueError, IndexError, AttributeError):
        return 0


def release_memory(collect: bool = False) -> None:
    """Give memory freed by a build or a delta back to the system. glibc and pyarrow keep it, so each
    full build started from a higher floor: at 810,000 rows the process sat at 1.3 GB instead of
    0.7, with peaks of 1.6 GB before any traffic, and production's worker was killed for memory
    during a build three times in the day after 1.9.0. Never raises."""
    try:
        if collect:
            gc.collect()
        import pyarrow as pa
        pa.default_memory_pool().release_unused()
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception as e:
        log.debug("[feed_index] could not release memory: %s", e)


class LiveIndex:
    """Owns the current FeedIndex: a full rebuild at start and every FULL_S, the rows added
    since every DELTA_S, and a deactivation sync with each delta. Readers take `.current`
    (an immutable snapshot) and never wait on a refresh."""

    def __init__(self, pool, parse_posted, full_s: float = 1800, delta_s: float = 60, on_build=None,
                 on_delta=None, snapshot_path: str = None, snapshot_max_age_s: float = 6 * 3600,
                 version=None, on_change=None, fetch=None):
        self.pool, self.parse_posted = pool, parse_posted
        # A copy of the last full build on disk, so a restart (every deploy) serves the feed
        # in seconds instead of rebuilding for 5-10 minutes. See save_snapshot.
        self.snapshot_path = snapshot_path
        self.snapshot_max_age_s = snapshot_max_age_s
        # Called with each new full snapshot / delta snapshot, off the request path, before it
        # goes live (cache warming).
        self.on_build = on_build
        self.on_delta = on_delta
        # version(): a number that moves when a role opens or closes (jobs_change_seq). While it stands still a
        # refresh is one tiny query. on_change(ix, rows) hears which rows a refresh added or closed. fetch(path)
        # brings a newer snapshot from storage when the build runs on another machine (blobs.py).
        self.version, self.on_change, self.fetch = version, on_change, fetch
        self._version, self._settled, self._skipped = None, False, 0
        self.full_s, self.delta_s = full_s, delta_s
        self.current: FeedIndex | None = None
        self.last_error = ""
        self.stats = {}
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="feed-index", daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()

    def ready(self) -> bool:
        return self.current is not None

    def _conn(self):
        return self.pool.getconn()

    def rebuild(self):
        t0 = time.time()
        conn = self._conn()
        try:
            conn.set_session(readonly=True)
            ix = FeedIndex.load_fast(conn, self.parse_posted)
            conn.rollback()
        finally:
            _release_writable(self.pool, conn)
        if self.on_build:
            try:
                self.on_build(ix)          # warm before readers see it: no cold first click
            except Exception as e:
                log.warning("[feed_index] warm-up failed: %s", e)
        self.current = ix
        self.stats.update(full_s=round(time.time() - t0, 1), rows=ix.n, at=time.time())
        peak = _rss_mb()
        self.save_snapshot(ix)
        release_memory(collect=True)
        log.info("[feed_index] full build: %d rows in %.1fs, memory %d MB, %d MB after release",
                 ix.n, time.time() - t0, peak, _rss_mb())

    # ---- the on-disk copy -------------------------------------------------------------------
    # Measured on 2026-12-10: every dashboard restart (each deploy; 15 that day) left the feed
    # without its index for 400-650 s while a full build ran. Every feed request in that window
    # went to the SQL feed, which could not keep up: /api/jobs answered 503 "Busy" or 409, and
    # people saw "Couldn't load jobs". The full build also loads Postgres with a COPY of every
    # active row. A copy of the last full build is written after each one and read back at
    # start. Its code-version key is the hash of this file, so a change to how the index is
    # built never loads an old layout. The file is written by this process into the app's own
    # directory, so loading it trusts nothing the code does not already trust.
    # The warm tables travel with it (since 2026-12-30): city lists, categories, search columns. Making them takes 40 s of small
    # searches, and in a web server busy with crawlers each one queues for the interpreter: it had not finished after 3 minutes.
    _SNAP_SKIP = ("_cache", "_cache_bytes", "_lock")

    @staticmethod
    def _code_key() -> str:
        src = b""
        for path in (__file__, feed_search.__file__):       # both define what a snapshot holds
            try:
                with open(path, "rb") as f:
                    src += f.read()
            except OSError:
                pass
        return hashlib.sha1(src + np.__version__.encode()).hexdigest()

    def save_snapshot(self, ix: "FeedIndex"):
        if not self.snapshot_path:
            return
        t0 = time.time()
        tmp = f"{self.snapshot_path}.{os.getpid()}.tmp"
        try:
            os.makedirs(os.path.dirname(self.snapshot_path) or ".", exist_ok=True)
            state = {k: dict(v) if isinstance(v, dict) else v for k, v in list(ix.__dict__.items()) if k not in self._SNAP_SKIP}
            with ix._lock:                      # requests may be adding to it
                tables = list(ix._cache.items())
            with open(tmp, "wb") as f:
                pickle.dump({"key": self._code_key(), "built_at": ix.built_at, "state": state, "tables": tables}, f,
                            protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, self.snapshot_path)
            with open(tmp, "w") as f:           # what it is, to be read without loading it
                json.dump({"key": self._code_key(), "built_at": ix.built_at, "rows": ix.n}, f)
            os.replace(tmp, self.snapshot_path + ".json")
            log.info("[feed_index] snapshot saved: %d rows in %.1fs", ix.n, time.time() - t0)
        except Exception as e:
            log.warning("[feed_index] snapshot save failed: %s", e)
            try:
                os.remove(tmp)
            except OSError:
                pass

    def load_snapshot(self) -> "FeedIndex | None":
        """The last full build from disk, or None when there is none, it is older than
        snapshot_max_age_s, or it was written by a different version of this file."""
        if not self.snapshot_path or not os.path.exists(self.snapshot_path):
            return None
        t0 = time.time()
        try:
            with open(self.snapshot_path, "rb") as f:
                payload = pickle.load(f)
            if payload.get("key") != self._code_key():
                log.info("[feed_index] snapshot skipped: written by other code")
                return None
            age = time.time() - float(payload.get("built_at") or 0)
            if age > self.snapshot_max_age_s:
                log.info("[feed_index] snapshot skipped: %.0f s old", age)
                return None
            ix = FeedIndex.__new__(FeedIndex)
            ix.__dict__.update(payload["state"])
            ix._cache, ix._lock = OrderedDict(payload.get("tables") or ()), threading.Lock()
            ix._cache_bytes = sum(map(_nbytes, ix._cache.values()))
            log.info("[feed_index] snapshot loaded: %d rows, %.0f s old, in %.1fs", ix.n, age,
                     time.time() - t0)
            return ix
        except Exception as e:
            log.warning("[feed_index] snapshot load failed: %s", e)
            return None

    def adopt(self) -> bool:
        """Take over a snapshot newer than ours, built outside this process (build_index.py), so the server never holds
        a build: that needed 0.7 GB more at its peak and got the web worker killed. The old index serves until the new
        one is warm."""
        if not self.snapshot_path or self.current is None:
            return False
        try:
            if self.fetch:
                self.fetch(self.snapshot_path, self._code_key())
            with open(self.snapshot_path + ".json") as f:
                info = json.load(f)
        except (OSError, ValueError):
            return False
        if info.get("key") != self._code_key() or float(info.get("built_at") or 0) <= self.current.built_at:
            return False
        self.refresh()          # so on_change hears of what the new snapshot already holds
        t0, ix = time.time(), self.load_snapshot()
        if ix is None or ix.built_at <= self.current.built_at:
            return False
        if self.on_build:
            try:
                self.on_build(ix)
            except Exception as e:
                log.warning("[feed_index] warm-up failed: %s", e)
        self.current, self._version = ix, None      # None: whatever happened since it was built comes with the next delta
        self.delta()
        release_memory(collect=True)
        log.info("[feed_index] took over a snapshot of %d rows in %.1fs, memory %d MB", ix.n, time.time() - t0, _rss_mb())
        return True

    def refresh(self) -> bool:
        """A delta, unless nothing opened or closed since the last one. The counter moves before its transaction commits, and
        a replica is a moment behind, so after a move it looks once more when the counter stands still; and every sixth time
        whatever the counter says."""
        now = None
        if self.version:
            try:
                now = self.version()
            except Exception as e:
                log.info("[feed_index] could not read the change counter: %s", e)
        same = now is not None and now == self._version
        if same and self._settled and self._skipped < 5:
            self._skipped += 1
            return False
        self.delta()
        self._version, self._settled, self._skipped = now, same, 0
        return True

    def restore(self) -> bool:
        """Serve the on-disk snapshot at once, then bring it up to date with a delta (rows added
        since, deactivations) and warm it. Requests in the meantime get correct answers that
        are a little slower until the caches fill."""
        if self.fetch and self.snapshot_path:       # a machine with an empty disk starts from the stored one
            self.fetch(self.snapshot_path, self._code_key())
        ix = self.load_snapshot()
        if ix is None:
            return False
        self.current = ix
        self.stats.update(rows=ix.n, at=time.time(), restored=True)
        try:
            self.delta()
        except Exception as e:
            log.warning("[feed_index] delta after restore failed: %s", e)
        if self.on_build:
            try:
                self.on_build(self.current)
            except Exception as e:
                log.warning("[feed_index] warm-up after restore failed: %s", e)
        return True

    def delta(self):
        base = self.current
        if base is None:
            return
        t0 = time.time()
        conn = self._conn()
        try:
            conn.set_session(readonly=True)
            ix = FeedIndex.load(conn, self.parse_posted, base=base)
            active = _active_ids(conn)
            conn.rollback()
        finally:
            _release_writable(self.pool, conn)
        dropped = ix.sync_alive(active)
        gone = np.flatnonzero(base.alive & ~ix.alive[:base.n])
        # The suggestion vocabulary holds strings and counts, not codes, so the base's stays
        # valid; rebuilding it every minute held the GIL for a second or more on the edge and
        # stalled requests. It is rebuilt with each full build.
        for k in ("_sv", "_companies", "_city_options"):      # the last two are dashboard._warm_feed_index's
            if k in base.__dict__:
                ix.__dict__[k] = base.__dict__[k]
        # Carry over only what stays valid when the vocabularies grow: the city entries (code
        # lists, bounds-checked when expanded). Every other cached table is a lookup sized to
        # the vocabulary it was built against, and this delta may have appended codes past it
        # (a new category, country, title, skill): carrying those over made every request fail
        # with "index out of bounds" a minute after the first prod build. They rebuild on use.
        grown = {v for v in FeedIndex._VOCABS if ix._vlens.get(v) != base._vlens.get(v)}
        ix.__dict__["_cities"] = dict(base.__dict__.get("_cities", {}))
        for k, v in list(base._cache.items()):
            kind = k[0] if k else None
            vocab = FeedIndex._TABLE_VOCAB.get(kind)
            if vocab and vocab not in grown:
                ix._cached(k, lambda v=v: v)
        # The search columns: extend the base's arrays with the strings this delta added rather
        # than rebuilding ~35 MB every minute. (A new location string reaches the cached city
        # tables at the next full rebuild, within FEED_INDEX_FULL_S.)
        try:
            import pyarrow as pa
            for name, (n_old, arr) in list(base.__dict__.get("_pa", {}).items()):
                vals = getattr(ix, name).values
                if len(vals) > n_old:
                    new = vals[n_old:]
                    if name == "v_company":
                        new = [v.lower() for v in new]
                    arr = pa.concat_arrays([arr, pa.array(new, type=pa.string())])
                ix.__dict__.setdefault("_pa", {})[name] = (len(vals), arr)
            # Search text tables: the old answer for the old strings, the new strings matched
            # now. Without this every search after a delta (each minute) started cold.
            for k, v in list(base._cache.items()):
                if not (k and k[0] == "text"):
                    continue
                _, name, variant = k
                pa_now = ix._pa_values(name)
                n_old, codes = v
                if len(pa_now) > n_old:
                    tail = np.flatnonzero(_text_match_arr(pa_now.slice(n_old), variant)[:len(pa_now) - n_old])
                    codes = np.concatenate((codes, (tail + n_old).astype(np.int32)))
                v = (len(pa_now), codes)
                ix._cached(k, lambda v=v: v)
        except Exception as e:
            log.warning("[feed_index] could not carry search columns over: %s", e)
        if self.on_delta:
            try:
                self.on_delta(ix)          # rebuild row-dependent tables before readers see it
            except Exception as e:
                log.warning("[feed_index] delta warm-up failed: %s", e)
        self.current = ix
        if self.on_change and (len(gone) or ix.n > base.n):
            try:
                self.on_change(ix, np.concatenate((gone, np.arange(base.n, ix.n))))
            except Exception as e:
                log.warning("[feed_index] could not tell the caches what changed: %s", e)
        self.stats.update(delta_s=round(time.time() - t0, 2), added=ix.n - base.n,
                          dropped=dropped, rows=ix.n, at=time.time())
        release_memory()

    def _loop(self):
        last_full = 0.0
        try:
            if self.restore():
                last_full = self.current.built_at
        except Exception as e:
            log.warning("[feed_index] restore failed: %s", e)
        while not self._stop.is_set():
            try:
                if self.current is not None and self.adopt():
                    last_full = self.current.built_at
                elif self.current is None or time.time() - last_full > self.full_s:
                    self.rebuild()
                    last_full = time.time()
                else:
                    self.refresh()
                self.last_error = ""
            except Exception as e:      # never take the dashboard down; the SQL path remains
                self.last_error = f"{type(e).__name__}: {e}"
                log.warning("[feed_index] refresh failed: %s", self.last_error)
            self._stop.wait(self.delta_s if self.current is not None else 30)
