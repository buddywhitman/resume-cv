"""Roles and boards an operator adds by hand from the ops console (#99, docs/ingestion.md "By hand").

Three inputs. A list of links: a board we can read is checked live and written to targets.json, an employer's own
site goes to the coverage queue (coverage_worker.py). A pasted job description and a Google Form: read into fields by
rules, shown for correction, then stored through the same gate as a scraped posting (scraper.JobPosting).

Every addition belongs to a batch in manual_ingest_audit, so one click takes it back. What a role came from is in
manual_roles, not in `jobs`: a few rows a week do not earn four columns on the widest, busiest table.

`scraper` configures logging, Axiom and Sentry when imported, so the web process never imports it: `run()` starts this
file as a child process that reads one JSON request on stdin and prints one JSON answer.

    echo '{"text": "..."}' | python manual_ingest.py read_role
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGET_ID = "manual"
MAX_LINKS = 10              # per request: the console sends a long list in slices, which is also its progress bar
MAX_TEXT = 40_000
SOURCES = {"text": "manual_paste", "form": "google_form"}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS manual_ingest_audit (
    batch_id         UUID PRIMARY KEY,
    admin_id         TEXT NOT NULL,
    source_type      TEXT NOT NULL,          -- boards | manual_paste | google_form
    input_summary    TEXT NOT NULL,
    total_candidates INTEGER NOT NULL DEFAULT 0,
    roles_indexed    INTEGER NOT NULL DEFAULT 0,
    targets_added    INTEGER NOT NULL DEFAULT 0,
    target_ids       TEXT[] NOT NULL DEFAULT '{}',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reverted_at      TIMESTAMPTZ,
    reverted_by      TEXT
);
CREATE INDEX IF NOT EXISTS idx_manual_ingest_audit_created ON manual_ingest_audit (created_at DESC);
CREATE TABLE IF NOT EXISTS manual_roles (
    job_id     BIGINT PRIMARY KEY,
    batch_id   UUID NOT NULL,
    source     TEXT NOT NULL,                -- manual_paste | google_form
    admin_id   TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_manual_roles_batch ON manual_roles (batch_id);
"""


class Refused(ValueError):
    """Something the operator can act on; its text is shown to them."""


# --- links -------------------------------------------------------------------------------------
_URL_RE = re.compile(r"https?://[^\s\"'<>,;|)\]]+", re.I)
_FORM_RE = re.compile(r"^https?://(?:forms\.gle/|docs\.google\.com/forms/)", re.I)
# A link that is someone else's page about the employer. `acme.com` in a sheet is the employer's own.
_NOT_EMPLOYER_RE = re.compile(
    r"(?:^|\.)(?:linkedin|indeed|glassdoor|naukri|instahyre|foundit|monster|shine|internshala|unstop|wellfound|angel|ziprecruiter"
    r"|facebook|instagram|twitter|x|t|youtube|whatsapp|telegram|medium|reddit|google|bit|lnkd|tinyurl)\.[a-z.]{2,6}$", re.I)


def links_in(text: str) -> list:
    """Every distinct link in a pasted list, sheet or CSV, in order."""
    return list(dict.fromkeys(u.rstrip(".") for u in _URL_RE.findall(text or "")))


def classify(url: str) -> dict:
    """{kind: board | form | site | invalid, method, found, vendor}. Reads nothing."""
    import niche_ats
    from discover_targets import ATS, WORKDAY_RE
    from repair_targets import board_key
    url = (url or "").strip()
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if not url.lower().startswith(("http://", "https://")) or "." not in host:
        return {"kind": "invalid", "why": "Not a web link"}
    if _FORM_RE.match(url):
        return {"kind": "form"}
    m = WORKDAY_RE.search(url)
    if m and m.group(3).lower() != "wday":
        return {"kind": "board", "vendor": "workday", "method": "workday_api", "found": [m.group(1).lower(), m.group(2).lower(), m.group(3)]}
    for method, spec in ATS.items():
        m = re.search(spec["pattern"], url)         # keeps the slug's own case; board_key lowers it
        if m and m.group(1).lower() != "embed":
            return {"kind": "board", "vendor": method[:-4], "method": method, "found": m.group(1)}
    k = board_key(url)
    if k and k[0] in ATS:
        return {"kind": "board", "vendor": k[0][:-4], "method": k[0], "found": k[1]}
    d = niche_ats.detect_vendor(url)
    if d:
        return {"kind": "board", "vendor": d[0], "method": "niche_ats", "found": list(d)}
    if _NOT_EMPLOYER_RE.search(host):
        return {"kind": "invalid", "why": "A job site or social page, not the employer's own board"}
    return {"kind": "site"}


