"""Campaign and persona deep links (D3, #445): one place that builds, checks and reads them.

A reel, a DM, a creator post or an ad should land the person on exactly the roles and view it
promised, before they sign up, and that promise should survive sign-up. A link therefore
carries two things:

  * UTM parameters, in the naming convention of master plan chapter 11.5, so PostHog can read
    the funnel by reel (11.6). Never personal data in a URL.
  * The visitor's INTENT: place, city, field, level, visa, company, q, view. The public hub
    pages (/jobs, /map) are the landing for signed-out visitors, so the link's path is the most
    specific hub for that intent, and every key also rides in the query string. The hubs pass
    the query on to their "open in Employed" links (carry()), and the app keeps the intent until
    the first feed after sign-up, where it is applied once as filter chips (src/app.js,
    applyLandingIntent).

Build links with scripts/marketing/utm_link.py (it can also check the hub is live and record
the link in docs/marketing/utm-registry.csv). Agents writing reels or campaigns must use it
rather than typing URLs (docs/marketing/utm-links.md).
"""
from __future__ import annotations

import html
import re
from urllib.parse import parse_qsl, urlencode, urlsplit

BASE = "https://jobs.guaqai.me"

# Chapter 11.5. `seo` is what the blog and hub CTAs already carry.
SOURCES = ("sp_auto_dm", "ig_bio", "ig_story", "cr", "amb", "wa", "tg", "blog", "email", "qr",
           "ph", "hn", "rd", "meta", "isa", "seo")
MEDIUMS = ("reel", "story", "dm", "bio", "post", "channel", "qr", "ad", "email", "hub")
CAMPAIGN_RE = re.compile(r"^l[1-9]_[a-z0-9]{2,20}_\d{4}$")          # {lane}_{pillar}_{yymm}
CONTENT_RE = re.compile(r"^(R\d{3}(-s[1-3])?|CR-\d{3}-A\d{2}|AM-\d{3}|CL-\d{3}|PT-\d{3})$")
TERM_RE = re.compile(r"^[a-z0-9_]{1,32}$")
UTM_KEYS = ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term")
# Comment keywords (11.4): one per reel, so the keyword equals the segment.
KEYWORDS = ("batch", "check", "plan", "opt", "sponsor", "campus")

# Mediums that mean "arrived from a short video or its DM", for the map-first hero (D3 option b).
REEL_MEDIUMS = ("reel", "story", "dm", "bio")
REEL_SOURCES = ("sp_auto_dm", "ig_bio", "ig_story", "cr", "amb", "meta")

INTENT_KEYS = ("place", "city", "field", "level", "visa", "company", "q", "view")
LEVELS = ("internship", "new_grad", "entry", "experienced")
VIEWS = ("cards", "table", "map", "swipe")
SURFACES = ("auto", "map", "jobs", "home", "campus")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")
_UTM_CHARS = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_FREE = re.compile(r"^[a-z0-9][a-z0-9 .&+-]{0,60}$")
_PII = (re.compile(r"@"), re.compile(r"\d{7,}"), re.compile(r"https?:", re.I))


def is_reel(params: dict) -> bool:
    """Reel or DM traffic: what option (b) shows the map-first hero to."""
    return (str(params.get("utm_medium") or "").lower() in REEL_MEDIUMS
            or str(params.get("utm_source") or "").lower() in REEL_SOURCES)


def _pii(v: str) -> bool:
    return any(p.search(v) for p in _PII)


