"""niche_ats: pure readers for small ATS vendors that publish a no-auth public feed.

No network and no import of scraper.py: callers fetch `feed_url(vendor, slug)` (honest UA, robots
checked via crawl_policy) and hand the response text to `VENDORS[vendor]["parse"](body, slug)`.

Every parser returns records {title, url, location, posted_at, description, job_id, company} and never
invents a field: an item without a title or its own URL is skipped, an absent field is "".

Verified live 2026-12 (robots allow, honest UA answered): Personio, Breezy, BambooHR, Rippling, Gem,
Pinpoint. Added 2027-01-03 (feeds and robots read through a browser, not yet fetched with the bot UA):
Sense (careers page __NEXT_DATA__, pageSize=1000), Deel (/<org>/llms.txt, which Deel publishes for agents),
Gupy (board page __NEXT_DATA__), Talentio (board page data-react-props), HiBob (/api/job-ad with the
`companyIdentifier` header: VENDORS[v]["headers"], feed_headers). Also here, outside VENDORS: parse_avature and
avature_total, the pure half of scraper.AvatureScraper (pages an Avature listing). Dropped: Teamtailor (tenant robots.txt is `Disallow: /`), Freshteam (robots disallows the
JSON path), Join/Homerun/Jobvite (no public no-auth JSON/XML feed found)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
import html as _htmlmod
import re
import xml.etree.ElementTree as ET
from html import unescape

from hierarchical_tagger import with_workplace


def _parse_xml(text: str):
    """ElementTree on third-party XML: refuse any DTD/entity declaration (billion-laughs, XXE)."""
    text = text.lstrip("﻿").strip()
    if re.search(r"<!(DOCTYPE|ENTITY)", text, re.I):
        raise ET.ParseError("DTD not allowed")
    return ET.fromstring(text)


def _json(text: str):
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return None


def _s(v) -> str:
    return " ".join(str(v).split()) if isinstance(v, (str, int, float)) else ""


def _rec(title, url, location="", posted_at="", description="", job_id="", company="") -> dict | None:
    title, url = _s(title), _s(url)
    if not title or not url.startswith(("http://", "https://")):
        return None
    return {"title": title, "url": url, "location": _s(location), "posted_at": _s(posted_at),
            "description": description if isinstance(description, str) else "",
            "job_id": _s(job_id), "company": _s(company)}


def _compact(recs) -> list[dict]:
    return [r for r in recs if r]


# --------------------------------------------------------------------------- parsers

def parse_personio(text: str, slug: str = "") -> list[dict]:
    try:
        root = _parse_xml(text)
    except ET.ParseError:
        return []
    out = []
    for p in root.iter("position"):
        g = lambda tag: (p.findtext(tag) or "").strip()
        desc = g("jobDescriptionCombined") or "".join(
            f"<h3>{_s(d.findtext('name'))}</h3>{(d.findtext('value') or '').strip()}"
            for d in p.iter("jobDescription"))
        out.append(_rec(g("name"), g("applyUrl"), g("office"), g("createdAt"), desc, g("id"), g("subcompany")))
    return _compact(out)


def parse_breezy(text: str, slug: str = "") -> list[dict]:
    data = _json(text)
    if not isinstance(data, list):
        return []
    out = []
    for j in data:
        if not isinstance(j, dict):
            continue
        loc = j.get("location") if isinstance(j.get("location"), dict) else {}
        co = j.get("company") if isinstance(j.get("company"), dict) else {}
        details = loc.get("remote_details") if isinstance(loc.get("remote_details"), dict) else {}
        place = with_workplace(_s(loc.get("name")), details.get("value") or ("remote" if loc.get("is_remote") else ""))
        out.append(_rec(j.get("name"), j.get("url"), place, j.get("published_date"), "",
                        j.get("id"), co.get("name")))
    return _compact(out)


_BAMBOO_TYPE = {"0": "on_site", "1": "remote", "2": "hybrid"}


def parse_bamboohr(text: str, slug: str = "") -> list[dict]:
    data = _json(text)
    rows = data.get("result") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not slug:
        return []
    out = []
    for j in rows:
        if not isinstance(j, dict) or not _s(j.get("id")):
            continue
        loc = j.get("location") if isinstance(j.get("location"), dict) else {}
        place = ", ".join(x for x in (_s(loc.get("city")), _s(loc.get("state"))) if x)
        if not place and j.get("isRemote"):
            place = "Remote"
        place = with_workplace(place, _BAMBOO_TYPE.get(_s(j.get("locationType"))))
        out.append(_rec(j.get("jobOpeningName"), f"https://{slug}.bamboohr.com/careers/{_s(j['id'])}",
                        place, "", "", j["id"]))
    return _compact(out)


def parse_rippling(text: str, slug: str = "") -> list[dict]:
    data = _json(text)
    if not isinstance(data, list):
        return []
    out, seen = [], set()
    for j in data:  # one row per work location; keep the first per uuid
        if not isinstance(j, dict) or j.get("uuid") in seen:
            continue
        seen.add(j.get("uuid"))
        wl = j.get("workLocation") if isinstance(j.get("workLocation"), dict) else {}
        out.append(_rec(j.get("name"), j.get("url"), wl.get("label"), "", "", j.get("uuid")))
    return _compact(out)


def parse_gem(text: str, slug: str = "") -> list[dict]:
    data = _json(text)
    if not isinstance(data, list):
        return []
    out = []
    for j in data:
        if not isinstance(j, dict):
            continue
        loc = j.get("location") if isinstance(j.get("location"), dict) else {}
        out.append(_rec(j.get("title"), j.get("absolute_url"), loc.get("name"),
                        j.get("first_published_at") or j.get("created_at"), j.get("content"), j.get("id")))
    return _compact(out)


def parse_pinpoint(text: str, slug: str = "") -> list[dict]:
    data = _json(text)
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out = []
    for j in rows:
        if not isinstance(j, dict):
            continue
        loc = j.get("location") if isinstance(j.get("location"), dict) else {}
        place = ", ".join(x for x in (_s(loc.get("city")), _s(loc.get("province")), _s(loc.get("name"))) if x)
        place = with_workplace(place, j.get("workplace_type"))
        desc = "".join(j.get(k) or "" for k in ("description", "key_responsibilities",
                                                  "skills_knowledge_expertise") if isinstance(j.get(k), str))
        out.append(_rec(j.get("title"), j.get("url"), place, "", desc, j.get("id")))
    return _compact(out)


# ---- sensehq (added 2027-01-03)

_sensehq_NEXT_DATA = re.compile(r'<script[^>]*\bid=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', re.S | re.I)


_sensehq_SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$", re.I)


def _sensehq_page_props(text: str):
    if not isinstance(text, str) or not text.strip():
        return None
    m = _sensehq_NEXT_DATA.search(text)
    raw = m.group(1) if m else text  # the page's blob, or a bare JSON body
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    props = data.get("props") if isinstance(data.get("props"), dict) else data
    pp = props.get("pageProps") if isinstance(props.get("pageProps"), dict) else props
    return pp if isinstance(pp, dict) else None


def _sensehq_iso(ms) -> str:
    if isinstance(ms, bool) or not isinstance(ms, (int, float)) or ms <= 0:
        return ""
    try:
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return ""


def parse_sensehq(text: str, slug: str = "") -> list[dict]:
    pp = _sensehq_page_props(text)
    if not pp:
        return []
    jobs = pp.get("jobsData") if isinstance(pp.get("jobsData"), dict) else {}
    rows = jobs.get("rows")
    if not isinstance(rows, list):
        return []
    org = pp.get("organization") if isinstance(pp.get("organization"), dict) else {}
    host = _s(slug).lower() or _s(org.get("career_page_subdomain")).lower() or _s(org.get("subdomain")).lower()
    if not _sensehq_SLUG.match(host):
        return []
    company = org.get("name") or org.get("registered_name") or ""
    out = []
    for j in rows:
        if not isinstance(j, dict) or _s(j.get("job_status")).upper() not in ("", "OPEN"):
            continue
        jid = _s(j.get("id"))
        if not jid.isdigit():
            continue
        office = j.get("office") if isinstance(j.get("office"), dict) else {}
        place = _s(j.get("location")) or ", ".join(
            x for x in (_s(office.get("city")), _s(office.get("state")), _s(office.get("country"))) if x)
        out.append(_rec(j.get("title"), f"https://{host}.sensehq.com/careers/jobs/{jid}", place,
                        _sensehq_iso(j.get("created_on")), j.get("description_external") or "", jid, company))
    return _compact(out)

# ---- deel (added 2027-01-03)

_deel_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


_deel_LINE = re.compile(r"^- \[(.+)\]\((https://jobs\.deel\.com/[^)\s]+/job-details/[^)\s]+)\)(?::\s*(.*))?$")


def _deel_parse_llms(text: str) -> list[dict]:
    m = re.match(r"\s*# (.+?) careers\s*$", text.split("\n", 1)[0])
    company = m.group(1) if m else ""
    recs, in_jobs = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            in_jobs = line.strip().lower() == "## open jobs"
            continue
        if not in_jobs:
            continue
        m = _deel_LINE.match(line.rstrip())
        if not m:
            continue
        title, url, rest = m.group(1), m.group(2), m.group(3) or ""
        body = rest.split(". Markdown:", 1)[0]
        parts = body.split(" · ")
        # "<locations> · <employment type> · <department>"; only a full triple names the location
        location = parts[0] if len(parts) == 3 else ""
        jid = re.search(rf"/job-details/({_deel_UUID})", url)
        recs.append(_rec(title, url, location=location, job_id=jid.group(1) if jid else "", company=company))
    return _compact(recs)


_deel_PUSH = re.compile(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)')


def _deel_rsc_stream(html: str) -> str:
    out = []
    for m in _deel_PUSH.finditer(html):
        try:
            out.append(json.loads('"' + m.group(1) + '"'))
        except ValueError:
            continue
    return "".join(out)


def _deel_text_rows(stream_b: bytes) -> dict[str, str]:
    """Walk the RSC row stream: `<id>:<json>\n` rows and length-prefixed `<id>:T<hexlen>,<bytes>` text
    rows (a text row is not newline-terminated, so the next row follows its last byte directly)."""
    rows, pos, n = {}, 0, len(stream_b)
    row = re.compile(rb"([0-9a-f]+):(T([0-9a-f]+),)?")
    while pos < n:
        m = row.match(stream_b, pos)
        if not m:  # not at a row start: skip to the next line
            nl = stream_b.find(b"\n", pos)
            pos = n if nl < 0 else nl + 1
            continue
        if m.group(2):
            end = m.end() + int(m.group(3), 16)
            rows[m.group(1).decode()] = stream_b[m.end():end].decode("utf-8", "replace")
            pos = end
        else:
            nl = stream_b.find(b"\n", m.end())
            pos = n if nl < 0 else nl + 1
    return rows


def _deel_parse_board_html(html: str, slug: str) -> list[dict]:
    s = _deel_rsc_stream(html)
    i = s.find('"jobPostings":')
    if i < 0:
        return []
    try:
        arr, _ = json.JSONDecoder().raw_decode(s, i + len('"jobPostings":'))
    except ValueError:
        return []
    if not isinstance(arr, list):
        return []
    org = re.search(r'"urlSlug":"([A-Za-z0-9_-]+)"', s)
    org = org.group(1) if org else slug
    comp = re.search(r'"preferredOrganizationName":"((?:[^"\\]|\\.)*)"', s)
    company = json.loads('"' + comp.group(1) + '"') if comp else ""
    texts = _deel_text_rows(s.encode("utf-8"))
    recs = []
    for p in arr:
        if not isinstance(p, dict) or not org or not re.fullmatch(_deel_UUID, str(p.get("id", ""))):
            continue
        job = p.get("job") if isinstance(p.get("job"), dict) else {}
        locs = [((jl or {}).get("location") or {}).get("name") for jl in job.get("jobLocations") or []
                if isinstance(jl, dict)]
        desc = p.get("richtextDescription")
        if isinstance(desc, str) and re.fullmatch(r"\$[0-9a-f]+", desc):
            desc = texts.get(desc[1:], "")
        recs.append(_rec(p.get("title"), f"https://jobs.deel.com/{org}/job-details/{p['id']}/overview",
                         location=", ".join(_s(x) for x in locs if _s(x)), posted_at=p.get("createdAt"),
                         description=desc, job_id=p["id"], company=company))
    return _compact(recs)


def parse_deel(text: str, slug: str = "") -> list[dict]:
    if not isinstance(text, str) or not text.strip():
        return []
    if "self.__next_f.push" in text:
        return _deel_parse_board_html(text, slug)
    return _deel_parse_llms(text)

# ---- gupy (added 2027-01-03)

try:  # inside Employed's scraper package, use the shared helper
    from hierarchical_tagger import with_workplace
except ImportError:  # standalone: same behaviour as hierarchical_tagger.with_workplace
    _LABEL = {"remote": "Remote", "hybrid": "Hybrid", "on_site": "On-site"}

    def _kind(raw) -> str:
        w = re.sub(r"[^a-z]", "", str(raw or "").lower())
        if "hybrid" in w:
            return "hybrid"
        if "remote" in w:
            return "" if re.search(r"no[nt]?remote|eligible|optional|occasional|partial|possible", w) else "remote"
        return "on_site" if re.search(r"onsite|inoffice|inperson|officebased", w) else ""

    def with_workplace(location: str, raw) -> str:
        kind, where = _kind(raw), (location or "").strip()
        if not kind:
            return where
        main, sep, rest = where.partition(";")
        if kind.replace("_", "") in re.sub(r"[^a-z]", "", main.lower()):
            return where
        return f"{main} ({_LABEL[kind]}){sep}{rest}" if main else ("Remote" if kind == "remote" else "")


_gupy_NEXT = re.compile(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


_gupy_SUBDOMAIN = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")


def parse_gupy(text: str, slug: str = "") -> list[dict]:
    if not isinstance(text, str):
        return []
    m = _gupy_NEXT.search(text)
    try:
        data = json.loads(m.group(1)) if m else None
    except (ValueError, TypeError):
        return []
    props = data.get("props") if isinstance(data, dict) else None
    pp = props.get("pageProps") if isinstance(props, dict) else None
    jobs = pp.get("jobs") if isinstance(pp, dict) else None
    if not isinstance(jobs, list):
        return []
    cp = pp.get("careerPage") if isinstance(pp.get("careerPage"), dict) else {}
    sub = (_s(cp.get("subdomain")) or _s(pp.get("subdomain")) or _s(slug)).lower()
    if not _gupy_SUBDOMAIN.match(sub):
        return []
    company = _s(cp.get("name")) or _s(cp.get("publicationName"))
    out = []
    for j in jobs:
        if not isinstance(j, dict) or not _s(j.get("id")):
            continue
        wp = j.get("workplace") if isinstance(j.get("workplace"), dict) else {}
        addr = wp.get("address") if isinstance(wp.get("address"), dict) else {}
        place = ", ".join(x for x in (_s(addr.get("city")), _s(addr.get("stateShortName")) or _s(addr.get("state")),
                                      _s(addr.get("country"))) if x)
        place = with_workplace(place, wp.get("workplaceType"))
        jid = _s(j["id"])
        out.append(_rec(j.get("title"), f"https://{sub}.gupy.io/jobs/{jid}", place, "", "", jid, company))
    return _compact(out)


_gupy_NOT_TENANT = "www|portal|app|api|login|help|blog|statics|attachments|front-statics-assets"

# ---- talentio (added 2027-01-03)

_talentio_PROPS = re.compile(r'data-react-props="([^"]*)"')


_talentio_TITLE = re.compile(r"<title>(.*?)</title>", re.S | re.I)


_talentio_REFERRAL_ONLY = "社員紹介専用"


def _talentio_company(text: str) -> str:
    """Company name from the page <title> ("<home name> / <company>"), else ""."""
    m = _talentio_TITLE.search(text or "")
    if not m:
        return ""
    t = _s(_htmlmod.unescape(m.group(1)))
    return _s(t.rsplit(" / ", 1)[1]) if " / " in t else ""


def parse_talentio(text: str, slug: str = "") -> list[dict]:
    if not isinstance(text, str) or "data-react-props" not in text:
        return []
    company = _talentio_company(text)
    out, seen = [], set()
    for raw in _talentio_PROPS.findall(text):
        try:
            props = json.loads(_htmlmod.unescape(raw))
        except (ValueError, TypeError):
            continue
        home = props.get("recruitmentOpenPageHome") if isinstance(props, dict) else None
        groups = home.get("recruitmentPageGroups") if isinstance(home, dict) else None
        if not isinstance(groups, list):
            continue
        for g in groups:
            pages = g.get("recruitmentOpenPages") if isinstance(g, dict) else None
            if not isinstance(pages, list):
                continue
            for p in pages:
                if not isinstance(p, dict):
                    continue
                pid = _s(p.get("id"))
                name = _s(p.get("name"))
                if not pid or pid in seen or _talentio_REFERRAL_ONLY in name:
                    continue
                seen.add(pid)
                out.append(_rec(name, p.get("publishedUrl"), "", "", "", pid, company))
    return _compact(out)


# ---- hibob (added 2027-01-03)
# Feed: GET https://<slug>.careers.hibob.com/api/job-ad with the header `companyIdentifier: <slug>` (the careers
# SPA's HTTP interceptor adds it from the host's first label; a tenant selector, not a credential: without it the
# endpoint answers 401). One response holds every published ad; no paging. The feed does not name the company.

_hibob_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_hibob_SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?")


def _hibob_location(ad: dict) -> str:
    if ad.get("hideLocationInformation"):
        return ""
    out = []
    for pl in ad.get("postingLocations") or []:
        if not isinstance(pl, dict):
            continue
        loc = ", ".join(x for x in (_s(pl.get("city")), _s(pl.get("country"))) if x) or _s(pl.get("displayValue"))
        if loc and loc not in out:
            out.append(loc)
    return "; ".join(out) or _s(ad.get("country"))


def parse_hibob(text: str, slug: str = "") -> list[dict]:
    slug = (slug or "").strip().lower()
    if not _hibob_SLUG.fullmatch(slug):
        return []  # the job URL needs the tenant host; without it no item has a URL of its own
    data = _json(text)
    ads = data.get("jobAdDetails") if isinstance(data, dict) else None
    if not isinstance(ads, list):
        return []
    out = []
    for ad in ads:
        if not isinstance(ad, dict) or not _hibob_UUID.fullmatch(str(ad.get("id", ""))):
            continue
        parts = [ad.get(k) for k in ("description", "responsibilities", "requirements", "benefits")]
        desc = "\n".join(p for p in parts if isinstance(p, str) and p.strip())
        out.append(_rec(ad.get("title"), f"https://{slug}.careers.hibob.com/jobs/{ad['id']}",
                        _hibob_location(ad), ad.get("publishedAt"), desc, ad["id"]))
    return _compact(out)


# ---- avature (added 2027-01-03): not a VENDORS entry, read by scraper.AvatureScraper (scrape_method avature_api)
# Avature portals sit on the employer's own domain, one portal per path: https://<host>/<ll_CC>/<portal>/<list page>.
# Their RSS feed (<list page>/feed/) always holds the 20 OLDEST postings and ignores paging, so the reader pages the
# server-rendered listing instead: <list page>/?jobRecordsPerPage=N&jobOffset=K (folder lists such as ".../Jobs":
# folderRecordsPerPage/folderOffset), newest first, page size capped by the tenant (6-20). parse_avature sniffs
# RSS vs HTML, so either body can be handed to it.

_avature_JOB_URL = re.compile(r"/(?:JobDetail|FolderDetail)(?:/|\?)|[?&](?:jobId|folderId)=\d", re.I)
_avature_ID = (re.compile(r"/(?:JobDetail|FolderDetail)/(?:[^/?#]*/)?(\d+)(?:[/?#]|$)", re.I),
               re.compile(r"[?&](?:jobId|folderId)=(\d+)", re.I))
_avature_TITLE = re.compile(r'<h\d\b[^>]*\bclass="[^"]*\barticle__header__text__title\b[^"]*"[^>]*>', re.I)
_avature_LINK = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
_avature_POSTED_LABEL = re.compile(r"<strong>\s*Date Posted:?\s*</strong>\s*([^<]+)", re.I)
_avature_LEGEND = re.compile(r'class="[^"]*\blist-controls__text__legend\b[^"]*"[^>]*>(.*?)</div>', re.S | re.I)
_avature_BLOCK_MAX = 12000   # the last result on a page: read at most this far past its title


def _avature_job_id(url: str) -> str:
    for p in _avature_ID:
        m = p.search(url)
        if m:
            return m.group(1)
    return ""


def _avature_clean_url(href: str) -> str:
    """Unescape, drop the portal's `source=` tracking parameter, keep everything else."""
    url = unescape(href).strip()
    base, q, query = url.partition("?")
    if not q:
        return url
    keep = [p for p in query.split("&") if p and not p.lower().startswith("source=")]
    return base + ("?" + "&".join(keep) if keep else "")


