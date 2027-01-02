"""Backfill classification (domain / seniority / YOE / tech-stack) onto rows already in
Postgres.

Enrichment now runs at ingest (`JobPosting.enrich`), so this is only needed for rows
scraped before that existed, or after the classifiers change. It is deliberately **not**
a second implementation of the tagging rules: it builds a real `JobPosting` and reads the
enriched fields back off it, so a backfilled row is classified byte-identically to a
freshly-scraped one. (The predecessor of this script, `patch_tagging.py`, called the
tagger directly with its own field mapping and its own hardcoded DSN, which is how the
ingest path and the backfill path were free to drift apart in the first place.)

    python retag_jobs.py                 # report what would change
    python retag_jobs.py --apply         # write
    python retag_jobs.py --apply --only-untagged   # cheaper: skip rows already classified
    python retag_jobs.py --seniority-floor         # only the title-derived entry-level
    python retag_jobs.py --seniority-floor --apply # repair (see seniority_floor)
    python retag_jobs.py --rank-numerals [--apply] # "Engineer III" stored junior -> senior
    python retag_jobs.py --locations [--apply]     # "5 Locations" -> unspecified; every country listed
    python retag_jobs.py --locations --misread-only [--apply]  # places once read as another country
    python retag_jobs.py --false-skills [--apply]  # skills read out of "dem", "jest", "sen"
    python retag_jobs.py --categories [--apply]    # rows with no field gain one from the title
    python retag_jobs.py --levels [--apply]        # guessed levels the posting did state
    python retag_jobs.py --inference [--apply]     # education/work/visa defaults + title skills
    python retag_jobs.py --rejoin-levels [--apply] # entry-level rows whose years a retag split
    python retag_jobs.py --student-types [--apply] # senior roles a description typed as internships;
                                                   # title-only volunteer/fellowship/postdoc claims
    python retag_jobs.py --domains [--apply]       # description-only domain claims a category contradicts
    python retag_jobs.py --visa [--apply]          # re-read stated sponsorship from the posting text
    python retag_jobs.py --restore-visa UNDO_JSON [--apply]
"""
import argparse
import asyncio
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))

# Load scraper/scraper.py by explicit path: imported from the repo root (or from a test
# running as scraper.tests.*), a plain `import scraper` resolves to the scraper/ package
# rather than this sibling module of the same name.
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("_scraper_module", Path(__file__).parent / "scraper.py")
_scraper = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("_scraper_module", _scraper)
_spec.loader.exec_module(_scraper)
JobPosting = _scraper.JobPosting

import description_store  # noqa: E402
from shift_tags import ANY_WORD, classify_shifts  # noqa: E402
from hierarchical_tagger import extract_title_yoe, tag_job_hierarchical  # noqa: E402
from taxonomy import names_people_management, title_rank_numeral  # noqa: E402

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")

UPDATE_SQL = """
UPDATE jobs SET industry_domain = %s, role_type = %s, yoe_min = %s, grad_year = %s,
                tech_stack = %s, education_req = %s, clearance_req = %s, citizenship_req = %s,
                employment_type = %s, certifications = %s, location_scope = %s,
                work_arrangement = %s, visa_supported = %s, relocation_supported = %s,
                category_path = %s, seniority_label = %s, leadership = %s,
                org_type = %s, is_campus = %s, grad_years = %s,
                visa_likelihood = %s, visa_basis = %s, inferred_signals = %s
WHERE id = %s
"""


# Columns whose value can only come from a description, and the "we don't know" value each
# uses. This script has only a title and a location, so for these it can add knowledge but
# never remove it: writing the unknown value over one a real description produced is a
# silent downgrade of the catalogue.
_UNKNOWN = {
    "industry_domain": ("unspecified", "", None),
    "education_req": ("unspecified", "", None),
    "clearance_req": ("none", "", None),
    "citizenship_req": ("none", "", None),
    "work_arrangement": ("unspecified", "", None),
    "employment_type": ("full_time", "full-time", "", None),
}


def classify(title, location, url, existing=None, force=False):
    """Single source of truth: the same enrichment a freshly-scraped posting gets, then
    merged over what the row already holds.

    The merge is the important half. This script has only title+location - descriptions
    are not stored - so every description-derived signal it computes is weaker than what
    the ingest path produced. Overwriting unconditionally is a downgrade, and it was
    measured: a first production run reclassified **29,722 rows' domain** (3,971
    operations -> unspecified alone) and **15,214 rows' seniority**, almost all of the
    latter to the tagger's "mid" fallback, because a title that names no level defaults to
    mid while a description had said otherwise.

    So: a computed value wins only when it is *more* informative than the stored one.
    """
    j = JobPosting(target_id="", company="", title=title or "", url=url or "",
                   location=location or "")
    old = existing or {}

    def keep(field, new):
        """New value unless it is this field's "unknown", in which case keep what's there."""
        prev = old.get(field)
        if new in _UNKNOWN.get(field, ()) and prev not in _UNKNOWN.get(field, ()):
            return prev
        return new

    def fill_only(field, new):
        """Only write when the row has nothing. A title-only pass has strictly less
        information than whatever produced the stored value, so it has no business
        overruling one specific answer with another - "Specialist" reads as business and
        would have overwritten a description-derived life_sciences. Pass --force when you
        have deliberately changed the matchers and want a full reclassification."""
        prev = old.get(field)
        if force or prev in _UNKNOWN.get(field, ()):
            return new
        return prev

    # Seniority: only overwrite when the text actually stated a level. `level_inferred`
    # marks the "mid" fallback - see hierarchical_tagger's exp_level_inferred.
    keep_level = not force and j.level_inferred and bool(old.get("role_type"))
    role_type = old.get("role_type") if keep_level else j.role_type
    # yoe_min pairs with it: the same fallback stamps a representative 2. Kept or replaced
    # together, never split, and a stored 0 is a value, not a missing one. Testing it for
    # truthiness kept a description-derived new_grad but swapped its 0 for the fallback's 2:
    # 4,424 live rows read "new grad, 2+ yrs", a pair the tagger can never produce.
    yoe_min = (old.get("yoe_min") if old.get("yoe_min") is not None else j.yoe_min) if keep_level else j.yoe_min
    # A parsed skill list is real knowledge; an empty one is just this script's blindness.
    tech_stack = j.tech_stack or (old.get("tech_stack") or [])
    visa = j.visa_supported if j.visa_supported is not None else old.get("visa_supported")
    certs = j.certifications or (old.get("certifications") or [])

    return (fill_only("industry_domain", j.industry_domain), role_type, yoe_min,
            j.grad_year or old.get("grad_year"), tech_stack,
            keep("education_req", j.education_req), keep("clearance_req", j.clearance_req),
            keep("citizenship_req", j.citizenship_req),
            keep("employment_type", j.employment_type),
            # jsonb column, unlike text[] tech_stack - a bare list adapts to text[] and
            # fails the batch. Same trap as DB.insert_many; see ADR 011.
            psycopg2.extras.Json(certs), j.location_scope,
            keep("work_arrangement", j.work_arrangement), visa,
            j.relocation_supported or bool(old.get("relocation_supported")),
            # taxonomy.py axes, all derived from the title/URL - safe to compute here.
            # "" -> NULL so the category prefix filter never has to reason about an empty
            # path; grad_years is INTEGER[] and takes a bare list.
            j.category_path or None, j.seniority_label or None, j.leadership or None,
            j.org_type or None, bool(j.is_campus), list(j.grad_years or []),
            # Sponsorship likelihood is computable from the location alone - the country
            # prior does not need a description - so this pass can populate it across the
            # whole index immediately rather than waiting for the description backfill to
            # reach every row. A row that HAS been backfilled keeps its richer value:
            # relocation language raises the estimate and a title-only pass cannot see it.
            (old.get("visa_likelihood") if (not force and old.get("visa_likelihood") is not None)
             else j.visa_likelihood),
            (old.get("visa_basis") if (not force and old.get("visa_basis")) else (j.visa_basis or None)),
            list(j.inferred_signals or []))


FLOOR_SQL = "UPDATE jobs SET role_type = 'mid' WHERE id = ANY(%s)"