def board_entry(c: dict, name: str) -> dict:
    """The targets.json entry for a classified board."""
    import discover_site_boards as D
    tid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if c["method"] == "workday_api":
        tenant, dc, site = c["found"]
        base = f"https://{tenant}.{dc}.myworkdayjobs.com"
        e = {"id": tid, "name": name, "ats": "workday", "scrape_method": "workday_api",
             "scrape_url": f"{base}/wday/cxs/{tenant}/{site}/jobs", "careers_url": f"{base}/{site}", "tier": 3, "track": ["general"]}
    else:
        found = tuple(c["found"]) if c["method"] == "niche_ats" else (c["method"], c["found"])
        e = D.entry({"name": name, "url": c.get("url") or ""}, c["method"], found)
    e["discovered_from"] = "ops_console_manual_import"
    return e


def _slug(c: dict) -> str:
    f = c["found"]
    return f[0] if c["method"] == "workday_api" else f[1] if c["method"] == "niche_ats" else f


def _catalogue(path=None) -> tuple:
    targets = json.loads(Path(path or HERE / "targets.json").read_text(encoding="utf-8"))
    from discover_targets import configured_boards
    keys, _ = configured_boards(targets)
    niche = {(t["board"]["vendor"], str(t["board"]["slug"]).lower()): t["name"] for t in targets if t.get("board")}
    return keys, niche, {t["id"]: t for t in targets}


def _held(c: dict, keys, niche) -> bool:
    f = c["found"]
    if c["method"] == "niche_ats":
        return (f[0], f[1].lower()) in niche
    return (c["method"], f"{f[0]}/{f[2]}".lower() if c["method"] == "workday_api" else f.lower()) in keys


def _look(url: str, keys, niche) -> dict:
    """One row of the preview: what the link is and, for a board, how many roles it lists now."""
    import targets_edit
    from discover_targets import board_check
    c = classify(url)
    row = {"url": url, "kind": c["kind"], "vendor": c.get("vendor"), "name": "", "roles": None, "status": c["kind"], "why": c.get("why")}
    if c["kind"] == "site":
        host = urllib.parse.urlsplit(url).hostname.lower()
        import coverage_requests
        p = coverage_requests.parse_company(re.sub(r"^(?:www|careers?|jobs)\.", "", host))
        row.update(name=p["name"].title(), status="queue", why="We look for its board on the next daily run")
    elif c["kind"] == "form":
        row.update(why="Open it in the Google Form tab")
    elif c["kind"] == "board":
        name = re.sub(r"[-_]+", " ", _slug(c)).strip().title()
        if _held(c, keys, niche):
            return {**row, "name": name, "status": "held", "why": "We already read this board"}
        if c["method"] in ("greenhouse_api", "smartrecruiters_api"):
            name = board_check(c["method"], c["found"])[1] or name
        n = targets_edit.verify(board_entry({**c, "url": url}, name))
        row.update(name=name, roles=n, status="ok" if n else "empty", why=None if n else "No open roles, or no such board")
    return row


def check_links(req: dict) -> dict:
    urls = [str(u) for u in (req.get("urls") or [])][:MAX_LINKS] or links_in(str(req.get("text") or ""))[:MAX_LINKS]
    if not urls:
        raise Refused("There is no link in that text.")
    keys, niche, _ = _catalogue()

    def one(u):
        try:
            return _look(u, keys, niche)
        except Exception as e:
            return {"url": u, "kind": "error", "status": "error", "name": "", "roles": None, "why": str(e)[:120]}
    with ThreadPoolExecutor(5) as ex:
        return {"rows": list(ex.map(one, urls))}


def _batch(cur, req: dict, source_type: str, summary: str) -> str:
    """The request's batch: a new one, or the one an earlier slice of the same list started."""
    bid = str(uuid.UUID(str(req["batch_id"]))) if req.get("batch_id") else str(uuid.uuid4())
    cur.execute("INSERT INTO manual_ingest_audit (batch_id, admin_id, source_type, input_summary) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (batch_id) DO NOTHING", (bid, req["admin_id"], source_type, summary[:200]))
    return bid