def _avature_text(fragment: str) -> str:
    return _s(unescape(re.sub(r"<[^>]+>", " ", fragment or "")))


def _avature_field(block: str, *classes: str) -> str:
    """Inner text of the first element in `block` carrying one of `classes` as a whole class token."""
    for cls in classes:
        m = re.search(r'<(span|li|p|div)\b[^>]*\bclass="(?:[^"]*\s)?' + re.escape(cls) + r'(?:\s[^"]*)?"[^>]*>(.*?)</\1>',
                      block, re.S)
        if m:
            t = _avature_text(m.group(2))
            if t:
                return t
    return ""


def _avature_rss(text: str) -> list[dict]:
    try:
        root = _parse_xml(text)
    except ET.ParseError:
        return []
    if root.tag != "rss":
        return []
    out, seen = [], set()
    for it in root.iter("item"):
        g = lambda tag: (it.findtext(tag) or "").strip()
        url = g("link")
        if not url:
            guid = it.find("guid")
            if guid is not None and (guid.get("isPermaLink") or "").lower() == "true":
                url = (guid.text or "").strip()
        url = _avature_clean_url(url) if url else ""
        if not _avature_JOB_URL.search(url) or url in seen:
            continue
        seen.add(url)
        desc = g("description")
        if re.fullmatch(r"[\s\-\u2013:#]*\d*", desc):   # e.g. " - 926404": only a requisition number
            desc = ""
        out.append(_rec(g("title"), url, "", g("pubDate"), desc, _avature_job_id(url)))
    return _compact(out)