def seniority_floor(conn, apply_changes):
    """Lift stored rows whose TITLE names direct reports off the entry-level rungs.

    Separate from the full reclassification above because the full pass cannot do it.
    `role_type` is derived from the description, descriptions are not stored, and it is
    deliberately absent from the ingest upsert's SET list - so a row typed `junior` from
    a stray "0 years" is never revisited by either a re-scrape or a plain retag, which
    refuses (correctly) to overwrite a description-derived level with a title-only guess.

    The floor is the one part of that classification that is a pure function of the title,
    so it is the one part that CAN be re-applied to stored rows with no loss of evidence.
    Nothing here invents a level: it only refuses to leave a supervisor filed as somebody's
    first job. See hierarchical_tagger's guard and tests/test_seniority_floor.py.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT id, role_type, title FROM jobs WHERE is_active "
                    "AND role_type IN ('internship','new_grad','junior');")
        rows = cur.fetchall()
    moves, ids, undo = Counter(), [], []
    for jid, old, title in rows:
        # The title rule only. An explicit "Store Manager Trainee" keeps its rung because
        # the tagger reads the title first and never reaches the floor for it.
        if tag_job_hierarchical(title or "", "", "")["exp_level_inferred"] and \
                names_people_management(title or ""):
            moves[f"{old} -> mid"] += 1
            ids.append(jid)
            undo.append({"id": jid, "role_type": old, "title": title})
    print(f"scanned {len(rows)} active entry-level rows")
    for k, n in moves.most_common():
        print(f"    {k:22} {n}")
    print(f"  would lift {len(ids)} rows off the entry-level rungs")
    if not apply_changes:
        print("\n(dry run - pass --apply to write)")
        return
    # Written BEFORE the update, same reasoning as purge_junk_listings.py's undo file: a
    # bulk classification write with no record of the previous values is not reversible,
    # and "we can just recompute it" is false here - the old value came from a description
    # that was never stored.
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / f"seniority_floor_undo_{stamp}.json"
    undo_path.write_text(json.dumps(undo, indent=1), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(ids), 5000):
            cur.execute(FLOOR_SQL, (ids[i:i + 5000],))
            conn.commit()
            print(f"  wrote {min(i + 5000, len(ids))}/{len(ids)}")
    print("done")


_ENTRY_LEVELS = ("internship", "new_grad")
_SIDE = {"internship": "entry", "new_grad": "entry", "junior": "entry", "mid": "mid",
         "senior": "senior", "lead_exec": "senior", "founding_engineer": "senior"}
TITLE_LEVEL_SQL = "UPDATE jobs SET role_type = %s, yoe_min = %s WHERE id = %s"


def title_level_moves(old, new):
    """Whether a title-stated level `new` is worth a write over the stored `old`.

    Crossing a side of the entry/mid/senior line always is. Within the entry side it is only
    when the title names an ENTRY rung outright (an internship, a new-grad programme, an
    apprenticeship) over a stored junior: "Apprenti(e) Assistant Relation Client" is an
    internship, and a profile asking for internships must reach it (#181)."""
    if new == old:
        return False
    if _SIDE.get(new) != _SIDE.get(old):
        return True
    return new in _ENTRY_LEVELS and old not in _ENTRY_LEVELS


def title_level_yoe(new_role, old_yoe):
    """The years floor that goes with a level a TITLE just moved a row to.

    internship / new_grad mean zero required experience by definition (the tagger never
    emits either with years above 0), so the stored placeholder 1 or 2 left by the level the
    row held before must not follow it across: that was 2,362 German/French apprenticeships
    ("Ausbildung ...", "Alternant ...") and "Entry Level ..." titles reading as needing a year
    (#181). A junior keeps at most 1; mid and senior keep what they had."""
    if new_role in _ENTRY_LEVELS:
        return 0
    if _SIDE.get(new_role) == "entry":
        return min(old_yoe or 0, 1)
    return old_yoe


def title_levels(conn, apply_changes):
    """Re-read the level from the TITLE for every active row and move the ones that cross a
    side of the line the feed cares about (entry / mid / senior).

    Only title evidence counts (exp_level_inferred False): "Junior Art Director" filed
    lead_exec, "Entry Level Marketing Lead" filed senior, "Engineering Manager" filed mid,
    "Senior Living Specialist" filed senior. A row whose stored level came from a description
    keeps it unless the title now says otherwise on the other side of the line. Writes an
    undo file first; dry run by default.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT id, role_type, title, yoe_min FROM jobs WHERE is_active AND title IS NOT NULL;")
        rows = cur.fetchall()
    moves, changes = Counter(), []
    for jid, old, title, old_yoe in rows:
        t = tag_job_hierarchical(title, "", "")
        new = t["exp_level"]
        if t["exp_level_inferred"] or not old or new == old:
            continue
        if not title_level_moves(old, new):
            continue
        moves[f"{old} -> {new}"] += 1
        changes.append((jid, old, new, title, old_yoe))
    print(f"scanned {len(rows)} active rows")
    for k, n in moves.most_common(25):
        print(f"    {k:28} {n}")
    print(f"  would move {len(changes)} rows across a side of the entry/mid/senior line")
    for jid, old, new, title, _y in changes[:: max(1, len(changes) // 15)][:15]:
        print(f"      {old:>10} -> {new:<10} {title[:70].encode('ascii', 'replace').decode()}")
    if not apply_changes:
        print("\n(dry run - pass --apply to write)")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / f"title_levels_undo_{stamp}.json"
    undo_path.write_text(json.dumps([{"id": j, "role_type": o, "yoe_min": y, "title": t}
                                     for j, o, _, t, y in changes],
                                    indent=1), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for n, (jid, _old, new, _t, y) in enumerate(changes, 1):
            cur.execute(TITLE_LEVEL_SQL, (new, title_level_yoe(new, y), jid))
            if n % 5000 == 0:
                conn.commit()
                print(f"  wrote {n}/{len(changes)}")
    conn.commit()
    print("done")


# Rungs a title's stated years may lift a row off, in ladder order. Only ever upwards and
# only from the entry rungs: mid/senior/lead rows keep the level their title or
# description gave them and just get the higher floor.
_LADDER = ["internship", "new_grad", "junior", "mid", "senior", "lead_exec"]
TITLE_YEARS_SQL = "UPDATE jobs SET yoe_min = %s, role_type = %s WHERE id = %s"


def title_change(role_type, yoe_min, title):
    """(new_role_type, new_yoe_min) when the title states more years than the row holds,
    else None. Issue #158: a description's boilerplate minimum ("0-2 years for associate
    roles") was stored for a "| 2 to 4 years |" title, filing it as new_grad / 0 yrs. Only
    raises the floor: a title saying fewer years than stored is left alone, since the
    stored figure may be the description's real requirement."""
    years = extract_title_yoe(title or "")
    if years is None or (yoe_min is not None and yoe_min >= years):
        return None
    new_rt = role_type
    if role_type in (*_ENTRY_LEVELS, "junior") and years >= 1:
        from_title = tag_job_hierarchical(title, "", "")["exp_level"] or "junior"
        if from_title in _LADDER and _LADDER.index(from_title) > _LADDER.index(role_type):
            new_rt = from_title
    return new_rt, years


def title_years(conn, apply_changes):
    """Raise yoe_min (and lift internship/new_grad) where the title states the years."""
    with conn.cursor() as cur:
        cur.execute("SELECT id, role_type, yoe_min, title FROM jobs WHERE is_active AND title ~* '(years?|yrs?)';")
        rows = cur.fetchall()
    moves, changes = Counter(), []
    for jid, rt, yoe, title in rows:
        ch = title_change(rt, yoe, title)
        if not ch:
            continue
        moves[f"{rt} -> {ch[0]}"] += 1
        changes.append((jid, rt, yoe, ch[0], ch[1], title))
    print(f"scanned {len(rows)} active rows whose title mentions years")
    for k, n in moves.most_common(25):
        print(f"    {k:28} {n}")
    print(f"  would change {len(changes)} rows")
    for jid, rt, yoe, nrt, ny, title in changes[:: max(1, len(changes) // 15)][:15]:
        print(f"      {rt}/{yoe} -> {nrt}/{ny}  {title[:70].encode('ascii', 'replace').decode()}")
    if not apply_changes:
        print("\n(dry run - pass --apply to write)")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / f"title_years_undo_{stamp}.json"
    undo_path.write_text(json.dumps([{"id": j, "role_type": r, "yoe_min": y} for j, r, y, *_ in changes],
                                    indent=1), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for n, (jid, _rt, _y, nrt, ny, _t) in enumerate(changes, 1):
            cur.execute(TITLE_YEARS_SQL, (ny, nrt, jid))
            if n % 5000 == 0:
                conn.commit()
                print(f"  wrote {n}/{len(changes)}")
    conn.commit()
    print("done")


def infer_locations(conn, apply_changes):
    """Place rows the text classifier leaves 'unspecified' (see place_resolver.py).

    Runs nightly (maintenance.sh); ingest keeps what it deduces (scraper.PLACE_SQL).
    Feed prefixes ("IND-BLR-...", "US FL JAX 347") and the place in a posting's own link are facts. A bare ambiguous name
    ("Manchester") or no usable text at all is settled by the employer's other postings when
    >= 90% of >= 5 of them sit in one country; those are DEDUCTIONS and get 'location_scope'
    added to inferred_signals so the feed ranks them as "same country", never as an exact
    place match. Dry run by default; writes an undo file first."""
    import place_resolver as pr
    with conn.cursor() as cur:
        cur.execute("SELECT company, location_scope FROM jobs WHERE is_active "
                    "AND location_scope IS NOT NULL AND location_scope NOT IN ('unspecified','multiple','remote') "
                    # A deduction is not evidence for the next one.
                    "AND NOT 'location_scope' = ANY(COALESCE(inferred_signals, '{}'));")
        prior = pr.company_scopes(cur.fetchall())
        cur.execute("SELECT id, company, location, inferred_signals, url, title FROM jobs WHERE is_active "
                    "AND (location_scope IS NULL OR location_scope = 'unspecified');")
        rows = cur.fetchall()
    basis_n, scope_n, todo, undo = Counter(), Counter(), [], []
    for jid, company, loc, inf, url, title in rows:
        scope, basis = pr.infer_scope(loc or "", prior.get(company), url or "", title or "")
        if not scope:
            continue
        basis_n[basis] += 1
        scope_n[scope] += 1
        signals = list(inf or [])
        if basis not in ("prefix", "link") and "location_scope" not in signals:
            signals.append("location_scope")
        todo.append((scope, [scope], signals, jid))
        undo.append({"id": jid, "location_scope": "unspecified", "inferred_signals": list(inf or [])})
    print(f"scanned {len(rows)} unplaced active rows; {len(todo)} would be placed "
          f"({100.0 * len(todo) / max(1, len(rows)):.1f}%)")
    print("  by basis:", dict(basis_n))
    print("  top countries:", dict(scope_n.most_common(8)))
    if not todo:
        return
    if not apply_changes:
        print("\n(dry run - pass --apply to write)")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / "undo" / f"infer_locations_undo_{stamp}.json"
    undo_path.parent.mkdir(exist_ok=True)
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(
                cur, "UPDATE jobs SET location_scope = %s, location_scopes = %s, inferred_signals = %s WHERE id = %s",
                todo[i:i + 2000])
            conn.commit()
    print("done")


_LADDER = ["internship", "new_grad", "junior", "mid", "senior", "lead_exec"]
_GRADE_YOE = {"mid": 2, "senior": 3}
NUMERAL_SQL = "UPDATE jobs SET role_type = %s, yoe_min = GREATEST(COALESCE(yoe_min, 0), %s) WHERE id = %s"


def rank_numerals(conn, apply_changes):
    """Lift stored rows whose TITLE carries a grade suffix ("Engineer III") to that grade.

    Same reasoning as seniority_floor: the grade is a pure function of the title, so it can
    be re-applied to stored rows with no loss of evidence, and a re-scrape never revisits
    role_type. Only ever raises a level: a row already stored above its grade keeps it.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT id, role_type, yoe_min, title FROM jobs WHERE is_active "
                    "AND role_type IN ('new_grad','junior','mid');")
        rows = cur.fetchall()
    moves, todo, undo = Counter(), [], []
    for jid, old, yoe, title in rows:
        new = tag_job_hierarchical(title or "", "", "")["exp_level"]
        if new in _GRADE_YOE and title_rank_numeral(title or "") == new \
                and _LADDER.index(new) > _LADDER.index(old):
            moves[f"{old} -> {new}"] += 1
            todo.append((new, _GRADE_YOE[new], jid))
            undo.append({"id": jid, "role_type": old, "yoe_min": yoe, "title": title})
    print(f"scanned {len(rows)} active new_grad/junior/mid rows")
    for k, n in moves.most_common():
        print(f"    {k:22} {n}")
    print(f"  would raise {len(todo)} rows to their title's grade")
    if not apply_changes:
        print("\n(dry run - pass --apply to write)")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / f"rank_numerals_undo_{stamp}.json"
    undo_path.write_text(json.dumps(undo, indent=1), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, NUMERAL_SQL, todo[i:i + 2000])
            conn.commit()
            print(f"  wrote {min(i + 2000, len(todo))}/{len(todo)}")
    print("done")


# "Dulce, New Mexico" was stored as Mexico and "New England" as the UK until 1 January 2027, and "CAN - London ON N6N 1E4" as
# the UK and "CA - Livermore" as Canada until the 3rd.
MISREAD_PLACES = r"\mnew mexico\M|\mnuevo mexico\M|\mnew england\M|\meast jordan\M|^\s*can\s+-\s|^\s*(ca|de|id|il|in)\s*[-–,:]\s*\w|\m[abceghj-nprstvxy]\d[a-z] ?\d[a-z]\d\M"

# "Stadtlohn, NW, DE, 48703" was stored as the US until 3 January 2027, "Lima, LIM, PE" as Canada. Case matters here: "De" is a word.
CODE_AT_THE_END = r",\s*[A-Z]{2}\s*(,[^,]*\d[^,]*)?(\+\d+ more.*)?$"


def locations(conn, apply_changes, misread_only=False):
    """Re-derive location_scope and location_scopes from the stored location text.

    Both are pure functions of the text, so this loses no evidence. It turns "5 Locations"
    from 'multiple' (matched no one's work authorisation) into 'unspecified' (shown, ranked
    low), corrects rows stored with a stale classification ("Warsaw" as 'multiple'), and
    lists every country of multi-place and region-locked rows ("Remote - APAC").

    misread_only is the weekly pass over the places a rule once read as another country
    (MISREAD_PLACES). Re-reading every row instead would undo what a page or a source told us
    better than the text does: it moved 694 rows from Tbilisi's country to the US state."""
    from sector_adapters import _country_at_the_end, classify_market_location_scope, is_location_placeholder, location_scopes
    with conn.cursor() as cur:
        cur.execute("SELECT id, location, location_scope, location_scopes FROM jobs WHERE is_active"
                    + (" AND location ~* %s" if misread_only else ""), (MISREAD_PLACES,) if misread_only else None)
        rows = [(*r, True) for r in cur.fetchall()]
        if misread_only:
            cur.execute("SELECT id, location, location_scope, location_scopes FROM jobs WHERE is_active AND location ~ %s"
                        " AND NOT location ~* %s", (CODE_AT_THE_END, MISREAD_PLACES))
            rows += [(*r, False) for r in cur.fetchall()]
    moves, todo, undo = Counter(), [], []
    for jid, loc, old, old_list, all_of_it in rows:
        if not all_of_it and (len(old_list or []) > 1 or _country_at_the_end(loc) in (None, old)):
            continue
        # "5 Locations" text with real places already stored (from the posting's detail):
        # the text says nothing, so it must not overwrite what the detail said.
        if old_list and is_location_placeholder(loc or ""):
            continue
        scopes = location_scopes(loc or "")
        new = "multiple" if len(scopes) > 1 else classify_market_location_scope(loc or "")
        if new == (old or "unspecified") and sorted(scopes) == sorted(old_list or []):
            continue
        if new != (old or "unspecified"):
            moves[f"{old} -> {new}"] += 1
        todo.append((new, scopes, jid))
        undo.append({"id": jid, "location_scope": old, "location_scopes": old_list})
    print(f"scanned {len(rows)} active rows; {len(todo)} change")
    for k, n in moves.most_common(25):
        print(f"    {k:28} {n}")
    if not apply_changes:
        print("\n(dry run - pass --apply to write)")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / "undo" / f"locations_undo_{stamp}.json"
    undo_path.parent.mkdir(exist_ok=True)
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(
                cur, "UPDATE jobs SET location_scope = %s, location_scopes = %s WHERE id = %s",
                todo[i:i + 2000])
            conn.commit()
            print(f"  wrote {min(i + 2000, len(todo))}/{len(todo)}")
    print("done")


# Skills a rule once read out of an everyday word of another language ("dem", "sen", "jest", "rive") or
# out of an employer's initials (NPS), each with the fields that really ask for it.
FALSE_SKILLS = {
    "digital elevation models": ("engineering", "environment", "data_ai"),
    "special educational needs": ("education", "healthcare", "public"),
    "jest": ("engineering", "data_ai"),
    "rive": ("design", "media", "engineering"),
    "net promoter score": ("business", "product", "data_ai", "hospitality"),
    # "a safe environment", "where everyone can excel", a privacy notice, a list of benefits, "acting as the bridge".
    "safe": ("engineering", "product", "data_ai"),
    "advanced excel": None,                     # asked for in any field: taken off only when the text is there and does not
    "arbitration": ("legal", "public"),
    "telemedicine": ("healthcare", "product"),
    "childcare": ("education", "healthcare", "hospitality", "public"),
    "acting": ("media", "education"),
}


def skills_without_false(tech_stack, title, text, category=""):
    """The stored skills minus every FALSE_SKILLS entry the posting does not name. Without the
    posting's text that cannot be known, so the skill goes only where the job's field never asks for it."""
    from hierarchical_tagger import names_skill
    from taxonomy import filter_skills
    said = f"{title or ''}\n{text or ''}".lower()
    root = (category or "").split("/")[0]

    def stays(s):
        fields = FALSE_SKILLS[s]
        return names_skill(s, said) or (not text and (fields is None or root in fields))
    doubt = [s for s in tech_stack if s in FALSE_SKILLS and stays(s)]
    doubt = filter_skills(doubt, category, title or "")
    return [s for s in tech_stack if s not in FALSE_SKILLS or s in doubt]


def false_skills(conn, apply_changes):
    """Take a skill off the stored rows that never asked for it (skills_without_false). Converges
    at 0; writes an undo file first."""
    todo, undo, gone = [], [], Counter()
    with conn.cursor(name="false_skills", cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT j.id, j.title, j.tech_stack, j.category_path, d.description FROM jobs j "
                    "LEFT JOIN job_descriptions d ON d.fingerprint = j.fingerprint "
                    "WHERE j.is_active AND j.tech_stack && %s::text[]", (list(FALSE_SKILLS),))
        for r in cur:
            keep = skills_without_false(r["tech_stack"], r["title"], r["description"], r["category_path"])
            if keep != r["tech_stack"]:
                gone.update(set(r["tech_stack"]) - set(keep))
                todo.append((keep, r["id"]))
                undo.append({"id": r["id"], "tech_stack": r["tech_stack"]})
    conn.commit()
    print(f"{len(todo)} active rows carry a skill their text does not name: {dict(gone)}")
    if not todo or not apply_changes:
        print("(dry run - pass --apply to write)" if todo else "nothing to do")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / "undo" / f"false_skills_undo_{stamp}.json"
    undo_path.parent.mkdir(exist_ok=True)
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, "UPDATE jobs SET tech_stack = %s WHERE id = %s", todo[i:i + 2000])
            conn.commit()
    print("done")


def employer_skills(conn, apply_changes):
    """Take off the skills only the employer's own sentences name (evidence.boilerplate.own_skills), for the boards where a
    skill is on so many openings that it may be one. New rows lose them at ingest; this is for the rows stored before."""
    from evidence.boilerplate import MIN_POSTINGS, own_skills
    todo, undo, gone = [], [], Counter()
    with conn.cursor() as cur:
        cur.execute("""WITH a AS (SELECT target_id, tech_stack FROM jobs WHERE is_active AND target_id IS NOT NULL),
                            t AS (SELECT target_id, count(*) n FROM a GROUP BY 1 HAVING count(*) >= %s)
                       SELECT DISTINCT target_id FROM (SELECT a.target_id, s, count(*) c, max(t.n) n FROM a JOIN t USING (target_id),
                              unnest(a.tech_stack) s GROUP BY 1, 2) x WHERE c >= 0.3 * n ORDER BY 1""", (MIN_POSTINGS,))
        boards = [r[0] for r in cur.fetchall()]
        for board in boards:
            cur.execute("SELECT j.id, j.title, j.category_path, d.description, j.tech_stack FROM jobs j LEFT JOIN job_descriptions d"
                        " ON d.fingerprint = j.fingerprint WHERE j.is_active AND j.target_id = %s ORDER BY j.id DESC LIMIT 3000", (board,))
            rows = cur.fetchall()
            told = [(r[1], r[2], description_store.plain_text(r[3]) if r[3] and description_store.is_markup(r[3]) else r[3]) for r in rows]
            for r, own in zip(rows, own_skills(told, [r[4] for r in rows])):
                if own != list(r[4] or []):
                    gone.update(set(r[4]) - set(own))
                    todo.append((own, r[0]))
                    undo.append({"id": r[0], "tech_stack": r[4]})
            conn.commit()
    print(f"{len(boards)} boards read; {len(todo)} active rows carry a skill only the employer's own text names: {dict(gone.most_common(25))}")
    if not todo or not apply_changes:
        print("(dry run - pass --apply to write)" if todo else "nothing to do")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / "undo" / f"employer_skills_undo_{stamp}.json"
    undo_path.parent.mkdir(exist_ok=True)
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, "UPDATE jobs SET tech_stack = %s WHERE id = %s", todo[i:i + 2000])
            conn.commit()
    print("done")


def levels(conn, apply_changes):
    """Repair stored levels flagged as guessed ('seniority' in inferred_signals):
      * years the posting stated decided the level: evidence, so the flag goes;
      * the title carries a grade suffix matching the level ("Engineer III"): the flag goes;
      * the title is an internship in another language (Werkstudent, stagiaire, becario...):
        internship, stated;
      * no level and no years, front-line title (cashier, caregiver, picker...): the guess
        moves from the blanket "mid, 2 years" to "junior, 1 year" (still a guess).
    """
    from hierarchical_tagger import EXP_LEVELS, _ENTRY_FAMILY_RE, _NOT_ENTRY_FAMILY_RE
    with conn.cursor() as cur:
        cur.execute("SELECT id, title, role_type, yoe_min, inferred_signals FROM jobs WHERE is_active "
                    "AND 'seniority' = ANY(COALESCE(inferred_signals,'{}'));")
        rows = cur.fetchall()
    moves, todo, undo = Counter(), [], []
    for jid, title, role, yoe, inf in rows:
        inf = list(inf or [])
        t = title or ""
        new_role, new_yoe, new_inf, why = role, yoe, list(inf), None
        if EXP_LEVELS["internship"].search(t) and role != "internship":
            new_role, new_yoe, why = "internship", 0, "foreign internship title"
            new_inf.remove("seniority")
        elif "experience" not in inf:
            new_inf.remove("seniority")
            why = "level from stated years"
        elif title_rank_numeral(t) == role:
            new_inf.remove("seniority")
            why = "grade suffix"
        elif (role == "mid" and yoe == 2 and _ENTRY_FAMILY_RE.search(t)
              and not _NOT_ENTRY_FAMILY_RE.search(t) and not names_people_management(t)):
            new_role, new_yoe, why = "junior", 1, "front-line title guess"
        if why:
            moves[why] += 1
            todo.append((new_role, new_yoe, new_inf, jid))
            undo.append({"id": jid, "role_type": role, "yoe_min": yoe, "inferred_signals": inf})
    print(f"scanned {len(rows)} active rows with a guessed level; {len(todo)} change")
    for k, n in moves.most_common():
        print(f"    {k:26} {n}")
    if not apply_changes:
        print("\n(dry run - pass --apply to write)")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / "undo" / f"levels_undo_{stamp}.json"
    undo_path.parent.mkdir(exist_ok=True)
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(
                cur, "UPDATE jobs SET role_type = %s, yoe_min = %s, inferred_signals = %s WHERE id = %s",
                todo[i:i + 2000])
            conn.commit()
    print("done")


# Fields a description used to hand out on one everyday word (taxonomy._NOT_IN_A_DESCRIPTION).
MISREAD_FIELDS = ("trades/security_services", "data_ai/data")


def categories(conn, apply_changes, recategorize=False):
    """Fill category_path on rows that have none, from the title, when the matchers now find
    one. Fill-only: a row that has a field keeps it (it may have come from a description,
    which this pass cannot see).

    With recategorize, also move rows whose title now names a different top-level field, or
    a deeper node of the stored one. classify_category takes the top-level field from the
    title whenever the title names one, so for the root this is exactly what a fresh scrape
    would store; within the same root a stored leaf is kept (the description may have
    refined it) unless the title names a node below it. A title that names no field keeps what the
    description said, except in MISREAD_FIELDS: there the stored text is read again."""
    from taxonomy import classify_category, refine_category
    with conn.cursor() as cur:
        cur.execute("SELECT id, title, coalesce(category_path, '') FROM jobs WHERE is_active"
                    + ("" if recategorize else " AND (category_path IS NULL OR category_path = '')"))
        rows = cur.fetchall()
        texts = {}
        if recategorize:
            titles = {jid: title or "" for jid, title, _ in rows}
            suspect = [jid for jid, title, stored in rows if stored in MISREAD_FIELDS and not classify_category(title or "")]
            for i in range(0, len(suspect), 2000):
                cur.execute("SELECT j.id, d.description FROM jobs j JOIN job_descriptions d ON d.fingerprint = j.fingerprint "
                            "WHERE j.id = ANY(%s) AND d.description <> ''", (suspect[i:i + 2000],))
                # Only the answer is kept: a few thousand full texts at once is memory for nothing.
                texts.update({jid: classify_category(titles[jid], text) for jid, text in cur.fetchall()})
    todo, undo, moves = [], [], Counter()
    for jid, title, stored in rows:
        path = classify_category(title or "")
        if path == stored:
            continue
        if jid in texts and texts[jid] != stored:       # "" is an answer: the text names no field either
            todo.append((texts[jid] or None, jid))
            undo.append((jid, stored))
            moves[f"{stored} misread -> {texts[jid] or '(none)'}"] += 1
            continue
        if not path:
            path = refine_category(stored, title or "") if stored else ""
            if not path or path == stored:
                continue
        if stored and path.split("/")[0] == stored.split("/")[0] and not path.startswith(stored + "/"):
            # The stored node may have come from the description. Keep its branch, but let the
            # title pick the speciality inside it (taxonomy.refine_category).
            path = refine_category(stored, title or "")
            if path == stored:
                continue
        todo.append((path, jid))
        undo.append((jid, stored))
        moves[f"{stored.split('/')[0] or '(none)'} -> {path.split('/')[0]}"] += 1
    print(f"scanned {len(rows)} active rows; {len(todo)} change")
    for k, n in moves.most_common(40):
        print(f"    {k:34} {n}")
    if not apply_changes:
        print("\n(dry run - pass --apply to write)")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / "undo" / f"categories_undo_{stamp}.json"
    undo_path.parent.mkdir(exist_ok=True)
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo ([id, previous category_path]): {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, "UPDATE jobs SET category_path = %s WHERE id = %s",
                                          todo[i:i + 2000])
            conn.commit()
    print("done")


INFER_SQL = ("UPDATE jobs SET work_arrangement = %s, education_req = %s, visa_likelihood = %s,"
             " visa_basis = %s, inferred_signals = %s, tech_stack = %s WHERE id = %s")
# Sponsorship bases only a description can produce; a title-only pass keeps them.
_DESC_ONLY_VISA_BASES = {"blocked", "local_only", "relocation"}


def _f(v):
    return None if v is None else round(float(v), 3)


def infer_row(r):
    """New (work_arrangement, education_req, visa_likelihood, visa_basis, inferred_signals,
    tech_stack) for one stored row, re-applying inference.py's defaults from what the row
    holds. A STATED value is never touched: only values that were unspecified or carry
    an inferred marker are recomputed, and the title is the only text available."""
    import inference
    from hierarchical_tagger import extract_skills
    inf = set(r["inferred_signals"] or [])
    blob = f"{r['title'] or ''}\n{r['location'] or ''}"
    cat = r["category_path"] or ""

    wa, wa_inf = r["work_arrangement"] or "unspecified", "work_arrangement" in inf
    if wa_inf or wa not in ("remote", "hybrid", "on_site"):
        wa, wa_inf = inference.work_arrangement_default("unspecified", cat, blob)

    edu = r["education_req"] or "unspecified"
    edu_marker = None
    if edu == "unspecified" or inf & {"education", "education_field"}:
        lvl, conf, basis = inference.education_likelihood(
            "unspecified", cat, blob, r["role_type"] or "", employment_type=r["employment_type"] or "")
        edu = lvl
        if lvl != "unspecified":
            edu_marker = "education_field" if basis == inference.FIELD_GATE_BASIS else "education"

    p, basis = _f(r["visa_likelihood"]), r["visa_basis"]
    if r["visa_supported"] is None and basis not in _DESC_ONLY_VISA_BASES:
        p2, b2 = inference.sponsorship_likelihood(
            None, r["location_scope"], blob, role_type=r["role_type"] or "",
            org_type=r["org_type"] or "", company=r["company"] or "",
            employment_type=r["employment_type"] or "",
            work_arrangement="" if wa_inf else wa, hires_globally=r["hires_globally"], category_path=cat)
        # A specialism read from the description is not visible in the title; keep it.
        if not (basis == "scarce_skill" and b2 not in ("scarce_skill", "shortage_occupation")):
            p, basis = p2, b2

    keep = [s for s in (r["inferred_signals"] or [])
            if s not in ("work_arrangement", "education", "education_field")]
    new_inf = keep + (["work_arrangement"] if wa_inf else []) + ([edu_marker] if edu_marker else [])
    old_skills = list(r["tech_stack"] or [])
    skills = old_skills + [s for s in extract_skills((r["title"] or "").lower()) if s not in old_skills]
    return wa, edu, p, basis, new_inf, skills


def inference_pass(conn, apply_changes):
    """Re-apply the inference defaults (work arrangement and education by field,
    sponsorship by country / employer / role) and title-named skills to every active row."""
    cols = ("id, title, location, company, category_path, role_type, org_type, employment_type, "
            "location_scope, work_arrangement, education_req, visa_supported, hires_globally, "
            "visa_likelihood, visa_basis, inferred_signals, tech_stack")
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(f"SELECT {cols} FROM jobs WHERE is_active")
        rows = cur.fetchall()
    moves, todo, undo = Counter(), [], []
    for r in rows:
        new = infer_row(r)
        old = (r["work_arrangement"], r["education_req"], _f(r["visa_likelihood"]), r["visa_basis"],
               list(r["inferred_signals"] or []), list(r["tech_stack"] or []))
        if new == old:
            continue
        for name, a, b in zip(("work", "edu", "visa", "skills"), (old[0], old[1], old[3], len(old[5])),
                              (new[0], new[1], new[3], len(new[5]))):
            if a != b:
                moves[f"{name}: {a} -> {b}" if name != "skills" else "skills: gained"] += 1
        todo.append(new + (r["id"],))
        undo.append({"id": r["id"], "work_arrangement": old[0], "education_req": old[1],
                     "visa_likelihood": old[2], "visa_basis": old[3],
                     "inferred_signals": old[4], "tech_stack": old[5]})
    print(f"scanned {len(rows)} active rows, {len(todo)} would change")
    for k, n in moves.most_common(30):
        print(f"    {k:52} {n}")
    if not apply_changes:
        print("\n(dry run - pass --apply to write)")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / f"inference_undo_{stamp}.json"
    undo_path.write_text(json.dumps(undo, indent=1, default=str), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, INFER_SQL, todo[i:i + 2000])
            conn.commit()
            print(f"  wrote {min(i + 2000, len(todo))}/{len(todo)}")
    print("done")


def shortage_pass(conn, apply_changes):
    """Put the official shortage lists (inference.SHORTAGE_OCCUPATIONS) on stored rows: only the sponsorship estimate of a
    role in a listed field of a listed country, and off again when the field or the list changed."""
    import inference
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT id, title, location, company, category_path, role_type, org_type, employment_type, location_scope,"
                    " work_arrangement, education_req, visa_supported, hires_globally, visa_likelihood, visa_basis,"
                    " inferred_signals, NULL AS tech_stack FROM jobs WHERE is_active AND visa_supported IS NULL"
                    " AND LOWER(location_scope) = ANY(%s) AND category_path IS NOT NULL",
                    (list(inference.SHORTAGE_OCCUPATIONS),))
        rows = cur.fetchall()
    todo, moves = [], Counter()
    for r in rows:
        listed = inference.on_shortage_list(r["location_scope"].lower(), r["category_path"])
        if listed == (r["visa_basis"] == "shortage_occupation"):
            continue
        p, basis = infer_row(r)[2:4]
        if (p, basis) != (_f(r["visa_likelihood"]), r["visa_basis"]):
            moves[f"{r['location_scope']}: {r['visa_basis']} -> {basis}"] += 1
            todo.append((p, basis, r["id"]))
    print(f"scanned {len(rows)} active rows in listed countries; {len(todo)} change")
    for k, n in moves.most_common(20):
        print(f"    {k:50} {n}")
    if not apply_changes:
        print("(dry run - pass --apply to write)")
        return
    with conn.cursor() as cur:
        cur.execute("UPDATE jobs SET visa_likelihood = %s WHERE is_active AND visa_supported IS NULL AND visa_likelihood > %s",
                    (inference.MOST_SURE, inference.MOST_SURE + 0.001))
        print(f"{cur.rowcount} estimates that read as certain brought down to {inference.MOST_SURE:.0%}")
        conn.commit()
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, "UPDATE jobs SET visa_likelihood = %s, visa_basis = %s WHERE id = %s", todo[i:i + 2000])
            conn.commit()
    print("done")