def add_boards(conn, req: dict, targets_path=None) -> dict:
    """Write each chosen board to targets.json (re-checked first) and queue each chosen site. The next scrape reads them."""
    import coverage_requests
    import targets_edit
    items = [i for i in (req.get("items") or []) if isinstance(i, dict)][:MAX_LINKS]
    if not items:
        raise Refused("Choose at least one link.")
    keys, niche, by_id = _catalogue(targets_path)
    rows, added = [], []
    for it in items:
        url, c = str(it.get("url") or ""), classify(str(it.get("url") or ""))
        name = re.sub(r"\s+", " ", str(it.get("name") or "")).strip()[:120]
        out = {"url": url, "name": name}
        rows.append(out)
        if len(name) < 2 or c["kind"] not in ("board", "site"):
            out.update(status="error", why=c.get("why") or "Needs the employer's name")
        elif c["kind"] == "site":
            coverage_requests.record(conn, "ops-console", [url], persona="ops")
            out.update(status="queue")
        elif _held(c, keys, niche):
            out.update(status="held")
        else:
            e = board_entry({**c, "url": url}, name)
            if e["id"] in by_id:                    # one employer, two boards: never overwrite the first
                e["id"] = f"{e['id']}-{re.sub(r'[^a-z0-9]+', '-', c['vendor'].lower())}"
            done = {} if e["id"] in by_id else targets_edit.apply_items([e], True, targets_path, "ops_console_manual_import", log=lambda *_: None)
            out.update(status="added", roles=done[e["id"]], target_id=e["id"]) if done else out.update(
                status="error", why="A board with this name is already in the list" if e["id"] in by_id else "The board did not answer with roles")
            if done:
                added.append(e["id"])
                keys, niche, by_id = _catalogue(targets_path)
    with conn.cursor() as cur:
        bid = _batch(cur, req, "boards", str(req.get("summary") or f"{len(items)} links"))
        cur.execute("UPDATE manual_ingest_audit SET total_candidates = total_candidates + %s, targets_added = targets_added + %s, "
                    "target_ids = target_ids || %s WHERE batch_id = %s", (len(items), len(added), added, bid))
    conn.commit()
    return {"batch_id": bid, "rows": rows}


# --- a Google Form -----------------------------------------------------------------------------
_CLOSED_FORM_RE = re.compile(r"no longer (?:accepting|taking) responses|/closedform", re.I)
_PAYLOAD_RE = re.compile(r"FB_PUBLIC_LOAD_DATA_\s*=\s*(.*?);\s*</script>", re.S)