def validate(utm: dict | None = None, intent: dict | None = None, strict: bool = True) -> list[str]:
    """Problems with a link's parameters, as readable sentences. Empty list: the link is good.
    strict=False accepts sources and mediums outside the convention (reading old links)."""
    errs = []
    utm, intent = utm or {}, intent or {}
    for k, v in utm.items():
        if not _UTM_CHARS.match(str(v)):
            errs.append(f"{k} {v!r} may only use letters, digits, dash, dot and underscore")
    for k, v in list(utm.items()) + list(intent.items()):
        if _pii(str(v)):
            errs.append(f"{k} looks like personal data or a URL ({v!r}); never put either in a link")
    src, med = utm.get("utm_source"), utm.get("utm_medium")
    if utm and not src:
        errs.append("utm_source is required")
    if strict and src and src not in SOURCES:
        errs.append(f"utm_source {src!r} is not in the convention: {', '.join(SOURCES)}")
    if strict and med and med not in MEDIUMS:
        errs.append(f"utm_medium {med!r} is not in the convention: {', '.join(MEDIUMS)}")
    if src == "sp_auto_dm" and med and med != "dm":
        errs.append("DM links keep utm_source=sp_auto_dm with utm_medium=dm")
    c = utm.get("utm_campaign")
    if c and not CAMPAIGN_RE.match(c):
        errs.append(f"utm_campaign {c!r} must be lane_pillar_yymm, e.g. l2_batch_2612")
    ct = utm.get("utm_content")
    if ct and not CONTENT_RE.match(ct):
        errs.append(f"utm_content {ct!r} must be R###, R###-s1..s3, CR-###-A##, AM-###, CL-### or PT-###")
    t = utm.get("utm_term")
    if t and not TERM_RE.match(t):
        errs.append(f"utm_term {t!r} must be one lower-case keyword")
    for k, v in intent.items():
        if k not in INTENT_KEYS:
            errs.append(f"unknown intent key {k!r}: use {', '.join(INTENT_KEYS)}")
            continue
        v = str(v)
        if k == "level" and v not in LEVELS:
            errs.append(f"level must be one of {', '.join(LEVELS)}")
        elif k == "view" and v not in VIEWS:
            errs.append(f"view must be one of {', '.join(VIEWS)}")
        elif k == "visa" and v != "1":
            errs.append("visa is 1 (roles that state sponsorship) or left out")
        elif k in ("place", "city", "field") and not _SLUG.match(v):
            errs.append(f"{k} must be a lower-case slug like the hub URLs ({v!r})")
        elif k in ("company", "q") and not _FREE.match(v):
            errs.append(f"{k} must be lower case, letters, digits and spaces ({v!r})")
    return errs


def candidates(intent: dict, surface: str = "auto") -> list[str]:
    """Landing paths for an intent, most specific first. A hub exists only while it has enough
    live roles, so utm_link.py --check walks this list and keeps the first that answers."""
    i = intent or {}
    place, city, field = i.get("place"), i.get("city"), i.get("field")
    entry = i.get("level") in ("entry", "new_grad")
    visa = i.get("visa") == "1"
    if surface == "home":
        return ["/"]
    if surface == "campus":
        return ["/campus"]
    out = []
    if surface == "map" or (surface == "auto" and i.get("view") == "map"):
        if place:
            if visa:
                out.append(f"/map/visa-sponsorship/{place}")
            if city and entry:
                out.append(f"/map/{place}/{city}/entry-level")
            if entry:
                out.append(f"/map/entry-level/{place}")
            if city and field:
                out.append(f"/map/{place}/{city}/{field}")
            if city:
                out.append(f"/map/{place}/{city}")
            if field:
                out.append(f"/map/{place}/{field}")
            out.append(f"/map/{place}")
        out.append("/map")
        return out
    if place:
        if visa:
            out.append(f"/jobs/visa-sponsorship/{place}")
        if entry:
            out.append(f"/jobs/entry-level/{place}")
        if field:
            out.append(f"/jobs/{place}/{field}")
        out.append(f"/jobs/{place}")
    out.append("/jobs")
    return out


def query(utm: dict | None = None, intent: dict | None = None) -> str:
    """The query string: UTM first (in convention order), then the intent keys in a fixed order."""
    pairs = [(k, (utm or {})[k]) for k in UTM_KEYS if (utm or {}).get(k)]
    pairs += [(k, str((intent or {})[k])) for k in INTENT_KEYS if (intent or {}).get(k) not in (None, "")]
    return urlencode(pairs)