STUDENT_TYPE_SQL = "UPDATE jobs SET employment_type = %s WHERE id = %s"


def student_type_change(role_type, employment_type, title):
    """The employment type a non-entry row should hold when a description made it a student
    engagement (see taxonomy.classify_employment_type's entry_level), or None to keep it."""
    from taxonomy import _STUDENT_EMP_TYPES, _TITLE_ONLY_EMP_TYPES, classify_employment_type
    # An internship-level row keeps its student engagement; everything else only keeps one
    # the title states. The title-only types (volunteer, fellowship, postdoc) are claims the
    # description cannot make on its own at all.
    if employment_type in _TITLE_ONLY_EMP_TYPES:
        pass
    elif role_type == "internship" or employment_type not in _STUDENT_EMP_TYPES:
        return None
    # The title is still trusted ("Senior Summer Analyst" stays an internship); only the
    # description's student words are dropped, and descriptions are not stored, so whatever
    # else it said is unknown and the documented default (full_time) applies.
    new = classify_employment_type("", title=title or "", entry_level=False)
    return None if new == employment_type else new


def student_types(conn, apply_changes):
    """Repair rows typed internship/apprenticeship/trainee off a description although their
    level is mid or above (25,647 live rows on 2026-10-12)."""
    from taxonomy import _STUDENT_EMP_TYPES, _TITLE_ONLY_EMP_TYPES
    with conn.cursor() as cur:
        cur.execute("SELECT id, role_type, employment_type, title FROM jobs WHERE is_active "
                    "AND ((employment_type = ANY(%s) AND role_type <> 'internship') "
                    "     OR employment_type = ANY(%s))",
                    (sorted(_STUDENT_EMP_TYPES), sorted(_TITLE_ONLY_EMP_TYPES)))
        rows = cur.fetchall()
    todo, undo, moves = [], [], Counter()
    for jid, role_type, emp, title in rows:
        new = student_type_change(role_type, emp, title)
        if new is None:
            continue
        todo.append((new, jid))
        undo.append((jid, emp))
        moves[f"{emp} -> {new}"] += 1
    print(f"scanned {len(rows)} non-entry rows with a student employment type; {len(todo)} change")
    for k, n in moves.most_common():
        print(f"    {k:34} {n}")
    if not todo or not apply_changes:
        print("(dry run - pass --apply to write)" if todo else "nothing to do")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / f"student_types_undo_{stamp}.json"
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo ([id, previous employment_type]): {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, STUDENT_TYPE_SQL, todo[i:i + 2000])
            conn.commit()
    print("done")