def _get_form(url: str) -> tuple:
    """(final url, html). Google's own two hosts only, and never away from them."""
    from crawl_policy import BOT_UA, is_allowed

    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, r, fp, code, msg, headers, newurl):
            if not _FORM_RE.match(newurl):
                raise Refused("That form needs a Google sign-in, so applicants outside the organisation cannot open it."
                              if "accounts.google" in newurl else "That link does not lead to a Google Form.")
            return super().redirect_request(r, fp, code, msg, headers, newurl)
    if not is_allowed(url):
        raise Refused("Google asks crawlers not to read that page.")
    r = urllib.request.Request(url, headers={"User-Agent": BOT_UA, "Accept-Language": "en"})
    try:
        with urllib.request.build_opener(Stay()).open(r, timeout=15) as resp:
            return resp.geturl(), resp.read(3_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise Refused("That form does not exist any more." if e.code in (404, 410) else f"Google answered {e.code}. Try again later.")
    except urllib.error.URLError:
        raise Refused("Could not reach Google Forms. Try again.")


def parse_form(url: str, page: str) -> dict:
    """{url, title, description, questions} of an open form; Refused when it has closed."""
    if "/closedform" in url or _CLOSED_FORM_RE.search(re.sub(r"(?s)<script.*?</script>", "", page)):
        raise Refused("This Google Form is no longer accepting responses.")
    m = re.search(r"/forms/(?:u/\d+/)?d/(e/)?([\w-]+)", url)
    out = {"url": f"https://docs.google.com/forms/d/{m.group(1) or ''}{m.group(2)}/viewform" if m else url, "title": "", "description": "", "questions": []}
    m = _PAYLOAD_RE.search(page)
    try:
        d = json.loads(m.group(1))[1]
        out.update(title=d[8] or "", description=d[0] or "", questions=[q[1] for q in (d[1] or []) if len(q) > 1 and q[1]])
    except (AttributeError, ValueError, IndexError, TypeError):
        def meta(p):
            f = re.search(r'<meta property="og:%s" content="([^"]*)"' % p, page)
            return html.unescape(f.group(1)) if f else ""
        out.update(title=meta("title"), description=meta("description"))
    if not out["title"]:
        raise Refused("That page is not a Google Form we can read.")
    return out


# --- a pasted description ----------------------------------------------------------------------
_LABEL = r"^[\s>*•\-–\W]{0,6}(?:%s)\s*(?:[:：]|\s[-–]\s)\s*(.+)$"
_LABELS = {
    "title": re.compile(_LABEL % r"job\s+title|job\s+role|role|position|title|opening|designation|hiring\s+for|profile|post", re.I | re.M),
    "company": re.compile(_LABEL % r"company(?:\s+name)?|organi[sz]ation|employer|startup|firm", re.I | re.M),
    "location": re.compile(_LABEL % r"(?:job\s+|work\s+|office\s+)?location|based\s+(?:in|at)|office|city|place|where", re.I | re.M),
}
_HIRING_RE = re.compile(r"(?:^|[.!?]\s+)(?P<co>[A-Z0-9][\w.&' -]{1,50}?)\s+is\s+(?:now\s+|currently\s+)?(?:hiring|looking\s+(?:for|to\s+hire)|recruiting|seeking)"
                        r"(?:\s+for)?(?:\s+(?:an?|the|our)\b)?\s*:?\s*(?P<ti>[^.!\n]{3,90})?", re.M)
_WE_HIRE_RE = re.compile(r"(?:we(?:'re| are)\s+(?:hiring|looking\s+for|recruiting)|now\s+hiring|hiring\s+alert|urgent(?:ly)?\s+hiring|hiring|wanted)"
                         r"(?:\s+for)?(?:\s+(?:an?|the|our))?\s*[:!\-–]*\s*([^.!\n]{3,90})", re.I)
_JOIN_RE = re.compile(r"\b(?:[Jj]oin|[Ww]elcome\s+to|[Aa]bout|[Aa]t)\s+([A-Z][\w&.']*(?:[ ]+[A-Z][\w&.']*){0,3})")
_IN_RE = re.compile(r"\b(?:in|at|from)\s+(?:our\s+)?([A-Z][\w'-]+(?:[ ]+[A-Z][\w'-]+)?(?:,\s*[A-Z][\w'-]+(?:[ ]+[A-Z][\w'-]+)?)?)")
_NOT_A_COMPANY = re.compile(r"^(?:us|our|we|the|team|you|this|role|job|company|position|a|an|immediately|now)\b", re.I)
_FORM_WORDS = re.compile(r"\s*[-–|:(]*\s*(?:job\s+|online\s+)?(?:application|registration|sign[- ]?up|interest|hiring)\s*(?:form)?\s*\)?\s*$", re.I)
_REMOTE = re.compile(r"\b(?:remote|work\s+from\s+home|wfh|work\s+from\s+anywhere)\b(?!\s+(?:allowance|stipend|setup|budget|days?))", re.I)
_MODES = (("hybrid", re.compile(r"\bhybrid\b", re.I)), ("on_site", re.compile(r"\b(?:on-?\s?site|in-?office|work\s+from\s+office|wfo)\b", re.I)))
ARRANGEMENTS = ("remote", "hybrid", "on_site")
_CONTACT_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|(?<![\w/=-])\+?\d[\d ()-]{8,14}\d(?![\w/])")


def _clean(v: str) -> str:
    v = re.sub(r"[*_`#]+", "", html.unescape(v or ""))
    return re.sub(r"^\W+|[\s|,;:–-]+$", "", re.sub(r"\s+", " ", v)).strip()


def parse_text(text: str, top: int = 5) -> dict:
    """{title, company, location, url, work_arrangement} the text states; "" where it says nothing.
    A bare line counts as the title only within the first `top` lines."""
    import scraper
    from sector_adapters import location_scopes
    lines = [x for x in (_clean(ln) for ln in (text or "").splitlines()) if x]
    out = {k: (_clean(m.group(1))[:140] if (m := rx.search(text or "")) else "") for k, rx in _LABELS.items()}
    hired = next((m for m in map(_HIRING_RE.search, lines[:8]) if m), None)
    if hired and not out["company"] and not _NOT_A_COMPANY.match(hired["co"]):
        out["company"] = hired["co"].strip()

    def role(t):
        t = scraper.clean_job_title(_FORM_WORDS.sub("", _clean(t))) or ""
        t = re.split(r"\s+(?:at|@)\s+[A-Z]|\s+\|\s+|\s+(?:to|who|that|with)\s+[a-z]|\s+in\s+[A-Z]", t)[0].strip()
        return t if 3 <= len(t) <= 110 and scraper.is_probably_a_job_title(t, "https://employer.example/roles/1") else ""
    if not out["title"] or not role(out["title"]):
        says = [hired["ti"]] if hired and hired["ti"] else []
        says += [m.group(1) for m in map(_WE_HIRE_RE.search, lines[:8]) if m]
        says = lines[:1] + says if top == 1 else says + lines[:top]
        out["title"] = next((t for t in map(role, says) if t), "")
    else:
        out["title"] = role(out["title"])
    if not out["company"]:
        m = re.search(r"\s(?:at|@)\s+([A-Z][\w&.']*(?:\s+[A-Z][\w&.']*){0,3})\s*$", lines[0]) if lines else None
        for m in ([m] if m else []) + list(_JOIN_RE.finditer("\n".join(lines))):
            if not _NOT_A_COMPANY.match(m.group(1)):
                out["company"] = m.group(1).strip(" .")
                break
    mode = next((k for k, rx in _MODES if rx.search(text or "")), "remote" if _REMOTE.search(text or "") else "")
    loc = re.sub(r"\s*[(\[]?\b(?:hybrid|on-?site|in-?office|wfo)\b[)\]]?\s*", " ", out["location"], flags=re.I).strip(" ,-–/()")
    if not loc:             # "Remote, United States" on a line of its own, or "... in Pune" in a sentence
        said = [x for x in lines[1:6] if len(x) <= 60] + _IN_RE.findall("\n".join(lines))
        loc = next((x for x in said if x != out["company"] and [c for c in location_scopes(x) if c not in ("unspecified", "global", "remote")]), "")
    out["location"] = loc or ("Remote" if mode == "remote" else "")
    out["work_arrangement"] = mode
    out["url"] = next((u for u in links_in(text) if classify(u)["kind"] in ("board", "form", "site")), "")
    return out


def _posting(f: dict):
    """The fields as a scraped posting would arrive: same cleaning, same tags."""
    import scraper
    text = _CONTACT_RE.sub(" ", str(f.get("text") or ""))[:MAX_TEXT]        # someone's number, from a message they sent
    if f.get("work_arrangement") in ARRANGEMENTS:
        text += "\n\nWork mode: " + {"on_site": "On-site"}.get(f["work_arrangement"], f["work_arrangement"].title())
    j = scraper.JobPosting(target_id=TARGET_ID, company=f["company"], title=f["title"], url=f["url"], location=f["location"], description=text)
    if f.get("work_arrangement") in ARRANGEMENTS:
        j.work_arrangement = f["work_arrangement"]
    if not j.fingerprint:
        j.compute_fingerprint()
    return j


def _problems(f: dict) -> dict:
    """{field: what is wrong} for everything that stops the role being listed."""
    import scraper
    p = {}
    if not f["title"]:
        p["title"] = "Add the job title"
    elif not scraper.is_probably_a_job_title(f["title"], "https://employer.example/roles/1"):
        p["title"] = "This does not read as a job title"
    if not f["company"]:
        p["company"] = "Add the employer's name"
    if not f["location"]:
        p["location"] = "Add a city and country, or Remote with the country"
    c = classify(f["url"])
    if not f["url"]:
        p["url"] = "Add the link where people apply"
    elif c["kind"] == "invalid":
        p["url"] = c["why"]
    elif not scraper.is_valid_job_url(f["url"]):
        p["url"] = "This opens a general page, not this role"
    return p


def read_role(req: dict, conn=None) -> dict:
    """Fields from a text or a form, with the operator's corrections on top, and what still stops it."""
    text, form = str(req.get("text") or "")[:MAX_TEXT], None
    if req.get("form_url"):
        u = str(req["form_url"]).strip()
        if not _FORM_RE.match(u):
            raise Refused("That is not a Google Form link (forms.gle or docs.google.com/forms).")
        form = parse_form(*_get_form(u))
        text = "\n".join([form["title"], form["description"]])
    if not text.strip():
        raise Refused("Paste the job description first.")
    f = parse_text(text, 1 if form else 5)
    if form:
        f["url"] = form["url"]
    f.update({k: re.sub(r"\s+", " ", str(v)).strip()[:300] for k, v in (req.get("fields") or {}).items() if k in f and v is not None})
    f["text"] = text
    j, bad = _posting(f), _problems(f)
    f["title"] = f["title"] and (j.title or "")
    tags = {"level": j.seniority_label or j.role_type, "field": j.category_path, "experience": f"{j.yoe_min}+ years" if j.yoe_min and j.yoe_stated else "",
            "education": j.education_req if j.education_req not in ("", "none", "high_school", "unspecified") else "", "skills": list(j.tech_stack or [])[:12],
            "countries": list(j.location_scopes or []),
            "pay": (f"{j.salary_currency} {j.salary_min:,.0f}" + (f" to {j.salary_max:,.0f}" if j.salary_max != j.salary_min else "")
                    + f" {'an' if j.salary_period == 'hour' else 'a'} {j.salary_period}") if j.salary_min else "",
            "sponsorship": {True: "Offered", False: "Not offered"}.get(j.visa_supported, "")}
    out = {"fields": f, "problems": bad, "tags": tags, "not_stated": [k for k in ("experience", "pay", "sponsorship") if not tags[k]],
           "assumed": [k for k in ("education",) if tags[k] and k in (j.inferred_signals or [])],
           "questions": form["questions"][:30] if form else [], "source": SOURCES["form" if form else "text"]}
    if conn and not bad:
        out["held"] = _already(conn, j)
    return out


def _already(conn, j) -> dict | None:
    """The live or closed row this role would repeat."""
    with conn.cursor() as cur:
        cur.execute("SELECT id, is_active, target_id, company, title FROM jobs WHERE fingerprint = %s", (j.fingerprint,))
        r = cur.fetchone()
    if r is None:
        return None
    return {"id": r[0], "live": bool(r[1]), "by_hand": r[2] == TARGET_ID, "company": r[3], "title": r[4]}


def add_role(conn, req: dict, probe=None) -> dict:
    """Store one reviewed role. Refused when a field is wrong, the role is listed, or its page says it has closed."""
    import coverage_worker
    import liveness
    import scraper
    source = req.get("source") if req.get("source") in SOURCES.values() else SOURCES["text"]
    f = {k: str((req.get("fields") or {}).get(k) or "").strip() for k in ("title", "company", "location", "url", "work_arrangement", "text")}
    bad = _problems(f)
    if bad:
        raise Refused("; ".join(bad.values()))
    j = _posting(f)
    if not scraper.is_probably_a_job_title(j.title, j.url):
        raise Refused("This does not read as a job title")
    held = _already(conn, j)
    if held and held["live"]:
        raise Refused(f"Already listed: {held['title']} at {held['company']}")
    if held and not held["by_hand"]:
        raise Refused("The employer's board took this role down, so it stays closed")
    if probe is None:
        if not coverage_worker.public_host(urllib.parse.urlsplit(j.url).hostname):
            raise Refused("That link does not open a public website")
        probe = liveness.check_now(j.url, 15)
    if probe.get("state") in (liveness.CLOSED, liveness.SUSPECT):
        raise Refused("The page says this role has closed")
    db = object.__new__(scraper.DB)                 # its writers, on this connection: one transaction, no schema pass
    db.conn = conn
    if not db.drop_known_roles([j]):
        conn.commit()
        raise Refused("Already listed from the employer's own board")
    if not db.insert_many([j]):
        raise RuntimeError("the role could not be stored")
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM jobs WHERE fingerprint = %s", (j.fingerprint,))
        jid = cur.fetchone()[0]
        bid = _batch(cur, req, source, f"{j.title} at {j.company}")
        cur.execute("INSERT INTO manual_roles (job_id, batch_id, source, admin_id) VALUES (%s, %s, %s, %s) ON CONFLICT (job_id) DO UPDATE "
                    "SET batch_id = EXCLUDED.batch_id, source = EXCLUDED.source, admin_id = EXCLUDED.admin_id, created_at = NOW()",
                    (jid, bid, source, req["admin_id"]))
        cur.execute("UPDATE manual_ingest_audit SET total_candidates = total_candidates + 1, roles_indexed = roles_indexed + 1 WHERE batch_id = %s", (bid,))
    conn.commit()
    return {"batch_id": bid, "job_id": jid, "title": j.title, "company": j.company, "checked": probe.get("state")}


# --- history -----------------------------------------------------------------------------------
def batches(conn, limit: int = 50) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT b.batch_id::text, b.admin_id, b.source_type, b.input_summary, b.total_candidates, b.roles_indexed, b.targets_added, "
                    "b.created_at, b.reverted_at, b.reverted_by, (SELECT MIN(r.job_id) FROM manual_roles r WHERE r.batch_id = b.batch_id) "
                    "FROM manual_ingest_audit b ORDER BY b.created_at DESC LIMIT %s", (max(1, min(200, limit)),))
        cols = ("batch_id", "admin_id", "source_type", "input_summary", "total_candidates", "roles_indexed", "targets_added",
                "created_at", "reverted_at", "reverted_by", "job_id")
        return {"batches": [{k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in zip(cols, r)} for r in cur.fetchall()]}


