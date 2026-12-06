#!/usr/bin/env python3
"""Tailor a one-page résumé for one posting, from career-kb, with no model calls.

    python jobhunt/tailor.py --title "Inference Engineer" --company Acme --jd jd.md --out packet/ \
        [--geo india|us|uk|eu|remote] [--work-mode remote|onsite] [--track ml-infra] [--overrides o.yaml] [--reviewed]

Writes resume.html, resume.pdf, resume.txt (what an ATS parser sees), answers.json and report.json
(track, keyword coverage, gaps, bullets used, gate verdict). Exit code 0 = gate passed, 2 = held.

overrides.yaml (optional, written by the deep-tier agent after research):
    headline: "..."            summary: "..."            track: ml-infra          availability: "..."      mirror_titles: false   # keep official titles
    pin_bullets: [id, ...]     drop_bullets: [id, ...]   rewrite: {bullet_id: "new text"}
    pin_entries: [id, ...]     drop_entries: [id, ...]   extra_keywords: [..]
    sections: [open_source, experience, projects, skills, education, publications]   # section order for this posting
    title_as: "Forward Deployed Engineer"   # display the entries' titles as this role instead of the posting's own words (only functions titles.yaml allows per entry);
                                             # title_mirror_max: 3   # how many entries may change title (default config title_mirror_max)
"""
import argparse
import html
import json
import os
import re
import subprocess
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb  # noqa: E402

GRADE = {"V": 1.5, "R": 1.0, "D": 1.0, "A": 0.5, "P": 0.0}
ROW_LABEL = {"languages": "Languages", "ml_ai": "ML / AI", "backend_data": "Backend & Data", "infra": "Infra & Cloud",
             "systems_low_level": "Systems", "embedded_hw": "Embedded & Hardware", "controls_dsp": "Controls & DSP",
             "frontend_mobile": "Frontend", "practices": "Practices"}
RESEARCHY = ("research", "ml-eng", "quant-research", "biomedical")
DEFAULT_SECTIONS = ["experience", "open_source", "projects", "skills", "education", "publications"]
NUM = re.compile(r"(?<![\w\-./])([~<>≤≥$₹]?\s?\d[\d,]*(?:\.\d+)?)(\s?(?:%|x\b|K\+?|M\+?|B\+?|TB\+?|ms\b|ns\b|µs|μs|Hz\b|km\b|Cr\b|hr?/week|pages/min|msg/s|ops/s)|\+)?")


def bold_metrics(text):
    def rep(m):
        num, unit = m.group(1), m.group(2) or ""
        digits = re.sub(r"\D", "", num)
        if not unit and "," not in num and (len(digits) < 3 or re.fullmatch(r"(19|20)\d\d", digits)):
            return m.group(0)
        return "\x01" + m.group(0) + "\x02"
    return NUM.sub(rep, text)


def esc(text, bold=True):
    t = bold_metrics(text) if bold else text
    return html.escape(t, quote=False).replace("\x01", "<b>").replace("\x02", "</b>")


def alias_map():
    amap = {}
    for tid, t in kb.tracks().items():
        amap[tid] = tid
        for a in t.get("aliases", []) or []:
            amap.setdefault(a, tid)
    return amap


def bullet_usable(b, allowed):
    if b.get("status", "ship") not in allowed:
        return False
    if "{" in b.get("text", ""):
        return False
    return all(kb.claim_status(c) in allowed + ["confirm"] or kb.claim_status(c) in allowed for c in b.get("claims", []) or [])


def score_bullet(b, tracks_ranked, jd_skills, amap, home=None, terms=None):
    anchors = kb.config().get("lead_bullets", {}).get(home, [])
    comps = (kb.entries().get(home) or {}).get("components") or []
    btracks = {amap.get(t, t) for t in b.get("tracks", [])}
    s = 0.0
    if tracks_ranked and tracks_ranked[0] in btracks:
        s += 3.0
    s += 1.2 * sum(1 for t in tracks_ranked[1:] if t in btracks)
    hits = [sid for sid, meta in jd_skills.items() if kb.text_has(b["text"], kb.skills()[sid]["forms"])]
    s += min(3, len(hits)) * 2.0
    if terms:                                   # words and phrases this posting shares with the bullet (beyond the skills list)
        s += min(4.0, sum(terms[t] for t in kb.term_hits(b["text"], terms)))
    s += GRADE.get(b.get("grade", "R"), 0.5)
    if re.search(r"\d", b["text"]):
        s += 1.0
    if b["id"] in anchors:
        s += 4.0 - anchors.index(b["id"])
    if comps and b.get("component") == comps[0]:
        s += 1.0
    return s, hits