def restore_student_types(conn, undo_file, apply_changes):
    """Put back an employment_type that --student-types demoted when the TITLE does name it.

    The first --student-types run (2026-10-13) judged titles with a classifier that did not know
    "Praktikum", "Stage", "Duales Studium", "Alternance", "befristet" and friends, so some rows
    typed from their (correct) foreign-language title were demoted to full_time. The undo file
    holds [id, previous employment_type]; a row is restored only when the current title rules
    now return that same value, so nothing a description alone claimed comes back."""
    from taxonomy import classify_employment_type
    prev = {int(i): e for i, e in json.loads(Path(undo_file).read_text(encoding="utf-8"))}
    ids = sorted(prev)
    todo, moves = [], Counter()
    with conn.cursor() as cur:
        for i in range(0, len(ids), 5000):
            cur.execute("SELECT id, title, employment_type FROM jobs WHERE id = ANY(%s)", (ids[i:i + 5000],))
            for jid, title, cur_type in cur.fetchall():
                want = prev[jid]
                if cur_type != want and classify_employment_type("", title=title or "", entry_level=True) == want:
                    todo.append((want, jid))
                    moves[f"{cur_type} -> {want}"] += 1
    print(f"{len(ids)} rows in the undo file; {len(todo)} restored by their title")
    for k, n in moves.most_common():
        print(f"    {k:34} {n}")
    if not todo or not apply_changes:
        print("(dry run - pass --apply to write)" if todo else "nothing to do")
        return
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, STUDENT_TYPE_SQL, todo[i:i + 2000])
            conn.commit()
    print("done")