def revert(conn, req: dict, targets_path=None) -> dict:
    """Take a batch back: its roles close, its boards leave targets.json and their roles close with them."""
    import targets_edit
    bid = str(uuid.UUID(str(req.get("batch_id"))))
    with conn.cursor() as cur:
        cur.execute("SELECT target_ids, reverted_at FROM manual_ingest_audit WHERE batch_id = %s FOR UPDATE", (bid,))
        r = cur.fetchone()
        if r is None or r[1]:
            raise Refused("That batch is already undone." if r else "There is no such batch.")
        # A role a board now lists is the board's: only rows still held by hand are closed.
        cur.execute("UPDATE jobs SET is_active = FALSE, closed_at = NOW(), closed_reason = 'manual_revert' WHERE is_active AND "
                    "((target_id = %s AND id IN (SELECT job_id FROM manual_roles WHERE batch_id = %s)) OR target_id = ANY(%s))", (TARGET_ID, bid, r[0] or []))
        closed = cur.rowcount
        gone = targets_edit.remove_items(r[0], targets_path) if r[0] else []
        cur.execute("UPDATE manual_ingest_audit SET reverted_at = NOW(), reverted_by = %s WHERE batch_id = %s", (req["admin_id"], bid))
    conn.commit()
    return {"batch_id": bid, "roles_closed": closed, "boards_removed": gone}