DANGLING = re.compile(r"^(?:\W*)(?:(?:\w+ed|\w+t) (?:it|them|this)\b|(?:benchmarked|validated|published|packaged|shipped|deployed|implemented) (?:on|as|in|with|it)\b)|\b(?:the same (?:server|system|pipeline|service|work)|from this work)\b", re.I)


def context_warnings(model):
    """Selected bullets that still open with a dangling reference (no subject on the page): fix with `standalone` in bullets.yaml or an override rewrite."""
    bad = []
    for sec in model["sections"].values():
        for it in sec:
            for b in it["bullets"]:
                if DANGLING.search(b["text"]):
                    bad.append(b["id"])
    return bad


def months(dates):
    end, start = kb.date_key(dates)
    conv = lambda v: (v // 100) * 12 + (v % 100) if v and v != 999999 else (2100 * 12 if v == 999999 else 0)
    return conv(start), conv(end)


def drop_concurrent(exp, entry_score, limit):
    """Keep at most `limit` experience entries overlapping at any month; drop the weakest extra."""
    kept = []
    for eid in sorted(exp, key=lambda e: -entry_score(e)):
        s0, e0 = months(kb.entry_facts(eid)["dates"])
        clash = [k for k in kept if not (months(kb.entry_facts(k)["dates"])[1] < s0 or months(kb.entry_facts(k)["dates"])[0] > e0)]
        if s0 and len(clash) >= limit:
            continue
        kept.append(eid)
    return kept


def near_duplicate(a, b):
    ta, tb = set(re.findall(r"[a-z0-9]{4,}", a.lower())), set(re.findall(r"[a-z0-9]{4,}", b.lower()))
    if len(ta & tb) / max(1, min(len(ta), len(tb))) > 0.6:
        return True
    # the same result told twice: two bullets that share two or more of the same figures ("~4 s", "800 ms", "30%")
    na, nb = (set(re.findall(r"\d[\d,.]*\s?(?:%|ms|ns|x|×|K|M|TB|GB|s\b)", t)) for t in (a, b))
    return len({re.sub(r"\s", "", x) for x in na} & {re.sub(r"\s", "", x) for x in nb}) >= 2


def choose(args, ov):
    cfg = kb.config()["resume"]
    allowed = cfg["claims_allowed_reviewed" if args.reviewed else "claims_allowed_unattended"]
    jd = open(args.jd, encoding="utf-8").read() if args.jd else ""
    jd_all = args.title + "\n" + jd + "\n" + " ".join(ov.get("extra_keywords", []))
    jd_skills = kb.find_skills(jd_all)
    terms, term_gaps = kb.jd_terms(jd_all)
    tracks_ranked = [ov["track"]] if ov.get("track") else ([args.track] if args.track else [])
    tracks_ranked += [t for t in kb.pick_tracks(args.title, jd) if t not in tracks_ranked]
    tracks_ranked = tracks_ranked[:3]
    track = kb.tracks()[tracks_ranked[0]]
    amap = alias_map()
    entries = kb.entries()

    by_entry = {}
    for b in kb.bullets():
        if b["id"] in ov.get("drop_bullets", []) or not bullet_usable(b, allowed):
            continue
        b = dict(b)
        if b["id"] in ov.get("rewrite", {}):
            b["text"] = ov["rewrite"][b["id"]]
        elif b.get("standalone"):
            b["text"] = b["standalone"]          # follow-on bullets read right on their own ("it", "the same server", "Published as" are fixed here)
        home = b.get("employer_default") or b["entry"]
        if home not in entries or home in ov.get("drop_entries", []):
            continue
        b["_score"], b["_hits"] = score_bullet(b, tracks_ranked, jd_skills, amap, home, terms)
        pins = ov.get("pin_bullets", [])
        if b["id"] in pins:                      # pinned bullets lead their entry, in the order the override lists them
            b["_score"] += 100 + 10 * (len(pins) - pins.index(b["id"]))
        by_entry.setdefault(home, []).append(b)
    for eid, bl in by_entry.items():
        bl.sort(key=lambda x: -x["_score"])
        kept = []
        for b in bl:
            if not any(near_duplicate(b["text"], k["text"]) or (b.get("variant_group") and b.get("variant_group") == k.get("variant_group")) for k in kept):
                kept.append(b)
        anchor = next((b for a in kb.config().get("lead_bullets", {}).get(eid, []) for b in kept if b["id"] == a), None)
        if anchor and not any(b["_score"] >= 100 for b in kept):
            kept.remove(anchor)
            kept.insert(0, anchor)
        by_entry[eid] = kept

    lead, support = track.get("lead", []) or [], track.get("support", []) or []

    def entry_score(eid):
        e = entries[eid]
        s = float(e.get("weight") or 3)
        if eid in lead:
            s += max(3, 7 - lead.index(eid))
        elif eid in support:
            s += 2
        top = by_entry.get(eid, [])[:3]
        s += sum(b["_score"] for b in top) / 3.0 if top else -50
        if eid in ov.get("pin_entries", []):
            s += 100
        return s

    def cap(eid, rank):
        n = cfg["bullets_per_entry"]
        return n["lead"] if (eid in lead or rank == 0) else (n["support"] if (eid in support or rank < 3) else n["minor"])

    pool = [eid for eid in by_entry if entries[eid].get("status") != "dormant" or eid in ov.get("pin_entries", [])]   # an override may pin a dormant entry back onto the page
    exp = sorted([e for e in pool if entries[e].get("section") == "experience"], key=lambda e: -entry_score(e))
    exp = exp[: cfg["max_experience_entries"]]
    proj = sorted([e for e in pool if entries[e].get("section") == "projects"], key=lambda e: -entry_score(e))[: cfg["max_projects"]]
    res_n = 2 if tracks_ranked[0] in RESEARCHY else (1 if any(t in RESEARCHY for t in tracks_ranked[1:2]) else 0)
    res_n = max(res_n, min(3, len([e for e in ov.get("pin_entries", []) if e in pool and entries[e].get("section") == "research"])))   # pinned research entries always get a slot
    res = sorted([e for e in pool if entries[e].get("section") == "research"], key=lambda e: -entry_score(e))[:res_n]
    exp = drop_concurrent(exp, entry_score, cfg["max_concurrent_visible"])
    oss = ["oss"] if "oss" in pool else []

    model = {"tracks": tracks_ranked, "jd_skills": jd_skills, "allowed": allowed, "sections": {}, "spare": [], "terms": terms, "term_gaps": term_gaps}
    for name, ids in (("experience", exp), ("projects", proj), ("research", res), ("open_source", oss)):
        items = []
        for rank, eid in enumerate(ids):
            n = cap(eid, rank) if name == "experience" else (3 if name == "open_source" else (2 if eid in lead else 1))
            bl = by_entry[eid]
            items.append({"eid": eid, "score": entry_score(eid), "bullets": bl[:n]})
            model["spare"] += [(eid, b) for b in bl[n:n + 2]]
        model["sections"][name] = items
    exp_items = model["sections"]["experience"]
    exp_items.sort(key=lambda it: kb.date_key(kb.entry_facts(it["eid"])["dates"]), reverse=True)
    model["spare"].sort(key=lambda p: -p[1]["_score"])
    fam_order = (cfg.get("section_order_by_family") or {}).get(kb.role_family(args.title) or "")
    order = [s for s in (ov.get("sections") or fam_order or track.get("sections") or DEFAULT_SECTIONS) if s != "summary_optional"]
    seen, final = set(), []
    for s in order + DEFAULT_SECTIONS:
        s = "publications" if s in ("patents", "honours") else s
        if s not in seen:
            seen.add(s)
            final.append(s)
    if "research" not in final and res:
        final.insert(final.index("experience") + 1, "research")
    model["order"] = final
    model["track_obj"] = track
    return model


def skills_rows(model):
    cfg = kb.config()["resume"]
    sk, jd = kb.skills(), model["jd_skills"]
    page_text = " ".join(b["text"] for sec in model["sections"].values() for it in sec for b in it["bullets"])
    rows = {}
    for sid, meta in sk.items():
        in_jd = sid in jd
        if not (meta["level"] in cfg["skill_levels_always"] or (in_jd and meta["level"] in cfg["skill_levels_if_in_jd"])):
            continue
        form = jd[sid]["form"] if in_jd else meta["forms"][0]
        rank = (0 if in_jd else 1, 0 if meta["level"] == "expert" else 1, 0 if kb.text_has(page_text, meta["forms"]) else 1)
        rows.setdefault(meta["category"], []).append((rank, form, sid))
    scored = sorted(rows.items(), key=lambda kv: (-sum(1 for r in kv[1] if r[0][0] == 0), -len(kv[1])))
    out, overflow = [], []
    for i, (cat, items) in enumerate(scored):
        items.sort()
        if i < cfg["skills_rows"]:
            picked, width = [], 0
            for rank, form, sid in items:
                if rank[0] == 0 or width + len(form) < 100:
                    picked.append(form)
                    width += len(form) + 2
            out.append((ROW_LABEL.get(cat, cat), picked))
        else:
            overflow += [form for rank, form, sid in items if rank[0] == 0]
    if overflow and out:
        out[-1][1].extend(overflow)
    return out


def coverage(model, page_text):
    sk, jd = kb.skills(), model["jd_skills"]
    cfg = kb.config()["resume"]
    evidenced, on_page, missing, no_evidence = [], [], [], []
    for sid, hit in jd.items():
        ok_level = sk[sid]["level"] in cfg["skill_levels_always"] + cfg["skill_levels_if_in_jd"]
        if not ok_level:
            no_evidence.append(hit["form"])
            continue
        evidenced.append(hit["form"])
        (on_page if kb.text_has(page_text, sk[sid]["forms"] + [hit["form"]]) else missing).append(hit["form"])
    return {"jd_keywords_evidenced": evidenced, "on_page": on_page, "missing_with_evidence": missing,
            "jd_keywords_without_evidence": no_evidence,
            "coverage": round(len(on_page) / len(evidenced), 3) if evidenced else 1.0,
            # share of every keyword recognised in the posting that the page carries: the number an ATS keyword filter sees
            "jd_match": round(len(on_page) / (len(evidenced) + len(no_evidence)), 3) if (evidenced or no_evidence) else None}


CSS = """
@page { size: %(page)s; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
/* no ligatures: a parser that does not expand the "ffi" glyph reads "Officer" as "O?cer" and misses the keyword */
body { font-variant-ligatures: none; font-feature-settings: "liga" 0, "clig" 0, "dlig" 0; font-kerning: normal;
       font-family: Carlito, Calibri, 'Helvetica Neue', Arial, sans-serif; font-size: %(pt)spt; line-height: 1.19; color: #111; }
#page { width: %(w)smm; padding: %(mv)smm %(mh)smm; }
h1 { font-size: 21pt; margin: 0; text-align: center; letter-spacing: .3px; font-weight: 700; }
.contact, .headline, .avail { text-align: center; margin: 1px 0; }
.contact a { color: #111; text-decoration: none; }
.headline { font-weight: 700; font-size: 10.6pt; margin-top: 2px; }
.avail { font-style: italic; font-size: 9pt; color: #333; }
.summary { margin: 4px 0 0; text-align: justify; }
h2 { font-size: 10.4pt; text-transform: uppercase; letter-spacing: .7px; border-bottom: .8px solid #222; margin: 6.5px 0 2.5px; padding-bottom: 1px; }
.row { display: flex; justify-content: space-between; gap: 10px; }
.row .l { flex: 1; } .row .r { white-space: nowrap; text-align: right; }
.t { font-weight: 700; } .o { font-style: italic; }
.item { margin-top: 3px; }
ul { margin: 1px 0 0 0; padding-left: 13px; }
li { margin: 0 0 .6px 0; text-align: justify; }
.sk b { font-weight: 700; }
p { margin: 0 0 1px; }
"""


def build_html(model, args, ov, rows):
    cfg, prof = kb.config(), kb.config()["profile"]
    rc = cfg["resume"]
    page = rc["page"].get(args.geo, rc["page"]["default"])
    w, h = (210, 297) if page == "A4" else (215.9, 279.4)
    mh, mv = 11.5, 9.5
    bold = rc.get("bold_metrics", True)
    css = CSS % {"page": page, "pt": rc["font_pt"], "w": w, "mh": mh, "mv": mv}
    # Links are printed as the address itself: a parser that ignores PDF link annotations still reads the URL, and a person can see where it goes.
    show = [k for k in prof["links"] if k != "ORCID" or model["tracks"][0] in RESEARCHY]
    links = " | ".join('<a href="%s">%s</a>' % (html.escape(prof["links"][k]), html.escape(re.sub(r"^https?://(www\.)?", "", prof["links"][k]).rstrip("/"))) for k in show)
    track = model["track_obj"]
    pref = {"ml_ai": 3, "systems_low_level": 3, "infra": 2, "backend_data": 2, "embedded_hw": 2, "controls_dsp": 2}
    top_sk = [v["form"] for k, v in sorted(model["jd_skills"].items(), key=lambda kv: -(kv[1]["count"] + 2 * pref.get(kb.skills()[kv[0]]["category"], 0)))
              if kb.skills()[k]["level"] in rc["skill_levels_always"] and kb.skills()[k]["category"] in pref][:2]
    clean_title = re.sub(r"\s*[\(\[][^)\]]*[\)\]]\s*$", "", args.title).strip()
    top_sk = [f for f in top_sk if model["jd_skills"].get(next((k for k, v in model["jd_skills"].items() if v["form"] == f), ""), {}).get("count", 0) >= 2]
    headline = ov.get("headline") or " · ".join([clean_title] + top_sk)
    avail_key = "remote_contractor" if args.work_mode == "contractor" else ("remote" if args.work_mode == "remote" else ("onsite_india" if args.geo == "india" else "onsite_abroad"))
    parts = ['<div id="page">', "<h1>%s</h1>" % html.escape(prof["name"]),
             '<div class="contact">%s | <a href="mailto:%s">%s</a> | %s</div>' % (html.escape(prof["phone"]), prof["email"], prof["email"], links),
             '<div class="headline">%s</div>' % html.escape(headline),
             '<div class="avail">%s · %s</div>' % (html.escape(prof["location_line"]), html.escape(ov.get("availability") or prof["availability"][avail_key]))]   # override: a city other than the default
    fam_summary = (cfg.get("summaries_by_family") or {}).get(kb.role_family(args.title) or "")
    summary = ov.get("summary") or ((fam_summary or cfg.get("summaries", {}).get(model["tracks"][0]) or track.get("summary")) if rc.get("summary") else None)
    if summary:
        parts.append('<p class="summary">%s</p>' % esc(summary, bold))

    def ul(bl):
        return "<ul>" + "".join("<li>%s</li>" % esc(b["text"], bold) for b in bl) + "</ul>"

    for sec in model["order"]:
        if sec == "experience" and model["sections"]["experience"]:
            parts.append("<h2>Experience</h2>")
            cands = []
            for it in model["sections"]["experience"]:
                f0 = kb.entry_facts(it["eid"])
                sh, off, why = kb.display_title(it["eid"], ov.get("title_as") or args.title, f0["title"])
                if sh != off:
                    cands.append((-(it.get("score") or 0), it["eid"]))
            cap = 0 if ov.get("mirror_titles") is False else int(ov.get("title_mirror_max") or (kb.config().get("title_mirror_max") or 2))      # override mirror_titles: false keeps every official title
            allowed_mirror = {eid for _, eid in sorted(cands)[:cap]}      # the most relevant entries only; the rest keep their profile title
            for it in model["sections"]["experience"]:
                f = kb.entry_facts(it["eid"])
                shown, official, why = kb.display_title(it["eid"], ov.get("title_as") or args.title, f["title"])
                if shown != official and it["eid"] not in allowed_mirror:
                    shown, why = official, "profile title kept (mirror cap of %d reached)" % cap
                model.setdefault("titles_shown", {})[it["eid"]] = {"shown": shown, "official": official, "why": why}
                f = dict(f, title=shown)
                parts.append('<div class="item"><div class="row"><span class="l t">%s</span><span class="r">%s</span></div>'
                             '<div class="row"><span class="l o">%s</span><span class="r o">%s</span></div>%s</div>'
                             % (html.escape(f["title"] or ""), html.escape(f["dates"] or ""), html.escape(f["org"] or ""),
                                html.escape(f["location"] or ""), ul(it["bullets"])))
        elif sec == "open_source" and model["sections"]["open_source"]:
            it = model["sections"]["open_source"][0]
            if it["bullets"]:
                parts.append("<h2>Open Source</h2>" + ul(it["bullets"]))
        elif sec in ("projects", "research") and model["sections"][sec]:
            parts.append("<h2>%s</h2>" % ("Projects" if sec == "projects" else "Research"))
            for it in model["sections"][sec]:
                e = kb.entries()[it["eid"]]
                title = e["title"] if isinstance(e.get("title"), str) else kb.entry_facts(it["eid"])["title"] or e.get("org", "")
                parts.append('<div class="item"><div class="row"><span class="l t">%s</span></div>%s</div>' % (html.escape(title), ul(it["bullets"])))
        elif sec == "skills" and rows:
            parts.append("<h2>Skills</h2>" + "".join('<p class="sk"><b>%s:</b> %s</p>' % (html.escape(lbl), html.escape(", ".join(vals))) for lbl, vals in rows))
        elif sec == "education":
            ed = prof["education"]
            parts.append('<h2>Education</h2><div class="row"><span class="l t">%s</span><span class="r">%s</span></div><p>%s</p>'
                         % (html.escape(ed["school"]), html.escape(ed["dates"]), html.escape(ed["degree"])))
        elif sec == "publications":
            parts.append("<h2>Publications, Patents &amp; Honours</h2>" + "<ul>" + "".join("<li>%s</li>" % esc(c, False) for c in prof["credentials"]) + "</ul>")
    parts.append("</div>")
    doc = "<!doctype html><html><head><meta charset='utf-8'><title>%s - Resume</title><style>%s</style></head><body>%s</body></html>" % (
        html.escape(prof["name"]), css, "".join(parts))
    return doc, {"format": page, "inner_h_mm": h}


def render(doc, out_dir, meta):
    hp, pp = os.path.join(out_dir, "resume.html"), os.path.join(out_dir, "resume.pdf")
    with open(hp, "w", encoding="utf-8") as f:
        f.write(doc)
    r = subprocess.run(["node", os.path.join(kb.HERE, "render.js"), hp, pp, meta["format"], str(meta["inner_h_mm"])],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError("render failed: " + r.stderr[-400:])
    return json.loads(r.stdout.strip().splitlines()[-1])


def count_bullets(model):
    return [(sec, i, j, b) for sec, items in model["sections"].items() for i, it in enumerate(items) for j, b in enumerate(it["bullets"])]


def fit(model, args, ov):
    """Shrink until one page, then top up while it still fits."""
    out = args.out
    m = None
    for _ in range(40):
        rows = skills_rows(model)
        doc, meta = build_html(model, args, ov, rows)
        m = render(doc, out, meta)
        if m["fill"] <= 1.0:
            break
        primary = model["tracks"][0]
        top2 = {it["eid"] for it in sorted(model["sections"]["experience"], key=lambda it: -it["score"])[:2]}

        def prio(sec, i, j, b):
            eid = model["sections"][sec][i]["eid"]
            if sec == "experience":
                bonus = [1000, 22 if eid in top2 else 6, 9 if eid in top2 else 2]
            elif sec == "open_source":
                bonus = [1000 if primary == "ml-infra" else 12, 10 if primary == "ml-infra" else 4, 1]
            elif sec == "projects":
                bonus = [1000 if i == 0 else 4, 0]
            else:
                bonus = [1000 if primary in RESEARCHY and i == 0 else 5, 1]
            return b["_score"] + (bonus[j] if j < len(bonus) else 0)
        cands = [(prio(sec, i, j, b), sec, i, j) for sec, i, j, b in count_bullets(model)]
        cands = [c for c in cands if c[0] < 900]
        if cands:
            _, sec, i, j = min(cands)
            it = model["sections"][sec][i]
            dropped = it["bullets"].pop(j)
            model["spare"].insert(0, (it["eid"], dropped))
            if not it["bullets"]:
                model["sections"][sec].pop(i)
            continue
        if len(model["sections"]["experience"]) > 2:
            model["sections"]["experience"].remove(min(model["sections"]["experience"], key=lambda it: it["score"]))
            continue
        break
    tries = 0
    exp_rank = {it["eid"]: r for r, it in enumerate(sorted(model["sections"]["experience"], key=lambda it: -it["score"]))}
    model["spare"].sort(key=lambda p: (exp_rank.get(p[0], 9), -p[1]["_score"]))
    while m and m["fill"] < 0.965 and model["spare"] and tries < 8:
        tries += 1
        eid, b = model["spare"].pop(0)
        target = next((it for items in model["sections"].values() for it in items if it["eid"] == eid), None)
        if not target or any(near_duplicate(b["text"], x["text"]) for x in target["bullets"]):
            continue
        target["bullets"].append(b)
        rows = skills_rows(model)
        doc, meta = build_html(model, args, ov, rows)
        m2 = render(doc, out, meta)
        if m2["fill"] > 1.0:
            target["bullets"].pop()
            continue
        m = m2
    rows = skills_rows(model)
    doc, meta = build_html(model, args, ov, rows)
    return render(doc, out, meta)


def answers_json(args):
    a = kb.answers()
    prof = kb.config()["profile"]
    wa = a.get("work_authorization") or {}
    country = {"india": "india", "us": "united_states", "uk": "united_kingdom", "ca": "canada", "sg": "singapore", "au": "australia"}.get(args.geo)
    mode = "remote_contractor" if args.work_mode == "contractor" else ("remote" if args.work_mode == "remote" else ("onsite_india" if args.geo == "india" else "onsite_abroad"))
    kb_mode = {"remote": "remote", "remote_contractor": "remote_contractor", "onsite_abroad": "onsite_abroad"}.get(mode, "onsite_fulltime")
    return {"identity": a.get("identity"), "education": a.get("education"),
            "work_authorization": wa.get("remote_contractor") if mode == "remote_contractor" else wa.get(country) if country else {"note": "country not known: use career-kb/answers.yaml work_authorization for the posting's country"},
            "availability": (a.get("availability") or {}).get(kb_mode), "availability_line": prof["availability"][mode],
            "form_mapping": (a.get("availability") or {}).get("form_mapping"),
            "relocation": a.get("relocation"), "compensation": a.get("compensation"), "how_did_you_hear": a.get("how_did_you_hear"),
            "eeo_optional": a.get("eeo_optional"),
            "source_of_truth": "career-kb/answers.yaml (never guess a legal or demographic answer; hold the application instead)"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", required=True)
    ap.add_argument("--company", default="")
    ap.add_argument("--jd")
    ap.add_argument("--out", required=True)
    ap.add_argument("--geo", default="india")
    ap.add_argument("--work-mode", default="remote", choices=["remote", "onsite", "hybrid", "contractor"])
    ap.add_argument("--track")
    ap.add_argument("--overrides")
    ap.add_argument("--reviewed", action="store_true", help="a person will read this page before it is sent")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    ov = yaml.safe_load(open(args.overrides, encoding="utf-8")) if args.overrides else {}
    ov = dict((kb.config().get("family_overrides") or {}).get(kb.role_family(args.title) or "") or {}, **(ov or {}))

    model = choose(args, ov)
    m = fit(model, args, ov)
    pdf = os.path.join(args.out, "resume.pdf")
    txt = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True).stdout
    with open(os.path.join(args.out, "resume.txt"), "w", encoding="utf-8") as f:
        f.write(txt)
    page_text = re.sub(r"\s+", " ", txt)
    cov = coverage(model, page_text)
    gate_cfg = kb.config()["gate"]
    prof = kb.config()["profile"]
    problems = []
    if m["pages"] != gate_cfg["pages"]:
        problems.append("pages=%s" % m["pages"])
    if m["fill"] < gate_cfg["min_fill"]:
        problems.append("page only %d%% full" % round(100 * m["fill"]))
    if cov["coverage"] < gate_cfg["min_keyword_coverage"]:
        problems.append("keyword coverage %.0f%% (missing: %s)" % (100 * cov["coverage"], ", ".join(cov["missing_with_evidence"])))
    if cov["jd_match"] is not None and cov["jd_match"] < gate_cfg.get("min_jd_match", 0):
        problems.append("only %d%% of the posting's keywords are backed by the KB (real gaps: %s)" % (round(100 * cov["jd_match"]), ", ".join(cov["jd_keywords_without_evidence"][:6])))
    if prof["name"] not in txt or prof["email"] not in txt:
        problems.append("name/email not extractable from the PDF text layer")
    try:                                         # second, stricter reader: what a plain ATS text extractor gets (no ligature repair)
        import pypdf
        raw = "\n".join(pg.extract_text() for pg in pypdf.PdfReader(pdf).pages)
        bad = sorted(set(re.findall(r"[\ufb00-\ufb06\ufffd]", raw)))
        if bad:
            problems.append("text layer has %d ligature or unmapped glyphs (%s): keywords containing them will not match" % (len(bad), " ".join(bad)))
        for must in (prof["name"], prof["email"], "linkedin.com", "github.com"):
            if must not in raw:
                problems.append("'%s' not readable by a plain PDF text extractor" % must)
    except ImportError:
        pass
    if context_warnings(model):
        print("WARNING: bullets that read badly without their lead bullet (add `standalone` or a rewrite): " + ", ".join(context_warnings(model)), file=sys.stderr)
    for ch in gate_cfg["forbid_chars"]:
        if ch in txt:
            problems.append("forbidden character %r on page" % ch)
    used = [{"id": b["id"], "entry": model["sections"][sec][i]["eid"], "grade": b.get("grade"), "status": b.get("status", "ship")}
            for sec, i, j, b in count_bullets(model)]
    shared_on_page = sorted(kb.term_hits(page_text, model["terms"]), key=lambda t: -model["terms"][t])
    shared_off_page = sorted(set(model["terms"]) - set(shared_on_page), key=lambda t: -model["terms"][t])
    report = {"title": args.title, "company": args.company, "titles_shown": model.get("titles_shown") or {}, "tracks": model["tracks"], "pages": m["pages"], "fill": m["fill"],
              "keywords": cov, "bullets": used, "claims_allowed": model["allowed"], "section_order": model["order"], "context_warnings": context_warnings(model),
              "jd_terms": {"shared_on_page": shared_on_page[:40],
                           "in_kb_not_on_page": shared_off_page[:25],      # the deep-tier agent can pin a bullet that carries these
                           "repeated_in_jd_not_in_kb": model["term_gaps"]},  # the posting's own vocabulary the KB never uses: mirror it in a rewrite where true, else a real gap
              "gate": {"passed": not problems, "problems": problems}}
    with open(os.path.join(args.out, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, ensure_ascii=False)
    with open(os.path.join(args.out, "answers.json"), "w", encoding="utf-8") as f:
        json.dump(answers_json(args), f, indent=1, ensure_ascii=False)
    print(json.dumps({"track": model["tracks"][0], "pages": m["pages"], "fill": m["fill"], "coverage": cov["coverage"], "jd_match": cov["jd_match"],
                      "missing": cov["missing_with_evidence"], "no_evidence": cov["jd_keywords_without_evidence"],
                      "gate": "PASS" if not problems else "HOLD: " + "; ".join(problems)}))
    sys.exit(0 if not problems else 2)


if __name__ == "__main__":
    main()