DOMAIN_SQL = "UPDATE jobs SET industry_domain = %s WHERE id = %s"


def domains(conn, apply_changes):
    """Repair description-only domain claims the category contradicts (#183).

    A Chef filed under law_policy, a cashier under life_sciences: the description's legal or
    clinical footer outvoted a title that named no domain. See
    hierarchical_tagger.reconcile_domain for the rule and its table. Only the domain moves;
    dry run by default and the previous value is written to an undo file first."""
    from hierarchical_tagger import reconcile_domain
    with conn.cursor() as cur:
        cur.execute("SELECT id, title, industry_domain, category_path FROM jobs WHERE is_active "
                    "AND category_path IS NOT NULL AND category_path <> '' AND industry_domain = ANY(%s)",
                    (sorted(_DOMAIN_CLAIMS()) + ["unspecified"],))
        rows = cur.fetchall()
    moves, todo, undo = Counter(), [], []
    for jid, title, dom, cat in rows:
        new = reconcile_domain(dom, title or "", cat)
        if new != dom:
            moves[f"{dom} -> {new}"] += 1
            todo.append((new, jid))
            undo.append([jid, dom])
    print(f"scanned {len(rows)} rows carrying a boilerplate-prone domain; {len(todo)} change")
    for k, n in moves.most_common(25):
        print(f"    {k:34} {n}")
    if not todo or not apply_changes:
        print("(dry run - pass --apply to write)" if todo else "nothing to do")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / "undo" / f"domains_undo_{stamp}.json"
    undo_path.parent.mkdir(exist_ok=True)
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo ([id, previous industry_domain]): {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, DOMAIN_SQL, todo[i:i + 2000])
            conn.commit()
            print(f"  wrote {min(i + 2000, len(todo))}/{len(todo)}")
    print("done")