# --- the child process -------------------------------------------------------------------------
OPS = {"check_links": check_links, "read_role": read_role, "add_role": add_role, "add_boards": add_boards, "revert": revert}


def run(op: str, req: dict, timeout: int = 75) -> dict:
    """Called by the web process. Raises Refused with the sentence to show, or RuntimeError."""
    if op not in OPS:
        raise Refused("Unknown action")
    try:
        p = subprocess.run([sys.executable, str(HERE / "manual_ingest.py"), op], input=json.dumps(req), capture_output=True,
                           text=True, timeout=timeout, cwd=str(HERE))
    except subprocess.TimeoutExpired:
        raise Refused("That took too long. Try again with fewer links.")
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise RuntimeError(f"{op} gave no answer (exit {p.returncode}): {p.stderr.strip()[-300:]}")
    if "refused" in out:
        raise Refused(out["refused"])
    return out


def main() -> int:
    import os
    op, req, conn = sys.argv[1], json.load(sys.stdin), None
    try:
        if op != "check_links" and os.getenv("DATABASE_URL"):
            import psycopg2
            conn = psycopg2.connect(os.environ["DATABASE_URL"], connect_timeout=10)
            with conn.cursor() as cur:
                cur.execute("SET statement_timeout = '30s'")
        out = check_links(req) if op == "check_links" else read_role(req, conn) if op == "read_role" else OPS[op](conn, req)
    except Refused as e:
        out = {"refused": str(e)}
    finally:
        if conn:
            conn.close()
    print("\n" + json.dumps(out, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
