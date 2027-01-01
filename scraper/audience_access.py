"""Which hiring-intelligence endpoints an organisation seat may call, by audience.

An organisation is tagged by staff with one audience (organizations.AUDIENCES). A seat in it
sees that audience's workspace and nothing else, on the web (/api/intel/*) and over an API
key or the MCP connector (/v1/intel/*). The rule lives here, once, and is applied
server-side at both doors, so hiding a tab in the browser is never the control.

* Staff (platform_role admin/analyst, and the dev bypass) are not seats and are never
  restricted: callers pass `audience_ctx=None` for them.
* A seat in an org with no audience gets 403 `workspace_pending` on everything except
  `settings` (which carries the "being set up" message to the page).
* An endpoint nobody classified is denied to seats. test_audience_access fails when a new
  endpoint is added to INTEL_API_DOCS without being placed here.

How the workspaces map to endpoints: SHARED are the tools every workspace has (role
explorer, geography, visa, news, data) plus the lm_* building blocks every persona page
reads. The rest belong to exactly one audience.
"""
from __future__ import annotations

from typing import Optional

PENDING_MESSAGE = ("Your workspace is being set up. Our team is preparing the views for your "
                   "organisation; you will get access without doing anything. Questions: "
                   "hello@guaqai.me.")

SHARED = frozenset({
    "settings", "data", "sectors", "roles", "facets", "geography", "visa", "visa_series", "visa_breaks",
    "news", "entity", "company", "overview", "flow", "technologies", "vendors", "skills",
    "skill_trends", "lm_meta", "lm_breakdown", "lm_skills", "lm_concepts", "lm_employers",
    "lm_flow", "lm_match", "lm_skill_groups",
    # pickers and concept/skill tools every workspace uses (feat/investor-markets-pickers)
    "lm_search", "lm_resolve", "lm_skill_tree", "lm_concept_check",
    # the evidence drawer: the postings behind any number, in every workspace
    "lm_roles",
})

BY_AUDIENCE = {
    "university": frozenset({"lm_curriculum", "lm_programmes", "lm_programme", "lm_programme_compare",
                             "lm_unit", "lm_unit_compare"}),
    "government": frozenset({"lm_region", "lm_regions", "lm_fdi", "lm_clusters", "lm_coverage"}),
    "private_markets": frozenset({"lm_changes", "lm_portfolio", "lm_company", "lm_peers", "lm_screener", "lm_market_map",
                                  "lm_radar", "lm_portfolio_skills"}),
    "public_markets": frozenset({"tickers", "series", "compare", "movers", "earnings", "lifecycle", "signals", "screener",
                                 "brief", "brief_roles", "name", "evidence", "check_names"}),
}

# Every endpoint a seat can reach is in exactly one of these.
CLASSIFIED = SHARED.union(*BY_AUDIENCE.values())


def audience_of(endpoint: str) -> Optional[str]:
    """The one audience an endpoint belongs to, or None when it is shared or unknown."""
    for aud, names in BY_AUDIENCE.items():
        if endpoint in names:
            return aud
    return None


def allowed(audience: Optional[str], endpoint: str) -> bool:
    if endpoint in SHARED:
        return True
    return bool(audience) and endpoint in BY_AUDIENCE.get(audience, ())


def decide(audience_ctx: Optional[dict], endpoint: str):
    """(ok, status, body) for one request.

    `audience_ctx` is None for staff (unrestricted) or {"audience": <str|None>} for a seat.
    """
    if audience_ctx is None:
        return True, 200, None
    aud = audience_ctx.get("audience")
    if not aud:
        if endpoint == "settings":
            return True, 200, None
        return False, 403, {"error": "workspace_pending", "message": PENDING_MESSAGE}
    if allowed(aud, endpoint):
        return True, 200, None
    return False, 403, {
        "error": "audience_forbidden",
        "message": f"{endpoint} is not part of your organisation's workspace.",
        "audience": aud}
