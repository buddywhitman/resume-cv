"""Loosen a feed's filters, one step at a time, so nobody is ever shown zero roles.

Categories, employment types and cities are unreliable on a lot of roles (a role can sit in
several categories, many have no employment type, "trainee" is an internship in much of the
world), and people pick adjacent fields without exploring onboarding. So when the exact filters
leave too little, loosen them in this order, cheapest loss of precision first:

  1. role types   internship also takes trainee roles; new grad also takes full-time roles asking
                  for at most one year of experience
  2. category     leaf -> parent -> top level -> top level plus the fields next to it
  3. cities       dropped (remote roles were never excluded by them)
  4. soft chips   work mode, company type, employment type, paid-only, direct-only, hidden sources
  5. category     dropped, along with the saved field / kind / employment-type answers
  6. role types   dropped
  7. floor        every preference dropped: the newest live roles

Eligibility (work authorisation, education, years of experience) is never loosened by steps 1-6;
only the floor, which exists so the answer is never empty, drops it. Rows that matched an earlier,
tighter step always rank above rows only a looser step let in (see build_feed_relaxed).

Pure functions only: nothing here touches the database.
"""
import copy

import taxonomy

# Two work modes, not three. What decides whether someone can take a role is whether it needs
# them at an office; "hybrid" and "in office" both do. Older saved answers and labels map here.
WORK_MODE_IDS = {
    "remote": "remote", "work from home": "remote", "wfh": "remote",
    "office": "office", "on_site": "office", "onsite": "office", "on-site": "office",
    "in office": "office", "in-office": "office", "hybrid": "office",
    "in office or hybrid": "office", "office or hybrid": "office",
}


def normalize_work_modes(values) -> list:
    """"remote" / "office" from ids or labels. Anything unrecognised is dropped, never matched.

    A saved answer of "In office" used to reach the query as the literal string and matched
    no row, which alone emptied a feed."""
    out = []
    for v in values or []:
        mode = WORK_MODE_IDS.get(str(v).strip().lower())
        if mode and mode not in out:
            out.append(mode)
    return out


def parent_path(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else path


def widen_categories(paths) -> list:
    return sorted({parent_path(p) for p in paths or []})


_SOFT = {"work_modes": [], "org_types": [], "employment_kinds": [], "exclude_unpaid": False,
         "exclude_aggregators": False, "excluded_sources": []}


def steps(args: dict, prefs: dict):
    """Yield (label, args, prefs) cumulatively looser. `args` are build_scored_jobs keyword
    arguments, `prefs` the parsed saved profile; neither is mutated."""
    a, p = copy.deepcopy(args), copy.deepcopy(prefs)

    def cats():
        return list(a.get("categories") or p.get("categories") or [])

    def set_cats(v):
        if a.get("categories"):
            a["categories"] = v
        else:
            p["categories"] = v

    a["broaden_roles"] = True
    yield "role types (trainee, entry-level full time)", copy.deepcopy(a), copy.deepcopy(p)

    for label in ("category (parent)", "category (top level)"):
        now = cats()
        wider = widen_categories(now)
        if wider != sorted(set(now)):
            set_cats(wider)
            yield label, copy.deepcopy(a), copy.deepcopy(p)

    now = cats()
    near = taxonomy.adjacent_roots(now)
    if now and sorted(near) != sorted(set(now)):
        set_cats(near)
        yield "related fields", copy.deepcopy(a), copy.deepcopy(p)

    a["cities"], p["cities"] = [], []
    yield "city", copy.deepcopy(a), copy.deepcopy(p)

    a.update(copy.deepcopy(_SOFT))
    for k in ("modes", "kinds", "employment_types", "fields"):
        p[k] = []
    yield "work mode, company type, employment type", copy.deepcopy(a), copy.deepcopy(p)

    a["categories"], p["categories"] = [], []
    yield "category", copy.deepcopy(a), copy.deepcopy(p)

    a["role_types"] = []
    a["role_type_filter"] = "all"
    # A domain the user picked on purpose (a chip) is never dropped: a slice that mixes other
    # fields is a wrong answer, not a softer one. Saved field answers were dropped above.
    yield "role type", copy.deepcopy(a), copy.deepcopy(p)

    a.update({"location_scopes": [], "location_scope": "all", "work_mode": "all",
              "visa_required": False, "routes": None, "auth_mode": "all"})
    p = {}
    yield "everything else (newest live roles)", copy.deepcopy(a), copy.deepcopy(p)
