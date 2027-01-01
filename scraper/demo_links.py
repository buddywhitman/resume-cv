"""Read-only links that open the hiring-intelligence workspace without sign-in, for a prospect.

A link carries what it may show (one audience or all of them), the view it opens on (a `#intel/...`
fragment with filters) and, for a prepared demo, workspace settings such as a portfolio. Only the
token's hash is stored.

HOW A DEMO IS KEPT APART FROM CUSTOMERS' WORKSPACES
---------------------------------------------------
They share a server and nothing else (docs/demo-links.md):

- Address and cookie. Everything a demo loads is under /demo/, and its cookie is sent only there. The
  live routes never look at it, and the demo routes never look at a sign-in.
- Routes. GET only, from the short list in dashboard.serve_demo. Anything else is a 404.
- Database. Demo queries run as a role that can read the public job index (READABLE) and has no right
  to any other table: accounts, organisations, saved work, emails. Read-only, with a time limit. If
  the role is missing or can read more than it should, demos are off.
- Capacity. Its own connections, its own single slot for heavy answers, a cap per link. A demo can
  wait; it cannot make a customer wait.
- Answers. A demo may read an answer the live side already computed (they are statistics about public
  postings) and never writes one the live side would serve.

    docker exec job-scraper-dashboard python demo_links.py create --label "Example University" \\
        --audience university --region country:my
    docker exec job-scraper-dashboard python demo_links.py list
    docker exec job-scraper-dashboard python demo_links.py expire 3f2a9c01        # an id from the list, or: all
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time

import organizations as orgs

log = logging.getLogger("job_scraper.demo")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS demo_links (
    token_hash     TEXT PRIMARY KEY,
    label          TEXT NOT NULL,
    audience       TEXT,                       -- NULL: every workspace
    start_hash     TEXT NOT NULL DEFAULT '',
    settings       JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at     TIMESTAMPTZ NOT NULL,
    opened         INTEGER NOT NULL DEFAULT 0,
    last_opened_at TIMESTAMPTZ
);
ALTER TABLE demo_links ADD COLUMN IF NOT EXISTS views JSONB NOT NULL DEFAULT '[]'::jsonb;
"""

COOKIE = "demo_key"
COOKIE_PATH = "/demo"
PAGE = "/demo/workspace"
API = "/demo/api/"
TOKEN_PATH = re.compile(r"/demo/([A-Za-z0-9_-]{20,80})/?")     # longer than any page under /demo
MAX_DAYS = 90
VIEWS_MAX = 80             # answers remembered per link, to have them ready for the next visit
DAILY_REQUESTS = 3000      # per link: a long day of clicking, not a copy of the index

ROLE = "employed_demo"
# What the role may read: the public index and what is derived from it, by name. A table added later
# is not here, so a demo cannot read it. Never add one that holds a person, an account or an organisation.
READABLE = ("jobs", "jobs_now", "board_seen", "job_descriptions", "job_liveness", "target_health", "source_windows", "company_daily",
            "company_entities", "company_events", "company_offices", "panel_versions", "panel_coverage",
            "panel_steps", "market_series_daily", "adopters_cache", "intel_news_cache", "skill_candidates",
            "company_entity_versions", "schema_migrations", "research_ledger", "official_stats")
# Checked before demos are switched on: the role must not be able to read any of these.
NEVER = ("users", "user_preferences", "user_job_applications", "organizations", "organization_members",
         "intel_user_settings", "intel_lists", "edu_programmes", "edu_employers", "campus_cohorts", "campus_seats", "memos",
         "briefs", "api_keys", "resume_corpus", "email_deliveries", "demo_links", "intel_snapshots")
CONNECTIONS = 4
STATEMENT_TIMEOUT_MS = 60_000