def _avature_html(text: str) -> list[dict]:
    starts = [m.start() for m in _avature_TITLE.finditer(text)]
    out, seen = [], set()
    for i, s in enumerate(starts):
        block = text[s: starts[i + 1] if i + 1 < len(starts) else s + _avature_BLOCK_MAX]
        m = _avature_LINK.search(block)
        if not m:
            continue
        url = _avature_clean_url(m.group(1))
        if not _avature_JOB_URL.search(url) or url in seen:
            continue
        seen.add(url)
        loc = _avature_field(block, "list-item-location", "list-item-jobCountry", "article__header__text__location")
        posted = _avature_field(block, "list-item-posted", "list-item-jobCreationDate", "list-item-postedDate")
        if not posted:
            pm = _avature_POSTED_LABEL.search(block)
            posted = _avature_text(pm.group(1)) if pm else ""
        posted = re.sub(r"^(?:Posted|Date Posted)\s*:\s*", "", posted, flags=re.I)
        company = _avature_field(block, "list-item-legalEntity", "list-item-jobEmployerCompany", "list-item-brand")
        out.append(_rec(_avature_text(m.group(2)), url, loc, posted, "", _avature_job_id(url), company))
    return _compact(out)


def parse_avature(text: str, slug: str = "") -> list[dict]:
    """Records from an Avature listing page (HTML) or its RSS feed. An item without a title or an absolute
    JobDetail/FolderDetail URL of its own is skipped; an absent field is ""."""
    if not isinstance(text, str) or not text.strip():
        return []
    head = text.lstrip("\ufeff \t\r\n")[:200].lower()
    if head.startswith("<?xml") or head.startswith("<rss"):
        return _avature_rss(text)
    return _avature_html(text)