def _DOMAIN_CLAIMS():
    from hierarchical_tagger import DOMAIN_CLAIM_CATEGORIES
    return DOMAIN_CLAIM_CATEGORIES


REJOIN_SQL = "UPDATE jobs SET yoe_min = 0 WHERE id = ANY(%s)"


def rejoin_levels(conn, apply_changes):
    """Put the 0 back on internship/new_grad rows whose years a title-only retag replaced with
    the fallback's 2 (see classify: it kept the level but tested a stored 0 as missing).

    The tagger never emits an entry level with years above 0, and that bug is the only way the
    pair splits, so the stored value before it was 0 (or empty, which reads the same). Run
    `backfill_descriptions.py --split-levels` first: re-reading the posting is better evidence
    than restoring; this is for the rows whose page could not be read."""
    with conn.cursor() as cur:
        cur.execute("SELECT id, yoe_min FROM jobs WHERE is_active AND role_type IN "
                    "('internship', 'new_grad') AND yoe_min > 0")
        rows = cur.fetchall()
    print(f"internship/new_grad rows with yoe_min > 0: {len(rows)}")
    if not rows or not apply_changes:
        print("(dry run - pass --apply to write)" if rows else "nothing to do")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / f"rejoin_levels_undo_{stamp}.json"
    undo_path.write_text(json.dumps(rows), encoding="utf-8")
    print(f"  undo ([id, previous yoe_min]): {undo_path}")
    with conn.cursor() as cur:
        cur.execute(REJOIN_SQL, ([r[0] for r in rows],))
    conn.commit()
    print("done")


VISA_SQL = ("UPDATE jobs SET visa_supported = %s, visa_likelihood = %s, visa_basis = %s,"
            " inferred_signals = %s WHERE id = %s")
VISA_COLS = ("visa_supported", "visa_likelihood", "visa_basis", "inferred_signals")
# Descriptions worth re-reading: any that could state an answer, whatever the row holds now.
VISA_TEXT_HINT = "sponsor|visa|immigration|work permit|employment pass|blue card"


def visa_row(r, text):
    """New (visa_supported, visa_likelihood, visa_basis, inferred_signals) for a stored row,
    or None to leave it. `text` is the posting's description, None when there is none to read.

    Without text a stored "sponsors" cannot be checked, and an unchecked one is not shown as
    stated: it drops to unknown. A stored refusal or silence is left as it is."""
    import inference
    from hierarchical_tagger import detect_visa_support
    old = r["visa_supported"]
    if not text and old is not True:
        return None
    stated = detect_visa_support(f"{r['title'] or ''}\n{r['location'] or ''}\n{text}") if text else None
    if stated == old:
        return None
    signals = list(r["inferred_signals"] or [])
    p, basis = inference.sponsorship_likelihood(
        stated, r["location_scope"], f"{r['title'] or ''}\n{r['location'] or ''}\n{text or ''}",
        role_type=r["role_type"] or "", org_type=r["org_type"] or "", company=r["company"] or "",
        employment_type=r["employment_type"] or "",
        work_arrangement="" if "work_arrangement" in signals else (r["work_arrangement"] or ""),
        hires_globally=r["hires_globally"], category_path=r.get("category_path") or "")
    signals = [s for s in signals if s != "visa"]
    if stated is None and basis != "blocked":
        signals.append("visa")
    return stated, p, basis, signals


def clearance_row(r, text):
    """New (clearance_req, citizenship_req, visa_supported, visa_likelihood, visa_basis, inferred_signals) for a
    stored row that asks for a clearance or for citizens, or None to leave it. The text is read again when we hold
    it (a police or medical clearance used to count as a security one); without it the stored
    level stands."""
    import inference
    from hierarchical_tagger import classify_citizenship, classify_clearance
    if description_store.is_markup(text or ""):
        text = description_store.plain_text(text)
    blob = f"{r['title'] or ''}\n{r['location'] or ''}\n{text or ''}"
    level = classify_clearance(blob) if text else r["clearance_req"]
    who = classify_citizenship(blob) if text else r["citizenship_req"]
    signals = list(r["inferred_signals"] or [])
    p, basis = _f(r["visa_likelihood"]), r["visa_basis"]
    if r["visa_supported"] is None:
        p, basis = inference.sponsorship_likelihood(
            None, r["location_scope"], blob, role_type=r["role_type"] or "", org_type=r["org_type"] or "",
            company=r["company"] or "", employment_type=r["employment_type"] or "",
            work_arrangement="" if "work_arrangement" in signals else (r["work_arrangement"] or ""),
            hires_globally=r["hires_globally"], clearance_req=level, citizenship_req=who,
            category_path=r.get("category_path") or "")
        signals = [s for s in signals if s != "visa"] + ([] if basis == "blocked" else ["visa"])
    new = (level, who, r["visa_supported"], _f(p), basis, signals)
    old = (r["clearance_req"], r["citizenship_req"], r["visa_supported"], _f(r["visa_likelihood"]), r["visa_basis"])
    return None if new[:5] == old else new


def clearance_pass(conn, apply_changes):
    """A role that needs a security clearance, or that only citizens or permanent residents may hold, cannot sponsor:
    put that on stored rows whose clearance was read in words the sponsorship estimate did not know (DOE Q, SC, DV,
    NV1), and read who may hold the job from the text we keep."""
    todo, undo, moves, scanned = [], [], Counter(), 0
    with conn.cursor(name="clearance_retag", cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            "SELECT j.id, j.title, j.location, j.company, j.location_scope, j.category_path, j.role_type, j.org_type,"
            " j.employment_type, j.work_arrangement, j.hires_globally, COALESCE(j.clearance_req, 'none') AS clearance_req,"
            " COALESCE(j.citizenship_req, 'none') AS citizenship_req, j.visa_supported,"
            " j.visa_likelihood::float AS visa_likelihood, j.visa_basis, j.inferred_signals, d.description"
            " FROM jobs j LEFT JOIN job_descriptions d ON d.fingerprint = j.fingerprint"
            " WHERE j.is_active AND (j.clearance_req IN ('secret', 'ts', 'ts_sci') OR j.citizenship_req <> 'none'"
            r" OR d.description ~* '\mcitizen(s|ship)?\M|\mU\.? ?S\.? persons?\M|\m(singaporean|emirati)s?\M|\mnationals?\M only')")
        for r in cur:
            scanned += 1
            new = clearance_row(r, r.pop("description"))
            if new is None:
                continue
            moves[f"{r['clearance_req']}, {r['citizenship_req']}, {r['visa_basis']} -> {new[0]}, {new[1]}, {new[4]}"] += 1
            todo.append(new + (r["id"],))
            undo.append({"id": r["id"], "clearance_req": r["clearance_req"], "citizenship_req": r["citizenship_req"], **{c: r[c] for c in VISA_COLS}})
    conn.commit()
    print(f"scanned {scanned} active rows that name a clearance or citizens; {len(todo)} change")
    for k, n in moves.most_common(20):
        print(f"    {k:50} {n}")
    if not todo or not apply_changes:
        print("(dry run - pass --apply to write)" if todo else "nothing to do")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / "undo" / f"clearance_undo_{stamp}.json"
    undo_path.parent.mkdir(exist_ok=True)
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, VISA_SQL.replace("SET ", "SET clearance_req = %s, citizenship_req = %s, ", 1), todo[i:i + 2000])
            conn.commit()
    print("done")


# Experience of 16, 17, 18 or 21 years is nearly always an age, and 26 or more the employer's history.
AGE_LIKE = (16, 17, 18, 21)


def years_row(title, text, role_type, yoe_min, inferred):
    """(role_type, yoe_min, inferred_signals) for a stored row whose years were an age or the employer's history
    (hierarchical_tagger._years_of_something_else), or None when they stand. Without a text the years stand unless they
    can hardly be anything else and the title names no rank."""
    from hierarchical_tagger import extract_yoe, years_not_experience
    if extract_title_yoe(title or "") == yoe_min:
        return None
    if yoe_min not in years_not_experience(text) or extract_yoe(text) == yoe_min if text else yoe_min not in AGE_LIKE and yoe_min < 26:
        return None
    j = JobPosting(target_id="", company="", title=title or "", url="", location="", description=text or "")
    if not text and j.role_type in ("senior", "lead_exec"):
        return None
    signals = ("seniority", "experience")
    return j.role_type, j.yoe_min, [s for s in inferred or [] if s not in signals] + [s for s in j.inferred_signals or [] if s in signals]


def years_pass(conn, apply_changes):
    """Re-read `yoe_min` and the level on stored rows that ask for ten years or more, with years_row. Ingest never rewrites
    either on a row it has, so a wrong number stays until this runs."""
    todo, undo, moves, scanned = [], [], Counter(), 0
    with conn.cursor(name="years_retag") as cur:
        cur.itersize = 1000
        cur.execute("SELECT j.id, j.title, d.description, j.role_type, j.yoe_min, j.inferred_signals FROM jobs j"
                    " LEFT JOIN job_descriptions d ON d.fingerprint = j.fingerprint WHERE j.is_active AND j.yoe_min >= 10")
        for jid, title, text, role, yoe, inferred in cur:
            scanned += 1
            new = years_row(title, description_store.plain_text(text) if text and description_store.is_markup(text) else text, role, yoe, inferred)
            if new and new[:2] != (role, yoe):
                moves[f"{role}, {yoe} -> {new[0]}, {new[1]}"] += 1
                todo.append(new + (jid,))
                undo.append({"id": jid, "role_type": role, "yoe_min": yoe, "inferred_signals": inferred})
    conn.commit()
    print(f"scanned {scanned} active rows asking for ten years or more; {len(todo)} change")
    for k, n in moves.most_common(20):
        print(f"    {k:40} {n}")
    if not todo or not apply_changes:
        print("(dry run - pass --apply to write)" if todo else "nothing to do")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / "undo" / f"years_undo_{stamp}.json"
    undo_path.parent.mkdir(exist_ok=True)
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, "UPDATE jobs SET role_type = %s, yoe_min = %s, inferred_signals = %s WHERE id = %s", todo[i:i + 2000])
            conn.commit()
    print("done")