class Pool:
    """A few connections that are the demo role from the first byte. Waits when all are out."""

    def __init__(self, dsn, **kw):
        from psycopg2 import pool
        self._free = threading.BoundedSemaphore(CONNECTIONS)
        self._pool = pool.ThreadedConnectionPool(
            0, CONNECTIONS, dsn, options=f"-c role={ROLE} -c default_transaction_read_only=on "
                                         f"-c statement_timeout={STATEMENT_TIMEOUT_MS}", **kw)

    def getconn(self):
        if not self._free.acquire(timeout=25):
            raise TimeoutError("every demo connection is busy")
        try:
            return self._pool.getconn()
        except BaseException:
            self._free.release()
            raise

    def putconn(self, conn):
        try:
            if not conn.closed:
                conn.rollback()
            self._pool.putconn(conn, close=bool(conn.closed))
        finally:
            self._free.release()


_pool = None


def start(admin_conn, dsn, **kw):
    """Make the role, give it READABLE, check it has nothing else, and open its pool. None (demos off)
    when any of that fails. Runs at every start: cheap, and a table created since gets its grant."""
    global _pool
    try:
        with admin_conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,))
            if not cur.fetchone():
                cur.execute(f"CREATE ROLE {ROLE} NOLOGIN NOINHERIT")
            cur.execute("SELECT pg_has_role(current_user, %s, 'MEMBER')", (ROLE,))
            if not cur.fetchone()[0]:
                cur.execute(f"GRANT {ROLE} TO CURRENT_USER")
            cur.execute(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
            for table in READABLE:
                cur.execute("SELECT to_regclass(%s) IS NOT NULL AND NOT has_table_privilege(%s, to_regclass(%s), 'SELECT')",
                            (table, ROLE, table))
                if cur.fetchone()[0]:
                    cur.execute(f"GRANT SELECT ON {table} TO {ROLE}")
            cur.execute("""SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                           WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm')
                             AND NOT c.relname = ANY(%s)
                             AND has_any_column_privilege(%s, c.oid, 'SELECT, INSERT, UPDATE')
                             AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype = 'e')""",
                        (list(READABLE), ROLE))
            extra = [r[0] for r in cur.fetchall()]
        if extra:
            raise PermissionError(f"the demo role can reach {', '.join(sorted(extra)[:5])}")
        admin_conn.commit()
        made = Pool(dsn, **kw)
        conn = made.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT current_user, current_setting('transaction_read_only')")
                if cur.fetchone() != (ROLE, "on"):
                    raise PermissionError("the demo connection is not the read-only demo role")
        finally:
            made.putconn(conn)
        _pool = made
    except Exception as e:
        admin_conn.rollback()
        _pool = None
        log.error("demo links are off: %s", e)
    return _pool


def pool():
    return _pool


def enabled() -> bool:
    return _pool is not None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create(conn, label: str, audience: str | None = None, start_hash: str = "", settings: dict | None = None,
           days: int = 30) -> str:
    """Store a link and return its token (shown once)."""
    audience = None if audience in (None, "", "all") else audience
    if audience and audience not in orgs.AUDIENCE_PERSONA:
        raise ValueError(f"audience must be one of {', '.join(orgs.AUDIENCE_PERSONA)} or all.")
    if start_hash and not start_hash.startswith("#intel/"):
        raise ValueError("The start view must begin with #intel/.")
    if not label.strip():
        raise ValueError("A label is required: the page shows who it was prepared for.")
    token = secrets.token_urlsafe(24)
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cur.execute("INSERT INTO demo_links (token_hash, label, audience, start_hash, settings, expires_at) "
                    "VALUES (%s, %s, %s, %s, %s, NOW() + make_interval(days => %s))",
                    (_hash(token), label.strip()[:120], audience, start_hash[:2000], json.dumps(settings or {}),
                     max(1, min(int(days), MAX_DAYS))))
    conn.commit()
    return token


HOME = {"university": "edu_home", "government": "gov_home", "private_markets": "vc_home", "public_markets": "brief"}


def start_for(audience: str | None, region: str = "") -> str:
    """The `#intel/...` view a link opens on: its audience's first tab, in a region when that tab has
    one. `region` is what the region picker writes (country:my, state:in-ka, city:bengaluru); a bare
    word is a country. A place we cannot read is an error here, not an empty page for the prospect."""
    tab = HOME.get(audience or "")
    region = (region or "").strip()
    if not region:
        return f"#intel/{tab}" if tab else ""
    if audience not in ("university", "government"):
        raise ValueError("Only university and government links open on a region.")
    import urllib.parse

    import labour_market
    places = labour_market._region_list([r if ":" in r else "country:" + r for r in (x.strip() for x in region.split(",")) if r])
    # "|" between places, as the page writes them itself (iaHashWrite): with commas it read several towns as one.
    return f"#intel/{tab}?f.region=" + urllib.parse.quote("|".join(f"{k}:{v}" for k, v in places), safe="")


_BULLET = re.compile(r"^\W*(?:\d{1,3}[.)]\s+)?\W*")
_NOT_A_NAME = {"inc", "ltd", "llc", "llp", "limited", "pvt ltd", "private limited", "corp", "co", "gmbh", "plc", "company",
               "companies", "name", "portfolio", "portfolio companies"}


def company_lines(text: str, most: int = 200) -> list:
    """What could be a company name in a prospect's document: short pieces of a line that begin with a capital or a
    digit. The caller keeps those that are employers we know, and a person reads the list before a link is made."""
    out = {}
    for piece in re.split(r"[\n\r\t,;|\u2022]+", text or ""):
        name = _BULLET.sub("", piece).strip(" .:-\u2013\u2014\"'()")
        if (2 <= len(name) <= 60 and len(name.split()) <= 6 and (name[0].isupper() or name[0].isdigit())
                and re.search(r"[^\W\d_]", name) and name.lower().replace(".", "") not in _NOT_A_NAME):
            out.setdefault(name.lower(), name)
            if len(out) >= most:
                break
    return list(out.values())


def programmes_from(parsed: dict, filename: str) -> list:
    """The programmes syllabus_parser read from a prospect's document, as the workspace saves them (the same record the
    university workspace makes when someone confirms an upload there)."""
    import intel
    import programmes as catalogue
    recs = []
    for p in parsed.get("programmes") or []:
        best = (p.get("match") or [{}])[0]
        known = catalogue.get(best["id"]) if best.get("id") and (best.get("score") or 0) >= 3 else None
        skills = [x["skill"] for x in p.get("skills") or []]
        recs.append({"id": f"{p['name']}-{p.get('level') or ''}", "name": p["name"], "source": "document", "level": p.get("level"),
                     "degree": p.get("degree"), "specialisation": p.get("specialisation"), "years": p.get("years"),
                     "catalogue_id": known["id"] if known else None, "document": filename, "skills": skills, "topics": p.get("topics") or [],
                     "functions": (known or p).get("functions") or [], "categories": (known or {}).get("categories") or [],
                     "courses": [dict(c, skills=[k for k in c.get("skills") or [] if k in skills]) for c in p.get("courses") or []]})
    return intel.clean_edu_programmes(recs)


def settings_from(audience: str, companies: str = "", programmes=None) -> dict | None:
    """The workspace settings a prepared link carries."""
    import intel
    names = [n.strip()[:120] for n in (companies or "").splitlines() if n.strip()][:200]
    if names and audience != "private_markets":
        raise ValueError("Only a private markets link opens on a list of companies.")
    if programmes and audience != "university":
        raise ValueError("Only a university link opens on programmes.")
    if names:
        return {"persona_prefs": {"vc": {"portfolio": names}}}
    if programmes:
        if not isinstance(programmes, list):
            raise ValueError("programmes must be a list.")
        return {"edu_programmes": intel.clean_edu_programmes(programmes)}
    return None


def listing(conn) -> list:
    """The links that still open, newest first. Never the token: only its hash is stored."""
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cur.execute("SELECT left(token_hash, 12), label, audience, start_hash, created_at::date, expires_at::date, opened, "
                    "last_opened_at FROM demo_links WHERE expires_at > NOW() ORDER BY created_at DESC LIMIT 200")
        rows = cur.fetchall()
    conn.commit()
    return [{"id": r[0], "label": r[1], "audience": r[2] or "all", "start": r[3], "created": r[4].isoformat(),
             "expires": r[5].isoformat(), "opened": r[6], "last_opened": r[7].isoformat(timespec="minutes") if r[7] else None}
            for r in rows]


def expire(conn, link_id: str) -> int:
    """End the link whose id starts with `link_id` (or `all`), at once. Returns how many ended."""
    if link_id != "all" and not re.fullmatch(r"[0-9a-f]{8,64}", link_id or ""):
        raise ValueError("Give the link's id from the list, or all.")
    with conn.cursor() as cur:
        cur.execute("UPDATE demo_links SET expires_at = NOW() WHERE expires_at > NOW() AND (%s = 'all' OR token_hash LIKE %s)",
                    (link_id, link_id + "%"))
        n = cur.rowcount
    conn.commit()
    with _known_lock:
        _known.clear()
    return n


_known: dict = {}            # token hash -> (link, read at): one indexed read a minute per link, not per card
_known_lock = threading.Lock()
KNOWN_S = 60


def lookup(conn, token: str, opening: bool = False) -> dict | None:
    """The live link for this token, or None. `opening` counts a visit."""
    if not enabled() or not token or len(token) > 200:
        return None
    key = _hash(token)
    if not opening:
        with _known_lock:
            hit = _known.get(key)
        if hit and time.time() - hit[1] < KNOWN_S:
            return hit[0]
    fields = "label, audience, start_hash, settings, token_hash, views"
    sql = (f"UPDATE demo_links SET opened = opened + 1, last_opened_at = NOW() "
           f"WHERE token_hash = %s AND expires_at > NOW() RETURNING {fields}" if opening else
           f"SELECT {fields} FROM demo_links WHERE token_hash = %s AND expires_at > NOW()")
    try:
        with conn.cursor() as cur:
            cur.execute(sql, (key,))
            row = cur.fetchone()
        conn.commit()
    except Exception:
        conn.rollback()
        return None
    link = None
    if row:
        link = {"label": row[0], "audience": row[1], "start_hash": row[2], "settings": row[3] or {}, "id": row[4][:16],
                "views": {v for v in (row[5] or []) if isinstance(v, str)}}
        with _known_lock:
            if len(_known) > 500:
                _known.clear()
            _known[key] = (link, time.time())
    return link


def entitlements(link: dict) -> dict:
    """The seat a demo visitor gets: a viewer of the link's audience (or of all), whole history."""
    return {"demo": link, "audience": link["audience"], "all_audiences": not link["audience"], "seat": True,
            "seat_role": "viewer", "intel_history_days": None}


def remember(conn, link: dict, raw: str) -> None:
    """Note an answer this link's pages ask for, so that the daily pass has it ready."""
    if raw in link["views"] or len(link["views"]) >= VIEWS_MAX or len(raw) > 600:
        return
    link["views"].add(raw)
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE demo_links SET views = views || to_jsonb(%s::text) "
                        "WHERE left(token_hash, 16) = %s AND NOT views ? %s AND jsonb_array_length(views) < %s",
                        (raw, link["id"], raw, VIEWS_MAX))
        conn.commit()
    except Exception as e:
        conn.rollback()
        log.warning("demo view not remembered: %s", e)