def avature_total(text: str) -> int | None:
    """Total in an HTML listing's legend ("1-10 of 743 results", "1-10 of 1,234", hu_HU "1-10 743"); None when
    absent, unreadable or capped for display ("999+"), so the caller pages until a page adds nothing."""
    m = _avature_LEGEND.search(text or "") if isinstance(text, str) else None
    if not m:
        return None
    legend = _avature_text(m.group(1))
    rng = re.search(r"\d+\s*[-\u2013]\s*\d+", legend)
    if not rng:
        return None
    rest = legend[rng.end():]
    if "+" in rest:
        return None
    digits = re.sub(r"\D", "", rest)   # thousands separators of any locale (",", ".", spaces) drop out
    return int(digits) if digits else None


# --------------------------------------------------------------------------- registry

_LABEL = r"([a-z0-9](?:[a-z0-9-]*[a-z0-9])?)"
_NOT_VENDOR_HOST = {"www", "app", "jobs", "api", "help", "support"}

VENDORS = {
    # slug for a Personio .com tenant is "<label>:com" (the .de/.com host is part of the board's identity)
    "personio": {"detect": re.compile(rf"https?://{_LABEL}\.jobs\.personio\.(de|com)(?:[/?#]|$)", re.I),
                 "feed_url": "https://{slug}.jobs.personio.{tld}/xml", "parse": parse_personio},
    "breezy": {"detect": re.compile(rf"https?://{_LABEL}\.breezy\.hr(?:[/?#]|$)", re.I),
               "feed_url": "https://{slug}.breezy.hr/json", "parse": parse_breezy},
    "bamboohr": {"detect": re.compile(rf"https?://{_LABEL}\.bamboohr\.com/careers", re.I),
                 "feed_url": "https://{slug}.bamboohr.com/careers/list", "parse": parse_bamboohr},
    "rippling": {"detect": re.compile(r"https?://ats\.rippling\.com/(?:[a-z]{2}-[A-Za-z]{2}/)?([A-Za-z0-9_-]+)",
                                      re.I),
                 "feed_url": "https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs",
                 "parse": parse_rippling},
    "gem": {"detect": re.compile(r"https?://jobs\.gem\.com/([A-Za-z0-9_-]+)", re.I),
            "feed_url": "https://api.gem.com/job_board/v0/{slug}/job_posts/", "parse": parse_gem},
    "pinpoint": {"detect": re.compile(rf"https?://{_LABEL}\.pinpointhq\.com(?:[/?#]|$)", re.I),
                 "feed_url": "https://{slug}.pinpointhq.com/postings.json", "parse": parse_pinpoint},
    "sensehq": {"detect": re.compile(r"https?://([a-z0-9](?:[a-z0-9-]*[a-z0-9])?)\.sensehq\.com/careers", re.I),
            "feed_url": "https://{slug}.sensehq.com/careers?pageSize=1000", "parse": parse_sensehq},
    "deel": {"detect": re.compile(r"https?://jobs\.deel\.com/(?:job-boards/)?((?!_next\b|api\b|job-boards\b)[A-Za-z0-9][A-Za-z0-9_-]*)", re.I),
            "feed_url": "https://jobs.deel.com/{slug}/llms.txt", "parse": parse_deel},
    "gupy": {"detect": re.compile(r"https?://(?!(?:www|portal|app|api|login|help|blog|statics|attachments|front-statics-assets)\.)([a-z0-9](?:[a-z0-9-]*[a-z0-9])?)\.gupy\.io(?:[/?#]|$)", re.I),
            "feed_url": "https://{slug}.gupy.io/", "parse": parse_gupy},
    "talentio": {"detect": re.compile(r"https?://open\.talentio\.com/r/1/c/([A-Za-z0-9_-]+/homes/\d+)", re.I),
            "feed_url": "https://open.talentio.com/r/1/c/{slug}", "parse": parse_talentio},
    # "headers": request headers the feed needs, formatted with the slug (feed_headers); sent by polite_get
    "hibob": {"detect": re.compile(r"https?://((?!www\.|app\.|api\.)[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)\.careers\.hibob\.com(?:[/?#]|$)", re.I),
              "feed_url": "https://{slug}.careers.hibob.com/api/job-ad", "parse": parse_hibob,
              "headers": {"companyIdentifier": "{slug}", "Accept": "application/json"}},
}