def facts_pass(conn, apply_changes):
    """Two stated facts that were misread until 3 January 2027, on stored rows: "hires anywhere" read from a "globally
    distributed database" (the sponsorship estimate leans on it, so it is made again), and part-time work stored as
    full-time ("Schedule: Part time (20 hours)", a title ending in PRN)."""
    from hierarchical_tagger import detect_hires_globally
    from taxonomy import classify_employment_type
    todo, undo, moves = [], [], Counter()
    cols = ("j.id, j.title, j.location, j.company, j.category_path, j.role_type, j.org_type, j.employment_type, j.location_scope, j.work_arrangement,"
            " j.education_req, j.visa_supported, j.hires_globally, j.visa_likelihood, j.visa_basis, j.inferred_signals, j.tech_stack, d.description")
    with conn.cursor(name="facts_retag", cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.itersize = 1000
        cur.execute(f"SELECT {cols} FROM jobs j LEFT JOIN job_descriptions d ON d.fingerprint = j.fingerprint WHERE j.is_active AND (j.hires_globally"
                    " OR j.employment_type = 'full_time' AND (j.title ~* '\\mprn\\M' OR d.description ~* '(schedule|shift details|shifts? available)\\s*:'))")
        for r in cur:
            text = r["description"] or ""
            text = description_store.plain_text(text) if description_store.is_markup(text) else text
            said = f"{r['title'] or ''}\n{text}".lower()
            old = (r["hires_globally"], r["employment_type"], _f(r["visa_likelihood"]), r["visa_basis"])
            new = list(old)
            if r["hires_globally"] and text and not detect_hires_globally(said):
                new[0] = None
            if r["employment_type"] == "full_time":
                got = classify_employment_type(said, title=r["title"] or "", entry_level=False)
                new[1] = got if got == "part_time" else new[1]
            if new == list(old):
                continue
            if new[0] != old[0]:
                moves["hires anywhere -> not stated"] += 1
            if new[1] != old[1]:
                moves[f"{old[1]} -> {new[1]}"] += 1
            if r["visa_supported"] is None:
                new[2:] = infer_row({**r, "hires_globally": new[0], "employment_type": new[1]})[2:4]
            todo.append(tuple(new) + (r["id"],))
            undo.append({"id": r["id"], "hires_globally": old[0], "employment_type": old[1], "visa_likelihood": old[2], "visa_basis": old[3]})
    conn.commit()
    print(f"{len(todo)} active rows carry a misread fact")
    for k, n in moves.most_common():
        print(f"    {k:40} {n}")
    if not todo or not apply_changes:
        print("(dry run - pass --apply to write)" if todo else "nothing to do")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / "undo" / f"facts_undo_{stamp}.json"
    undo_path.parent.mkdir(exist_ok=True)
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, "UPDATE jobs SET hires_globally = %s, employment_type = %s, visa_likelihood = %s, visa_basis = %s"
                                               " WHERE id = %s", todo[i:i + 2000])
            conn.commit()
    print("done")


def degrees_pass(conn, apply_changes):
    """Re-read the degree on stored rows that ask for a master's or a doctorate: until 3 January 2027 "LLM" (a language model)
    was read as the law degree, so every AI role that stated no degree asked for a master's. Without a text the row changes
    only when it carries the skill, which is what the word really was."""
    todo, undo, moves, scanned = [], [], Counter(), 0
    with conn.cursor(name="degrees_retag") as cur:
        cur.itersize = 1000
        cur.execute("SELECT j.id, j.title, d.description, j.education_req, j.inferred_signals, 'llm' = ANY(COALESCE(j.tech_stack, '{}'))"
                    " FROM jobs j LEFT JOIN job_descriptions d ON d.fingerprint = j.fingerprint WHERE j.is_active"
                    " AND j.education_req IN ('masters', 'phd') AND NOT COALESCE(j.inferred_signals, '{}') && ARRAY['education', 'education_field']")
        for jid, title, text, edu, inferred, llm in cur:
            scanned += 1
            if not text and not (llm and edu == "masters"):
                continue
            j = JobPosting(target_id="", company="", title=title or "", url="", location="",
                           description=(description_store.plain_text(text) if description_store.is_markup(text) else text) if text else "")
            if j.education_req == edu:
                continue
            marks = ("education", "education_field")
            now = [s for s in inferred or [] if s not in marks] + [s for s in j.inferred_signals or [] if s in marks]
            moves[f"{edu} -> {j.education_req}{' (usual for the field)' if set(now) & set(marks) else ''}"] += 1
            todo.append((j.education_req, now, jid))
            undo.append({"id": jid, "education_req": edu, "inferred_signals": inferred})
    conn.commit()
    print(f"scanned {scanned} active rows asking for a master's or a doctorate; {len(todo)} change")
    for k, n in moves.most_common(20):
        print(f"    {k:50} {n}")
    if not todo or not apply_changes:
        print("(dry run - pass --apply to write)" if todo else "nothing to do")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / "undo" / f"degrees_undo_{stamp}.json"
    undo_path.parent.mkdir(exist_ok=True)
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo: {undo_path}")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, "UPDATE jobs SET education_req = %s, inferred_signals = %s WHERE id = %s", todo[i:i + 2000])
            conn.commit()
    print("done")


def shifts_pass(conn, apply_changes):
    """Fill `shifts` on stored rows nobody has read for it, from the title and the text we keep. New and re-read rows get
    it at ingest. Only ever fills an empty value, so it needs no undo file. A row that says nothing stays empty: writing
    "nothing" on hundreds of thousands of wide rows would cost the disk far more than reading them again each week."""
    todo, found, scanned = [], Counter(), 0
    with conn.cursor(name="shifts_retag") as cur:
        cur.itersize = 2000
        cur.execute("SELECT j.id, j.title, d.description FROM jobs j LEFT JOIN job_descriptions d ON d.fingerprint = j.fingerprint"
                    " WHERE j.is_active AND j.shifts IS NULL AND (j.title ~* %s OR d.description ~* %s)", (ANY_WORD, ANY_WORD))
        for jid, title, text in cur:
            scanned += 1
            got = classify_shifts(title, description_store.plain_text(text) if text and description_store.is_markup(text) else text)
            if got:
                todo.append((got, jid))
                found.update(got)
    conn.commit()
    print(f"scanned {scanned} active rows that may name a shift; {len(todo)} do")
    for k, n in found.most_common():
        print(f"    {k:14} {n}")
    if not todo or not apply_changes:
        print("(dry run - pass --apply to write)" if todo else "nothing to do")
        return
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_values(
                cur, "UPDATE jobs j SET shifts = string_to_array(v.s, ',') FROM (VALUES %s) v(s, id)"
                     " WHERE j.id = v.id AND j.shifts IS NULL", [(",".join(g), jid) for g, jid in todo[i:i + 2000]])
            conn.commit()
    print("done")


async def _fetch_texts(rows, concurrency=6):
    """{id: description} read from the employer's page, for rows with none stored."""
    import httpx
    targets = {t["id"]: t for t in json.loads((Path(__file__).parent / "targets.json").read_text("utf-8"))}
    gate, out = asyncio.Semaphore(concurrency), {}
    async with httpx.AsyncClient(follow_redirects=True, timeout=30,
                                 headers={"User-Agent": _scraper.BOT_UA}) as client:
        async def one(r):
            async with gate:
                text = await _scraper.fetch_description(
                    client, SimpleNamespace(url=r["url"]), targets.get(r["target_id"]) or {"id": r["target_id"]})
            if text and len(text) > 200:
                out[r["id"]] = text
        await asyncio.gather(*(one(r) for r in rows if r["url"]), return_exceptions=True)
    return out


def visa_pass(conn, apply_changes):
    """Re-read sponsorship for active rows after a detector change (see visa_row)."""
    todo, undo, moves, missing, scanned = [], [], Counter(), [], 0

    def judge(r, text):
        new = visa_row(r, text)
        if new is None:
            return
        moves[f"{r['visa_supported']} -> {new[0]}" + ("" if text else "  (no text to check)")] += 1
        todo.append(new + (r["id"],))
        undo.append({"id": r["id"], **{c: r[c] for c in VISA_COLS}})

    # Server-side cursor: the descriptions of the whole index do not fit in memory at once.
    with conn.cursor(name="visa_retag", cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            "SELECT j.id, j.title, j.location, j.url, j.target_id, j.company, j.location_scope, j.category_path,"
            " j.role_type, j.org_type, j.employment_type, j.work_arrangement, j.hires_globally,"
            " j.visa_supported, j.visa_likelihood::float AS visa_likelihood, j.visa_basis,"
            " j.inferred_signals, d.description"
            " FROM jobs j LEFT JOIN job_descriptions d ON d.fingerprint = j.fingerprint"
            " WHERE j.is_active AND (j.visa_supported IS TRUE OR d.description ~* %s)",
            (VISA_TEXT_HINT,))
        for r in cur:
            scanned += 1
            text = r.pop("description")
            if text:
                judge(r, text)
            elif r["visa_supported"] is True:
                missing.append(r)
    conn.commit()
    print(f"scanned {scanned} active rows; {len(missing)} say 'sponsors' with no stored description")
    if missing:
        fetched = asyncio.run(_fetch_texts(missing))
        print(f"  fetched {len(fetched)} of them from the employer's page")
        for r in missing:
            judge(r, fetched.get(r["id"]))
    print(f"{len(todo)} rows would change")
    for k, n in moves.most_common():
        print(f"    {k:40} {n}")
    if not apply_changes:
        print("\n(dry run - pass --apply to write)")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = Path(__file__).parent / f"visa_undo_{stamp}.json"
    undo_path.write_text(json.dumps(undo), encoding="utf-8")
    print(f"  undo: {undo_path}")
    _write_visa(conn, todo)