def views(conn) -> list:
    """The answers every live link has asked for, most used links first, without repeats."""
    with conn.cursor() as cur:
        cur.execute("SELECT views FROM demo_links WHERE expires_at > NOW() ORDER BY opened DESC LIMIT 60")
        rows = cur.fetchall()
    conn.commit()
    return list(dict.fromkeys(v for (vs,) in rows for v in (vs or []) if isinstance(v, str)))


_used: dict = {}             # (link id, day) -> requests
_used_lock = threading.Lock()


def spend(link_id: str) -> bool:
    """Count one request against the link's day. False: it has had enough."""
    key = (link_id, int(time.time() // 86400))
    with _used_lock:
        for old in [k for k in _used if k[1] != key[1]]:
            del _used[old]
        _used[key] = _used.get(key, 0) + 1
        return _used[key] <= DAILY_REQUESTS


# Runs before anything else on the demo page. The visitor may be a customer who is signed in here:
# the page keeps its browser storage under its own names, sends its requests to /demo/api/, and what
# it reads from the public API goes without cookies.
HEAD_JS = """<script>(function(){
var P="demo:";function wrap(s){return{getItem:function(k){return s.getItem(P+k)},setItem:function(k,v){s.setItem(P+k,v)},
removeItem:function(k){s.removeItem(P+k)},key:function(i){return this._k()[i]||null},
_k:function(){return Object.keys(s).filter(function(k){return k.indexOf(P)===0}).map(function(k){return k.slice(P.length)})},
clear:function(){this._k().forEach(function(k){s.removeItem(P+k)})},get length(){return this._k().length}}}
["localStorage","sessionStorage"].forEach(function(n){try{var s=window[n];Object.defineProperty(window,n,{value:wrap(s),configurable:true})}catch(e){}});
var f=window.fetch,own=/^\\/api\\/(intel|edu|help)(\\/|\\?|$)/;
window.fetch=function(u,o){if(typeof u==="string"&&u.indexOf("/api/")===0){if(own.test(u))u="/demo"+u;else o=Object.assign({},o,{credentials:"omit"})}
return f.call(window,u,o)};
if(navigator.sendBeacon){var b=navigator.sendBeacon.bind(navigator);navigator.sendBeacon=function(u,d){return String(u).indexOf("/api/")===0?true:b(u,d)}}
window.GUAQ_DEMO=true})()</script>"""


def page(html: str) -> str:
    """The workspace shell as a demo page: isolated before its first script, without the sign-in library."""
    html = re.sub(r"<script\b[^>]*/npm/@clerk/[^>]*></script>", "", html)
    html = html.replace("<head>", '<head>\n<meta name="robots" content="noindex, nofollow">\n' + HEAD_JS, 1)
    return html


def main(argv=None) -> int:
    """Make, list and end links. The token is shown once: only its hash is stored."""
    import argparse

    import psycopg2
    ap = argparse.ArgumentParser(description=main.__doc__)
    does = ap.add_subparsers(dest="do", required=True)
    c = does.add_parser("create")
    c.add_argument("--label", required=True, help="who it is for: shown on the page")
    c.add_argument("--audience", default="all", help=f"{', '.join(orgs.AUDIENCE_PERSONA)} or all")
    c.add_argument("--region", default="", help="where a university or government link opens: country:my, state:in-ka, city:bengaluru")
    c.add_argument("--start", default="", help="any other view, as #intel/... from the workspace's address")
    c.add_argument("--settings", default="{}", help="workspace settings as JSON, e.g. a portfolio")
    c.add_argument("--days", type=int, default=30)
    does.add_parser("list")
    does.add_parser("expire").add_argument("id", help="the first characters of an id, or all")
    a = ap.parse_args(argv)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        if a.do == "create":
            token = create(conn, a.label, a.audience, a.start or start_for(a.audience, a.region), json.loads(a.settings), a.days)
            print(f"{(os.getenv('PUBLIC_BASE_URL') or 'https://jobs.guaqai.me').rstrip('/')}/demo/{token}")
            return 0
        if a.do == "list":
            for r in listing(conn):
                print("  ".join(str(r[k]) for k in ("id", "label", "audience", "expires", "opened", "last_opened")))
        else:
            print(f"ended {expire(conn, a.id)}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