_BOARD = {
    "personio": "https://{slug}.jobs.personio.{tld}/",
    "breezy": "https://{slug}.breezy.hr/",
    "bamboohr": "https://{slug}.bamboohr.com/careers",
    "rippling": "https://ats.rippling.com/{slug}/jobs",
    "gem": "https://jobs.gem.com/{slug}",
    "pinpoint": "https://{slug}.pinpointhq.com/",
    "sensehq": "https://{slug}.sensehq.com/careers",
    "deel": "https://jobs.deel.com/{slug}",
    "gupy": "https://{slug}.gupy.io/",
    "talentio": "https://open.talentio.com/r/1/c/{slug}",
    "hibob": "https://{slug}.careers.hibob.com/",
}


def detect_vendor(url: str) -> tuple[str, str] | None:
    """(vendor, slug) for a careers URL on a supported vendor, else None."""
    for name, v in VENDORS.items():
        m = v["detect"].search(url or "")
        if not m:
            continue
        slug = m.group(1).lower() if name != "rippling" else m.group(1)
        if slug.lower() in _NOT_VENDOR_HOST or (name == "rippling" and slug.lower() in {"api", "en-us"}):
            continue
        if name == "personio" and m.group(2).lower() == "com":
            slug += ":com"
        return name, slug
    return None


def _fmt(template: str, slug: str) -> str:
    slug, _, tld = slug.partition(":")
    return template.format(slug=slug, tld=tld or "de")


def feed_url(vendor: str, slug: str) -> str:
    return _fmt(VENDORS[vendor]["feed_url"], slug)


def feed_headers(vendor: str, slug: str) -> dict:
    """Extra request headers the vendor's feed needs (e.g. HiBob's tenant selector), {} for most vendors."""
    return {k: _fmt(v, slug) for k, v in (VENDORS[vendor].get("headers") or {}).items()}


def board_url(vendor: str, slug: str) -> str:
    return _fmt(_BOARD[vendor], slug)


def parse(vendor: str, body: str, slug: str = "") -> list[dict]:
    return VENDORS[vendor]["parse"](body, slug.partition(":")[0])