def restore_visa(conn, undo_json, apply_changes):
    todo = [tuple(u[c] for c in VISA_COLS) + (u["id"],)
            for u in json.loads(Path(undo_json).read_text("utf-8"))]
    print(f"{len(todo)} rows to restore")
    if apply_changes:
        _write_visa(conn, todo)


def _write_visa(conn, todo):
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, VISA_SQL, todo[i:i + 2000])
            conn.commit()
            print(f"  wrote {min(i + 2000, len(todo))}/{len(todo)}")
    print("done")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="actually write changes")
    ap.add_argument("--only-untagged", action="store_true",
                    help="only rows that still look like scraper defaults")
    ap.add_argument("--force", action="store_true",
                    help="reclassify even where the stored value is more specific; use "
                         "only after deliberately changing the matchers")
    ap.add_argument("--seniority-floor", action="store_true",
                    help="only repair stored rows whose title names direct reports but "
                         "whose role_type says entry level (see seniority_floor)")
    ap.add_argument("--rank-numerals", action="store_true",
                    help="only raise stored rows whose title carries a grade suffix "
                         "(Engineer II/III) to that grade (see rank_numerals)")
    ap.add_argument("--locations", action="store_true",
                    help="only re-derive location_scope/location_scopes from the stored "
                         "location text (see locations)")
    ap.add_argument("--misread-only", action="store_true",
                    help="with --locations: only the places a rule once misread (MISREAD_PLACES)")
    ap.add_argument("--false-skills", action="store_true",
                    help="drop stored skills read out of an everyday word (see FALSE_SKILLS)")
    ap.add_argument("--title-levels", action="store_true",
                    help="only re-read the level from the title and move rows that cross the "
                         "entry/mid/senior line (see title_levels)")
    ap.add_argument("--title-years", action="store_true",
                    help="raise yoe_min / lift internship+new_grad where the title states years (#158)")
    ap.add_argument("--student-types", action="store_true",
                    help="non-entry rows a description typed as internship/apprenticeship/trainee (see student_types)")
    ap.add_argument("--restore-student-types", metavar="UNDO_JSON", default="",
                    help="restore employment_type from a --student-types undo file where the title "
                         "now names it (see restore_student_types)")
    ap.add_argument("--domains", action="store_true",
                    help="repair description-only domain claims the category contradicts (see domains)")
    ap.add_argument("--rejoin-levels", action="store_true",
                    help="restore yoe_min 0 on internship/new_grad rows a title-only retag split (see rejoin_levels)")
    ap.add_argument("--infer-locations", action="store_true",
                    help="only place 'unspecified' rows from feed prefixes and the employer's country "
                         "(see infer_locations)")
    ap.add_argument("--levels", action="store_true",
                    help="only repair levels flagged as guessed that the posting did state (see levels)")
    ap.add_argument("--categories", action="store_true",
                    help="only fill category_path on rows with none, from the title (see categories)")
    ap.add_argument("--recategorize", action="store_true",
                    help="with --categories: also move rows whose title now names another field")
    ap.add_argument("--inference", action="store_true",
                    help="only re-apply inference defaults + title skills (see inference_pass)")
    ap.add_argument("--visa", action="store_true",
                    help="only re-read stated sponsorship from the posting text (see visa_pass)")
    ap.add_argument("--clearance", action="store_true",
                    help="read clearance and citizenship requirements from stored texts; such a role cannot sponsor")
    ap.add_argument("--employer-skills", action="store_true",
                    help="take off skills that only the employer's own repeated sentences name (see employer_skills)")
    ap.add_argument("--facts", action="store_true",
                    help="re-read 'hires anywhere' and part-time work on stored rows (see facts_pass)")
    ap.add_argument("--degrees", action="store_true",
                    help="re-read the degree of rows asking for a master's or a doctorate: 'LLM' is not one")
    ap.add_argument("--years", action="store_true",
                    help="re-read the years of rows asking for ten or more: an age or the employer's history is not experience")
    ap.add_argument("--shifts", action="store_true",
                    help="fill when the work is done (shift_tags) on rows not read for it yet")
    ap.add_argument("--shortage", action="store_true",
                    help="put the official shortage lists on the sponsorship estimate of stored rows")
    ap.add_argument("--restore-visa", metavar="UNDO_JSON", default="",
                    help="write back the values a --visa --apply run replaced")
    ap.add_argument("--dsn", default=DB_DSN)
    args = ap.parse_args()

    if args.visa:
        visa_pass(psycopg2.connect(args.dsn), args.apply)
        return
    if args.clearance:
        clearance_pass(psycopg2.connect(args.dsn), args.apply)
        return
    if args.employer_skills:
        employer_skills(psycopg2.connect(args.dsn), args.apply)
        return
    if args.facts:
        facts_pass(psycopg2.connect(args.dsn), args.apply)
        return
    if args.degrees:
        degrees_pass(psycopg2.connect(args.dsn), args.apply)
        return
    if args.years:
        years_pass(psycopg2.connect(args.dsn), args.apply)
        return
    if args.shifts:
        shifts_pass(psycopg2.connect(args.dsn), args.apply)
        return
    if args.shortage:
        shortage_pass(psycopg2.connect(args.dsn), args.apply)
        return
    if args.restore_visa:
        restore_visa(psycopg2.connect(args.dsn), args.restore_visa, args.apply)
        return

    if args.inference:
        inference_pass(psycopg2.connect(args.dsn), args.apply)
        return
    if args.infer_locations:
        infer_locations(psycopg2.connect(args.dsn), args.apply)
        return
    if args.student_types:
        student_types(psycopg2.connect(args.dsn), args.apply)
        return
    if args.rejoin_levels:
        rejoin_levels(psycopg2.connect(args.dsn), args.apply)
        return
    if args.domains:
        domains(psycopg2.connect(args.dsn), args.apply)
        return
    if args.restore_student_types:
        restore_student_types(psycopg2.connect(args.dsn), args.restore_student_types, args.apply)
        return
    if args.title_years:
        title_years(psycopg2.connect(args.dsn), args.apply)
        return
    if args.title_levels:
        title_levels(psycopg2.connect(args.dsn), args.apply)
        return
    if args.false_skills:
        false_skills(psycopg2.connect(args.dsn), args.apply)
        return
    if args.levels:
        levels(psycopg2.connect(args.dsn), args.apply)
        return
    if args.categories:
        categories(psycopg2.connect(args.dsn), args.apply, args.recategorize)
        return
    if args.locations:
        locations(psycopg2.connect(args.dsn), args.apply, args.misread_only)
        return

    if args.rank_numerals:
        rank_numerals(psycopg2.connect(args.dsn), args.apply)
        return
    if args.seniority_floor:
        seniority_floor(psycopg2.connect(args.dsn), args.apply)
        return

    where = "is_active"
    if args.only_untagged:
        # The default-shaped fingerprint: never classified, or classified by the old
        # intern-or-everything-else rule.
        where += (" AND (role_type IN ('new_grad','') OR role_type IS NULL"
                  " OR (industry_domain = 'tech' AND yoe_min = 0"
                  "     AND (tech_stack = '{}' OR tech_stack IS NULL)))")

    conn = psycopg2.connect(args.dsn)
    # Every column the merge in classify() consults. Selecting only id/title/location/url
    # is what made the first version a blind overwrite.
    cols = ("id, title, location, url, industry_domain, role_type, yoe_min, grad_year, "
            "tech_stack, education_req, clearance_req, citizenship_req, employment_type, certifications, "
            "work_arrangement, visa_supported, relocation_supported, "
            "visa_likelihood, visa_basis")
    with conn.cursor() as cur:
        cur.execute(f"SELECT {cols} FROM jobs WHERE {where};")
        rows = cur.fetchall()
    print(f"scanned {len(rows)} rows")

    updates, dom_moves, role_moves = [], Counter(), Counter()
    for r in rows:
        (jid, title, location, url, old_dom, old_role) = r[:6]
        existing = {
            "industry_domain": old_dom, "role_type": old_role, "yoe_min": r[6],
            "grad_year": r[7], "tech_stack": r[8], "education_req": r[9],
            "clearance_req": r[10], "citizenship_req": r[11], "employment_type": r[12], "certifications": r[13],
            "work_arrangement": r[14], "visa_supported": r[15],
            "relocation_supported": r[16], "visa_likelihood": r[17],
            "visa_basis": r[18],
        }
        vals = classify(title, location, url, existing, force=args.force)
        if vals[0] != old_dom:
            dom_moves[f"{old_dom} -> {vals[0]}"] += 1
        if vals[1] != old_role:
            role_moves[f"{old_role} -> {vals[1]}"] += 1
        updates.append(vals + (jid,))

    print(f"\n  domain reclassifications ({sum(dom_moves.values())}):")
    for k, n in dom_moves.most_common(12):
        print(f"    {k:38} {n}")
    print(f"\n  seniority reclassifications ({sum(role_moves.values())}):")
    for k, n in role_moves.most_common(12):
        print(f"    {k:38} {n}")

    if not args.apply:
        print("\n(dry run - pass --apply to write)")
        return

    with conn.cursor() as cur:
        for i in range(0, len(updates), 2000):
            cur.executemany(UPDATE_SQL, updates[i:i + 2000])
            conn.commit()
            print(f"  wrote {min(i + 2000, len(updates))}/{len(updates)}")
    print("done")


if __name__ == "__main__":
    main()
