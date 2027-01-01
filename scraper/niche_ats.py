"""niche_ats: pure readers for small ATS vendors that publish a no-auth public feed.

No network and no import of scraper.py: callers fetch `feed_url(vendor, slug)` (honest UA, robots
checked via crawl_policy) and hand the response text to `VENDORS[vendor]["parse"](body, slug)`.

Every parser returns records {title, url, location, posted_at, description, job_id, company} and never
invents a field: an item without a title or its own URL is skipped, an absent field is "".

Verified live 2026-12 (robots allow, honest UA answered): Personio, Breezy, BambooHR, Rippling, Gem,
Pinpoint. Dropped: Teamtailor (tenant robots.txt is `Disallow: /`), Freshteam (robots disallows the
JSON path), Join/Homerun/Jobvite (no public no-auth JSON/XML feed found)."""
from __future__ import annotations

import json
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
}

_BOARD = {
    "personio": "https://{slug}.jobs.personio.{tld}/",
    "breezy": "https://{slug}.breezy.hr/",
    "bamboohr": "https://{slug}.bamboohr.com/careers",
    "rippling": "https://ats.rippling.com/{slug}/jobs",
    "gem": "https://jobs.gem.com/{slug}",
    "pinpoint": "https://{slug}.pinpointhq.com/",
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


def board_url(vendor: str, slug: str) -> str:
    return _fmt(_BOARD[vendor], slug)


def parse(vendor: str, body: str, slug: str = "") -> list[dict]:
    return VENDORS[vendor]["parse"](body, slug.partition(":")[0])