def build(utm: dict | None = None, intent: dict | None = None, surface: str = "auto",
          base: str = BASE, path: str | None = None) -> str:
    """One link. Raises ValueError listing every problem, so a bad link is never produced."""
    errs = validate(utm, intent)
    if surface not in SURFACES:
        errs.append(f"surface must be one of {', '.join(SURFACES)}")
    if errs:
        raise ValueError("; ".join(errs))
    p = path or candidates(intent or {}, surface)[0]
    q = query(utm, intent)
    return base.rstrip("/") + p + ("?" + q if q else "")


def parse(url: str) -> dict:
    """Read a link back: its path, UTM, intent, anything else, and what is wrong with it."""
    s = urlsplit(url)
    utm, intent, other = {}, {}, {}
    for k, v in parse_qsl(s.query, keep_blank_values=False):
        (utm if k in UTM_KEYS else intent if k in INTENT_KEYS else other)[k] = v
    return {"path": s.path or "/", "utm": utm, "intent": intent, "other": other,
            "reel": is_reel(utm), "errors": validate(utm, intent, strict=False)}


# --- hub pages: pass the visitor's link on --------------------------------------------------

_CARRY_RE = re.compile(r'href="([^"]*)"(\s+data-carry)')


def carry_params(raw_query: str) -> list[tuple[str, str]]:
    """The UTM and intent pairs of an incoming request worth passing on, cleaned. Anything that
    fails validation (personal data, junk) is dropped, never echoed into a page."""
    out = []
    for k, v in parse_qsl(raw_query or "", keep_blank_values=False):
        if k not in UTM_KEYS and k not in INTENT_KEYS:
            continue
        v = v.strip()[:64]
        if k in UTM_KEYS:
            # Checked one key at a time, so the source is stood in for: a lone medium is fine here.
            bad = validate({"utm_source": "seo", k: v}, None, strict=False)
        else:
            bad = validate(None, {k: v}, strict=False)
        if bad:
            continue
        out.append((k, v))
    return out


def carry(page_html: str, raw_query: str) -> str:
    """Append the request's UTM and intent to every link marked data-carry, without overriding a
    key the link already sets (the hub's own place or field wins over a stale one)."""
    pairs = carry_params(raw_query)
    if not pairs:
        return page_html

    def one(m):
        href = html.unescape(m.group(1))
        s = urlsplit(href)
        have = {k for k, _ in parse_qsl(s.query)}
        if any(k.startswith("utm_") for k in have):
            # The page's default attribution (utm_source=seo) gives way to the visitor's real one.
            kept = [(k, v) for k, v in parse_qsl(s.query) if not k.startswith("utm_")]
            have = {k for k, _ in kept}
        else:
            kept = parse_qsl(s.query)
        extra = [(k, v) for k, v in pairs if k not in have]
        q = urlencode(kept + extra)
        new = s.path + ("?" + q if q else "") + (("#" + s.fragment) if s.fragment else "")
        return f'href="{html.escape(new, quote=True)}"{m.group(2)}'

    return _CARRY_RE.sub(one, page_html)


def intent_query(spec: dict, places: dict, fields: dict | None = None) -> str:
    """The intent a hub page stands for, as a query string for its 'open in Employed' link:
    a /map/visa-sponsorship/india page sends place=india&visa=1 on, so sign-up lands there."""
    pairs = []
    sc = spec.get("scope")
    if sc and sc in places:
        pairs.append(("place", places[sc][0]))
    if spec.get("city"):
        pairs.append(("city", spec["city"]))
    f = spec.get("field")
    if f and fields and f in fields:
        pairs.append(("field", fields[f][0]))
    if spec.get("kind") in ("entry", "centry", "gfield"):
        pairs.append(("level", "entry"))
    if spec.get("kind") in ("visa", "vfield"):
        pairs.append(("visa", "1"))
    co = str(spec.get("company") or "").strip().lower()
    if co and _FREE.match(co) and not _pii(co):
        pairs.append(("company", co))
    return urlencode(pairs)
