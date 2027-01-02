#!/usr/bin/env python3
"""Guaq AI jobs - an MCP server, so an LLM can query the index directly.

Run it from any MCP host (Claude Desktop, Claude Code, an agent framework):

    {
      "mcpServers": {
        "guaq": {
          "command": "python",
          "args": ["/path/to/guaq_mcp.py"],
          "env": {"GUAQ_API_KEY": "guaq_sk_..."}
        }
      }
    }

WHY THIS IS HAND-WRITTEN JSON-RPC
---------------------------------
The MCP wire protocol over stdio is JSON-RPC 2.0 with three methods that matter
(initialize, tools/list, tools/call). Implementing them directly is about a hundred lines
and costs the user no `pip install` - which matters because this file runs on the
customer's machine, not ours, often inside a locked-down Python where adding a dependency
is a ticket. If this ever needs resources, prompts or sampling, take the SDK then.

TWO THINGS IT IS CAREFUL ABOUT
------------------------------
1. RESULTS ARE TRIMMED FOR A CONTEXT WINDOW, NOT FOR A DATAFRAME. A tool call returns at
   most 50 rows and a short field set. An LLM asked to summarise a market does not need
   the apply URL of every one of 40,000 postings, and filling its context with them makes
   the answer worse, not better. Bulk pulls go through export_jobs, which writes a file.

2. AN ERROR COMES BACK AS TEXT THE MODEL CAN ACT ON. A quota refusal or an upgrade
   requirement is reported in words ("your plan does not include market signals"), not as
   a transport-level failure, so the model tells the user what to do instead of retrying
   a call that will never succeed.
"""
from __future__ import annotations

import json
import os
import sys
import traceback

from guaq_client import Guaq, GuaqError

# Newest first. initialize echoes the client's version when we know it, else our newest, as
# the MCP lifecycle spec requires; the stdio server and the remote /mcp endpoint share this.
SUPPORTED_PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]
# icons/websiteUrl (MCP Implementation fields): without them a client falls back to a favicon
# lookup, and Claude looks up the registrable domain guaqai.me, which is the Guaq AI company
# mark rather than Employed's.
SERVER_INFO = {"name": "guaq-jobs", "title": "Employed by Guaq AI", "version": "1.3.0",
               "websiteUrl": "https://jobs.guaqai.me",
               "icons": [{"src": "https://jobs.guaqai.me/assets/brand/logo-square-512.png",
                          "mimeType": "image/png", "sizes": ["512x512"]},
                         {"src": "https://jobs.guaqai.me/assets/brand/logo-square.svg",
                          "mimeType": "image/svg+xml", "sizes": ["any"]}]}
# Server instructions and every tool description describe; they never direct. No "ask the
# person first", "only when they ask", "call X before Y", no pricing or upgrade prompts,
# nothing about other servers. OpenAI's review held the 2026-10-13 instructions for "further
# review" over one such sentence, and Claude's directory makes the submitter attest that tool
# descriptions carry no instructions about model behaviour. Confirmation before a write comes
# from the annotations (readOnlyHint/destructiveHint), which the hosts act on themselves.
INSTRUCTIONS = (
    "Employed indexes live job postings read from employers' own applicant-tracking "
    "systems: over 13,000 employer boards (December 2026). Tools search and count roles, "
    "open a posting and describe employers. Account tools read and edit the signed-in "
    "person's job-search profile, ranked feed, application tracker and new-role alerts. "
    "Tools named market_ and intel_ give hiring statistics to organisation accounts. Visa "
    "sponsorship marked 'likely' is an inference from the posting, not a confirmation.")

# The exact values the API stores. Hardcoded, not imported from taxonomy/sector_adapters:
# this file is downloaded standalone from /v1/mcp and runs beside guaq_client.py only.
# tests/test_guaq_mcp.py fails if these drift from the server's own vocabularies. They
# matter more here than anywhere: an LLM copies the description literally, and one wrong
# spelling ("full-time" for full_time) is a silent zero-row answer, not an error.
DOMAINS = ["ai_ml", "business", "consulting", "data", "design_media", "devops_cloud",
           "embedded", "finance", "hardware_engineering", "hr_people", "law_policy",
           "life_sciences", "marketing", "operations", "product", "research", "security",
           "tech", "unspecified"]
EMPLOYMENT_TYPES = ["internship", "apprenticeship", "trainee", "new_grad_program",
                    "campus_hire", "full_time", "part_time", "contract", "permanent",
                    "fellowship", "postdoc", "freelance", "volunteer"]
ROLE_TYPES = ["internship", "new_grad", "junior", "mid", "senior", "lead_exec",
              "founding_engineer"]
WORK_MODES = ["remote", "hybrid", "on_site", "unspecified"]
SHIFTS = ["day", "evening", "night", "rotating", "weekend", "as_needed"]
VISA = ["stated", "likely", "refused"]

_FILTERS = {
    "q": "Text to match in the job title or company name.",
    "company": "Employer name, case-insensitive. Comma-separated for several.",
    "domain": "Industry domain (exact id).",
    "category": "Taxonomy path prefix, e.g. 'engineering/software' - matches that node and everything under it.",
    "role_type": "Seniority tier.",
    "employment_type": "Employment type - the exact id, with underscores (full_time, part_time).",
    "location_scope": "Country bucket, lowercase: india, us, uk, sg, or a lowercase ISO "
                      "country code for anywhere else (de, ca, jp, ...); also remote, "
                      "multiple, unspecified. India is 'india' (not 'in') and the UK is "
                      "'uk' (not 'gb'). There is no 'eu' bucket.",
    "city": "City name. Matched as a substring with synonyms, so 'bangalore' also finds 'Bengaluru'.",
    "work_mode": "Work arrangement.",
    "shift": "When the work is done, as the posting states it. as_needed is PRN, per diem or casual work. "
             "Most office roles state none.",
    "skills": "A skill the posting names, in any field: python, kubernetes, autocad, financial modeling. "
              "Comma-separated for several; a role naming any of them matches.",
    "visa": "stated (the posting says it sponsors), likely (stated or inferred), or refused.",
    "yoe_min": "Minimum years of experience.",
    "yoe_max": "Maximum years of experience.",
    "grad_year": "Graduating cohort the role targets.",
    "seen_after": "ISO date. Only roles confirmed live on or after this date.",
    "seen_before": "ISO date. Only roles last confirmed live before this date (no longer re-seen).",
    "posted_after": "ISO date. Only roles posted on or after this date (the employer's date, else first seen).",
    "posted_before": "ISO date. Only roles posted before this date (the employer's date, else first seen).",
}
_ENUMS = {"domain": DOMAINS, "employment_type": EMPLOYMENT_TYPES, "role_type": ROLE_TYPES,
          "work_mode": WORK_MODES, "shift": SHIFTS, "visa": VISA}

_FILTER_SCHEMA = {k: dict({"type": "string", "description": v},
                          **({"enum": _ENUMS[k]} if k in _ENUMS else {}))
                  for k, v in _FILTERS.items()}

TOOLS = [
    {
        "name": "search_jobs",
        "title": "Search live jobs",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to find specific open roles. Searches live job postings "
                       "read from employers' own application systems, over 13,000 employer boards (December 2026), and returns "
                       "at most 50 rows (title, employer, location, seniority, posted "
                       "date, visa signal, apply url) plus has_more/next_cursor. "
                       "count_jobs gives the total for the same filters.",
        "inputSchema": {
            "type": "object",
            "properties": dict(_FILTER_SCHEMA,
                               limit={"type": "integer",
                                      "description": "Rows to return, 1-50. Default 25."},
                               cursor={"type": "integer",
                                       "description": "next_cursor from a previous "
                                                      "search_jobs call, for the next "
                                                      "page."}),
        },
    },
    {
        "name": "count_jobs",
        "title": "Count matching jobs",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this when the question is 'how many' or 'what share' rather "
                       "than about specific roles. Returns the number of live postings "
                       "matching a set of filters, without listing them.",
        "inputSchema": {"type": "object", "properties": dict(_FILTER_SCHEMA)},
    },
    {
        "name": "get_job",
        "title": "Get one job posting",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to read every field of one posting by its numeric id (the "
                       "id field of a search_jobs row). visa_quote is the employer's own "
                       "sentence on sponsorship when the posting has one. The full description "
                       "is on the employer's page, at url.",
        "inputSchema": {"type": "object",
                        "properties": {"id": {"type": "integer"}},
                        "required": ["id"]},
    },
    {
        "name": "list_companies",
        "title": "List hiring employers",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to see which employers are hiring. Returns employers "
                       "with their live role counts, most roles first. Accepts the same "
                       "filters as search_jobs, so it answers 'who is hiring quant "
                       "developers in Bengaluru' directly.",
        "inputSchema": {
            "type": "object",
            "properties": dict(_FILTER_SCHEMA,
                               limit={"type": "integer", "description": "Default 50."}),
        },
    },
    {
        "name": "company_profile",
        "title": "Employer hiring profile",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to research one employer. Returns its hiring profile: "
                       "open roles, seniority mix, function mix, top cities, "
                       "technologies, longest-open roles, and the flow of postings over "
                       "recent weeks. To compare employers, use function_mix_pct and "
                       "seniority_mix_pct (each employer's share of its own open roles): the "
                       "raw counts in function_mix reflect company size, not emphasis. "
                       "Function names are the top level of the category tree, for example "
                       "engineering, product, operations, data_ai, sales.",
        "inputSchema": {"type": "object",
                        "properties": {"name": {"type": "string"}},
                        "required": ["name"]},
    },
    {
        "name": "export_jobs",
        "title": "Export jobs to a file",
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
        "description": "Local stdio server only (not offered by the hosted connector). "
                       "Write every matching posting to a file on this machine (jsonl, "
                       "csv or parquet) for analysis of the whole matching set. "
                       "Requires an eligible plan.",
        "inputSchema": {
            "type": "object",
            "properties": dict(
                _FILTER_SCHEMA,
                path={"type": "string", "description": "Where to write the file."},
                format={"type": "string", "enum": ["jsonl", "csv", "parquet"]}),
            "required": ["path"],
        },
    },
    {
        "name": "get_my_profile",
        "title": "Your Employed profile",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to read the signed-in person's saved job-search profile: "
                       "stage (student or working), education, graduation date, target "
                       "categories, skills, cities, countries, work authorisation, "
                       "employment types, experience range, plan and whether onboarding "
                       "is complete.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "profile_options",
        "title": "Profile field values",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to look up the exact ids each profile field accepts "
                       "(the values update_my_profile takes): category paths with their names and specialities, country "
                       "codes with the work-authorisation statuses offered there, "
                       "employment types, education levels, cities and tracker statuses.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "update_my_profile",
        "title": "Update your profile",
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to set or change the signed-in person's profile, which "
                       "decides what their feed shows. It overwrites the saved value of "
                       "every field it is given and keeps every field it is not given. "
                       "Values are the ids from profile_options; an unknown id is refused "
                       "with the reason. A list field is replaced as a whole (the full list "
                       "of cities, not just the new one). completed=true marks onboarding "
                       "finished, so the web app skips it.",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "stage": {"type": "string", "enum": ["in_college", "professional"],
                          "description": "Still studying, or already working."},
                "college": {"type": "string"},
                "branch": {"type": "string", "description": "Degree or major."},
                "field_of_study": {"type": "string"},
                "cgpa": {"type": "number"},
                "education": {"type": "string", "enum": ["high_school", "diploma", "bachelors", "masters", "phd"],
                              "description": "Highest qualification held or being studied for."},
                "education_status": {"type": "string", "enum": ["pursuing", "completed"]},
                "grad_month": {"type": "integer", "minimum": 1, "maximum": 12},
                "grad_year": {"type": "integer", "minimum": 2000, "maximum": 2100},
                "exp": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2,
                        "description": "[min, max] years of experience wanted, e.g. [0, 2]."},
                "work_history": {"type": "array", "maxItems": 20, "items": {
                                     "type": "object", "additionalProperties": False, "required": ["title"],
                                     "properties": {"title": {"type": "string"}, "employer": {"type": "string"},
                                                    "start": {"type": "string", "description": "YYYY-MM or YYYY"},
                                                    "end": {"type": "string", "description": "YYYY-MM; empty while they still work there"}}},
                                 "description": "Jobs they have had. Sent whole: it replaces the saved list. Roles like these rank a little higher."},
                "categories": {"type": "array", "items": {"type": "string"},
                               "description": "Category paths from profile_options, or a path plus one of its specialities, e.g. healthcare/nursing/icu."},
                "skills": {"type": "array", "items": {"type": "string"}},
                "cities": {"type": "array", "items": {"type": "string"},
                           "description": "City names; synonyms match (bangalore finds Bengaluru)."},
                "location_countries": {"type": "array", "items": {"type": "string"},
                                       "description": "Country codes to work in: in, us, uk, de, sg, ..."},
                "work_auth": {"type": "object",
                              "additionalProperties": {"type": "array", "items": {"type": "string"}},
                              "description": "Country code -> statuses held there, e.g. "
                                             "{\"in\": [\"citizen\"], \"us\": [\"need_sponsorship\"]}."},
                "routes": {"type": "array", "items": {"type": "string", "enum": ["authorized", "sponsored", "borderless"]},
                           "description": "How they could take a job: where already authorised, with visa sponsorship, or remote across borders."},
                "employment_types": {"type": "array", "items": {"type": "string", "enum": EMPLOYMENT_TYPES}},
                "shifts": {"type": "array", "items": {"type": "string", "enum": ["day", "evening", "night", "rotating"]},
                           "description": "Shifts they can work. Roles that state only other shifts move below the matches; roles that say nothing stay."},
                "modes": {"type": "array", "items": {"type": "string", "enum": ["remote", "office"]},
                          "description": "Work mode preference; office includes hybrid."},
                "leadership_track": {"type": "string", "enum": ["ic", "manager"]},
                "pay": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2,
                        "description": "[min, max] expected pay in thousands per year."},
                "completed": {"type": "boolean", "description": "Mark onboarding finished."},
            },
        },
    },
    {
        "name": "get_my_feed",
        "title": "Your ranked job feed",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this when the person asks what roles suit them. Returns their "
                       "personal feed: live roles they are eligible for, ranked against "
                       "their saved profile, with a match score. Some accounts see only "
                       "the top rows; the result says how many more there are.",
        "inputSchema": {"type": "object", "properties": {
            "q": {"type": "string", "description": "Optional text to match in title or company."},
            "sort": {"type": "string", "enum": ["match", "fresh"], "description": "Best match (default) or newest."},
            "posted_within_hours": {"type": "number", "description": "Only roles posted in the last N hours."},
            "page": {"type": "integer", "description": "0-based page, for the next page of the feed."},
            "limit": {"type": "integer", "description": "Rows to return, 1-25. Default 10."},
        }},
    },
    {
        "name": "list_my_applications",
        "title": "Your saved and applied roles",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to read the person's tracker (the Saved tab): every role "
                       "they saved or applied to, its current status, notes and history.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "track_job",
        "title": "Save a role or set its status",
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": False},
        "description": "Use this to save a role to the person's tracker or record progress "
                       "on it: saved, applied, oa, phone_screen, technical_interview, "
                       "behavioral_interview, onsite, offer, rejected, withdrawn, ghosted, "
                       "not_applied. On a role already tracked it replaces the current status "
                       "(earlier statuses stay in the role's history).",
        "inputSchema": {"type": "object", "properties": {
            "job_id": {"type": "integer", "description": "The id of a search_jobs or get_my_feed row."},
            "status": {"type": "string", "enum": ["saved", "applied", "oa", "phone_screen",
                                                   "technical_interview", "behavioral_interview",
                                                   "onsite", "offer", "rejected", "withdrawn",
                                                   "ghosted", "not_applied"],
                       "description": "Default saved."},
            "remarks": {"type": "string", "description": "Optional note, e.g. the interviewer's name."},
        }, "required": ["job_id"]},
    },
    {
        "name": "untrack_job",
        "title": "Remove a role from your tracker",
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to remove a role, and its status history, from the "
                       "person's tracker.",
        "inputSchema": {"type": "object", "properties": {"job_id": {"type": "integer"}},
                        "required": ["job_id"]},
    },
    {
        "name": "get_my_alerts",
        "title": "Your company and email alerts",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to see which employers the person follows for new-role "
                       "alerts and whether email alerts are on.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "follow_company",
        "title": "Follow an employer",
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to alert the person when an employer posts new roles. "
                       "If the person's account does not include alerts, the reply says so.",
        "inputSchema": {"type": "object", "properties": {"company": {"type": "string"}},
                        "required": ["company"]},
    },
    {
        "name": "unfollow_company",
        "title": "Stop following an employer",
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to stop new-role alerts for an employer.",
        "inputSchema": {"type": "object", "properties": {"company": {"type": "string"}},
                        "required": ["company"]},
    },
    {
        "name": "set_email_alerts",
        "title": "Turn email alerts on or off",
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
        "description": "Use this to turn the person's email digest of new matching roles "
                       "on or off, replacing the current setting. If the person's account "
                       "does not include email alerts, the reply says so.",
        "inputSchema": {"type": "object", "properties": {"enabled": {"type": "boolean"}},
                        "required": ["enabled"]},
    },
    {
        "name": "api_meta",
        "title": "Account, quota and filter values",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        "description": "Returns the caller's plan, remaining daily quota, and the exact "
                       "vocabularies the filters accept (domains, role types, cities).",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

# -- hiring intelligence: one tool per operation --------------------------------------------
# Directories reject a tool that picks its operation from an argument, so every /v1/intel
# view and /v1/signals view is its own tool with only the arguments that view reads.
def _s(description: str = "", **kw) -> dict:
    return {"type": "string", **({"description": description} if description else {}), **kw}


def _i(description: str = "") -> dict:
    return {"type": "integer", **({"description": description} if description else {})}


def _n(description: str) -> dict:
    return {"type": "number", "description": description}


_P = {
    "entity": _s("T:<ticker>, P:<parent>, S:<sector>, I:<industry>, M:<market-cap band>, "
                 "E:<employee band>, C:<company> or an employer name; several are comma-separated."),
    "key": _s("Value of dim, e.g. india or engineering."),
    "days": _i("Window in days (trial organisations: 30 at most)."),
    "dim": _s("Breakdown dimension.", enum=["total", "country", "city", "function", "seniority", "skill"]),
    "country": _s("Country, e.g. india."), "city": _s("City."),
    "limit": _i("Rows to return."), "min_roles": _i("Smallest number of live roles to include."),
    "min_base": _i("Smallest base a change is stated on."),
    "sort": _s("Sort order."), "sector": _s("Sector."),
    "category": _s("Vendor category, e.g. data_platform, cloud, bi, crm."),
    "weeks": _i("Weeks of history."),
    "kw": _s("Skills, phrases or preset ids, comma-separated."),
    "companies": _s("Company names, comma-separated (up to 500)."),
    "companies_nl": _s("Company names, one per line (for names with commas; up to 500)."),
    "q": _s("Text to find."),
    "c": _s("Concept as Name:kw1|kw2 or a preset id; several separated by ;."),
    "function": _s("Taxonomy root, e.g. engineering."),
    "seniority": _s("Role type, e.g. junior, senior."),
    "education": _s("Education requirement."), "yoe": _s("Experience band: 0-1, 2-4, 5-9 or 10+."),
    "arrangement": _s("Work arrangement: remote, hybrid or onsite."),
    "skill": _s("Skills, comma-separated; a role matching any one counts."),
    "career_level": _s("entry (intern, new grad, junior), mid or experienced.",
                       enum=["entry", "mid", "experienced"]),
    "industry": _s("Industry."), "funding_stage": _s("Funding stage."),
    "listed": _s("listed, private or unknown."), "hq": _s("Headquarters country."),
    "cap_band": _s("Market-cap band: mega, large, mid, small, micro or nano."),
    "employee_band": _s("Employee band, e.g. 10,001+."),
    "plevel": _s("Programme level.", enum=["certificate", "diploma", "ug", "pg", "doctoral"]),
}

# The live-index filters most persona views accept.
_FILTERS_LM = ("country", "state", "city", "region", "function", "category", "seniority", "education", "yoe",
               "career_level", "arrangement", "skill", "entity", "sector", "industry",
               "funding_stage", "listed", "hq", "cap_band", "employee_band")

# (tool name, endpoint, title, description, parameters, required)
_INTEL = [
    ("intel_tickers", "tickers", "Hiring by ticker", "Every mapped stock ticker with open roles and same-store change.", ("days",), ()),
    ("intel_resolve_entity", "entity", "Resolve an entity key", "Lists the employers behind one entity key, such as a ticker, sector or industry.", ("entity",), ("entity",)),
    ("intel_sectors", "sectors", "Hiring by sector or band", "Every sector, industry, market-cap band, employee band or funding stage with open roles and same-store change.", ("days", "level"), ()),
    ("intel_series", "series", "Daily hiring index", "Daily same-store hiring index for one entity, a dimension or the whole market.", ("entity", "days", "dim", "key"), ()),
    ("intel_compare", "compare", "Compare hiring across entities", "Same-store hiring of up to eight entities on one axis, with their function mix.", ("entity", "days", "dim", "key"), ("entity",)),
    ("intel_movers", "movers", "Largest hiring surges and declines", "Largest same-store surges and declines by company, ticker, sector, industry, band or market.", ("kind", "group", "days", "key", "min_base", "limit", "entity", "include_coverage"), ()),
    ("intel_geography", "geography", "Where an entity hires", "Countries or cities where an entity or the whole market is hiring.", ("entity", "days", "level"), ()),
    ("intel_visa", "visa", "Stated visa sponsorship", "Share of live roles that state visa sponsorship or refuse it, by country, company, ticker or function. Inferred likelihood is reported separately.", ("group", "country", "min_roles", "limit", "entity"), ()),
    ("intel_visa_history", "visa_series", "Visa sponsorship over time", "Stated visa sponsorship share over time.", ("entity", "country", "days"), ()),
    ("intel_visa_breaks", "visa_breaks", "Shifts in visa sponsorship", "Dated shifts in the stated sponsorship share per country (country=* for the market), same-store, with a bootstrap p-value and coverage events on our side.", ("country", "entity", "days", "min_roles", "at", "limit"), ()),
    ("intel_skill_momentum", "skills", "Momentum of named skills", "Share-of-mentions momentum for the skills given.", ("skills", "entity", "days"), ("skills",)),
    ("intel_skill_trends", "skill_trends", "Emerging and declining skills", "Emerging, declining and new skills by share of all mentions; with a vendor category, vendor share within it.", ("days", "limit", "min_mentions", "entity", "category"), ()),
    ("intel_lifecycle", "lifecycle", "Posting lifecycle", "Days open, same-day closes and repost rate for an entity.", ("entity", "days"), ("entity",)),
    ("intel_ticker_screener", "screener", "Ticker hiring screener", "Tickers ranked by same-store hiring change, with universe and sector percentiles.", ("days", "min_roles", "sector", "country", "index", "sort", "limit"), ()),
    ("intel_brief", "brief", "The week for a list of names", "One week for up to 50 tickers or companies: change on the same employers, what is unusual, what could not be measured and why, events, coming reports.", ("entity", "days"), ("entity",)),
    ("intel_brief_roles", "brief_roles", "Postings behind a change", "The postings opened, closed or open behind one name's change, with first and last seen, the closing reason, and how they add up to the change.", ("entity", "days", "state", "function", "country", "city", "skill", "kind", "limit", "offset"), ("entity",)),
    ("intel_name", "name", "One listed name in full", "One ticker or employer: hiring line against its sector's median, events and report dates, function, place and skill mix, growth against replacement (our proxy), and the employers and boards behind the ticker.", ("entity", "days"), ("entity",)),
    ("intel_evidence", "evidence", "Evidence and coverage", "How complete the hiring data is: read quality by day, our own method changes by date, index coverage, dataset first dates, every back-test run and conduct statements.", ("days",), ()),
    ("intel_check_names", "check_names", "Check a universe", "A verdict for each of up to 1,000 tickers or names: read completely, partly read, no board, not listed or ambiguous, with the reason.", ("names",), ("names",)),
    ("intel_hiring_signals", "signals", "Hiring momentum and events", "Hiring momentum (7, 28 and 90 day change, z-score) and dated events such as surge, freeze or mass removal for an entity.", ("entity", "days"), ("entity",)),
    ("intel_earnings_study", "earnings", "Hiring before earnings", "Hiring before each earnings report next to the share move. Descriptive only.", (), ()),
    ("intel_workforce_news", "news", "Workforce news", "Recent workforce news headlines for an entity, from a public news feed.", ("entity", "name", "topic"), ()),
    ("intel_vocabularies", "lm_meta", "Persona analytics vocabularies", "Vocabularies with live counts, concept and programme presets and limits.", (), ()),
    ("intel_breakdown", "lm_breakdown", "Pivot of live roles", "Live roles grouped by one or two dimensions.", ("by", "limit") + _FILTERS_LM, ("by",)),
    ("intel_skill_ranking", "lm_skills", "Ranked skills in demand", "Skills ranked with share, new in 30 days, 4-week growth and top employers; focus adds co-occurrence.", ("focus", "limit", "min_roles") + _FILTERS_LM, ()),
    ("intel_concept_demand", "lm_concepts", "Demand for concepts", "Demand for concepts built from skills or title phrases: roles, level split, countries, employers, co-skills and weekly series.", ("c",) + _FILTERS_LM, ("c",)),
    ("intel_concept_preview", "lm_concept_check", "Preview one concept", "For one concept: the count, how it is matched, per-keyword counts, sample postings and suggestions when thin.", ("c",) + _FILTERS_LM, ("c",)),
    ("intel_skill_tree", "lm_skill_tree", "Skills by area", "Skills grouped by skill area with live counts.", ("q", "sort") + _FILTERS_LM, ()),
    ("intel_skill_groups", "lm_skill_groups", "Skill groups with growth", "Every tracked skill grouped by area with live roles, entry share, growth and new roles.", ("q", "sort", "per_group", "area", "min_roles") + _FILTERS_LM, ()),
    ("intel_skill_match", "lm_match", "How skill terms are matched", "Shows how custom skills or keywords are matched: pattern, counts, sample titles and suggestions.", ("terms",) + _FILTERS_LM, ("terms",)),
    ("intel_curriculum_coverage", "lm_curriculum", "Syllabus coverage against demand", "Compares taught skills or a preset programme with demand: coverage, missing and low-demand skills.", ("taught", "programme") + _FILTERS_LM, ()),
    ("intel_employers", "lm_employers", "Employers ranked by hiring", "Employers ranked by roles, new roles, entry roles or same-store growth.", ("sort", "limit", "min_roles") + _FILTERS_LM, ()),
    ("intel_weekly_flow", "lm_flow", "Weekly postings and forecast", "Weekly first-seen postings with an optional labelled damped-trend forecast.", ("by", "keys", "weeks", "forecast") + _FILTERS_LM, ()),
    ("intel_region_scorecard", "lm_region", "Region scorecard", "Scorecard for a country or city: mix, employers, skills, foreign share, new entrants, salary medians.", _FILTERS_LM, ()),
    ("intel_region_compare", "lm_regions", "Compare regions", "Region scorecards side by side.", ("regions",) + _FILTERS_LM, ("regions",)),
    ("intel_foreign_employers", "lm_fdi", "Foreign employers and prospects", "Foreign employers in a region, entrants, and prospects hiring in peer regions but not there.", ("peers", "min_peer_roles") + _FILTERS_LM, ()),
    ("intel_cluster_ranking", "lm_clusters", "Rank cluster locations", "Ranks countries or cities for a sector cluster using adjustable weights.", ("candidates", "within", "w_demand", "w_growth", "w_experienced", "w_competition") + _FILTERS_LM, ()),
    ("intel_region_coverage", "lm_coverage", "What a region's figures rest on", "Employers and days read, what is known, who is missing and a grade for the region; read the grade before quoting a share.", _FILTERS_LM, ()),
    ("intel_role_list", "lm_roles", "Postings behind a number", "The live postings behind a count from another view: repeat its filters and narrow with pick.", ("pick", "basis", "sort", "limit", "offset", "programme", "programmes", "unit", "kw") + _FILTERS_LM, ()),
    ("intel_company_changes", "lm_changes", "What changed at my companies", "Dated hiring events and the largest movers for a list of up to 500 companies.", ("companies", "companies_nl", "days"), ()),
    ("intel_company_record", "lm_company", "One company's hiring record", "Hiring history, events and, on request, the postings behind each number for one company.", ("company", "postings", "from", "to"), ("company",)),
    ("intel_portfolio", "lm_portfolio", "Portfolio hiring profile", "Hiring profile of up to 500 companies, paged: roles, 30 and 90 day change, mix, new cities and competitors.", ("companies", "companies_nl", "offset", "page_size", "sort") + _FILTERS_LM, ()),
    ("intel_peers", "lm_peers", "Peer benchmark", "One company against talent-overlap and same-sector peers.", ("company", "peers") + _FILTERS_LM, ("company",)),
    ("intel_private_screener", "lm_screener", "Private employer screener", "Private employers ranked by same-store hiring growth.", ("min_base", "min_roles", "sort") + _FILTERS_LM, ()),
    ("intel_market_map", "lm_market_map", "Employers hiring for a theme", "Maps the employers hiring for a theme.", ("kw", "min_roles", "sort") + _FILTERS_LM, ("kw",)),
    ("intel_theme_radar", "lm_radar", "Theme and competitor radar", "Theme entrants, contracting employers and competitors hiring for a portfolio's skills.", ("kw", "companies", "min_base") + _FILTERS_LM, ()),
    ("intel_search_entities", "lm_search", "Typeahead for names and places", "Finds employers, cities, countries, skills and sectors by name, with aliases.", ("kind", "q", "limit"), ("q",)),
    ("intel_resolve_companies", "lm_resolve", "Resolve company names", "Resolves a pasted list of company names to employers, with a status per name.", ("companies", "companies_nl"), ()),
    ("intel_portfolio_skills", "lm_portfolio_skills", "Skills a portfolio asks for", "Skills with lift against the market, vendor mentions, thesis keyword mentions and new roles for a set of companies.", ("companies", "companies_nl", "kw", "limit"), ()),
    ("intel_programmes", "lm_programmes", "Programme catalogue", "Tiered catalogue of degree programmes; with id, one programme's detail and taught skills.", ("plevel", "discipline", "q", "limit", "id"), ()),
    ("intel_programme_demand", "lm_programme", "Demand for a programme", "Demand for one programme's graduates: entry roles, education, countries, cities, employers, skill gap and entry salary.", ("programme", "taught", "pfunction", "pcategory", "plevel", "specialisation", "widen", "limit") + _FILTERS_LM, ()),
    ("intel_programme_compare", "lm_programme_compare", "Compare programmes", "Two to six programmes side by side under the same filters.", ("programmes",) + _FILTERS_LM, ("programmes",)),
    ("intel_unit_demand", "lm_unit", "Demand for a campus or school", "Market demand for a campus, school or department that you define.", ("unit", "programmes", "priority_cities", "taught") + _FILTERS_LM, ()),
    ("intel_unit_compare", "lm_unit_compare", "Compare campuses or units", "Two to six units side by side and programme by programme, from market data only.", ("units",) + _FILTERS_LM, ("units",)),
]

# Arguments whose meaning differs by view.
_PARAM_OVERRIDES = {
    "intel_sectors": {"level": _s("Grouping.", enum=["sector", "industry", "cap_band", "employee_band", "funding_stage"])},
    "intel_geography": {"level": _s("Grouping.", enum=["country", "city"])},
    "intel_movers": {"kind": _s("What moved: total, country, city, function, seniority or skill."),
                     "group": _s("What to rank.", enum=["company", "ticker", "sector", "industry", "cap_band", "employee_band", "funding_stage", "market"]),
                     "include_coverage": {"type": "boolean", "description": "Include changes that come from our own coverage."}},
    "intel_visa": {"group": _s("Grouping.", enum=["country", "company", "ticker", "function"])},
    "intel_brief": {"entity": _s("Up to 50 names: T:<ticker> or an employer name, comma-separated."), "days": _i("Window: 7, 28 or 90 days.")},
    "intel_brief_roles": {"entity": _s("One name: T:<ticker> or an employer name."), "days": _i("Window: 7, 28 or 90 days."),
                          "state": _s("Which postings.", enum=["opened", "closed", "open"]), "offset": _i("First posting of the page."),
                          "function": _s("Only this function, as name gives it."), "country": _s("Only this country."), "city": _s("Only this city."),
                          "skill": _s("Only this skill."), "kind": _s("Only this side of the growth proxy.", enum=["growth", "replacement"])},
    "intel_name": {"entity": _s("One name: T:<ticker> or an employer name."), "days": _i("Days of history on the line, 90 by default.")},
    "intel_evidence": {"days": _i("Days of read quality, 30 by default.")},
    "intel_check_names": {"names": _s("Tickers or names, one per line.")},
    "intel_search_entities": {"kind": _s("What to search.", enum=["company", "location", "city", "country", "skill", "sector"])},
}
_PARAMS_EXTRA = {
    "min_mentions": _i("Ignore skills with fewer mentions."), "at": _s("A date (YYYY-MM-DD) to test."),
    "skills": _s("Comma-separated, e.g. python,rust."), "index": _s("Index tag, e.g. Nifty 50."),
    "name": _s("Employer name."), "topic": _s("News topic filter."), "by": _s("Dimension or dimensions, e.g. country,function."),
    "keys": _s("Values of the by dimension."), "forecast": _i("Weeks to forecast (0-12)."),
    "focus": _s("Skill to show co-occurrence for."), "per_group": _i("Skills per area (400 at most)."),
    "area": _s("One skill area."), "terms": _s("Skills or keywords, comma-separated."),
    "taught": _s("Skills taught, comma-separated."), "programme": _s("Preset or catalogue programme id."),
    "programmes": _s("Catalogue programme ids, comma-separated."), "regions": _s("e.g. country:india,city:bengaluru."),
    "peers": _s("Peer employers, or for regions e.g. country:us,country:uk."),
    "min_peer_roles": _i("Prospect threshold."), "candidates": _s("Rank countries or cities.", enum=["country", "city"]),
    "within": _s("Country for city candidates."), "w_demand": _n("Score weight."), "w_growth": _n("Score weight."),
    "w_experienced": _n("Score weight."), "w_competition": _n("Score weight."),
    "offset": _i("First company of the page."), "page_size": _i("Companies per page (100 at most)."),
    "company": _s("Employer or entity key."), "discipline": _s("Discipline."), "id": _s("Programme id."),
    "state": _s("India or United States state, e.g. in-ka or us-tx."),
    "region": _s("Places taken together, e.g. state:in-ka,city:hosur: a role in any of them counts once."),
    "postings": _i("1 lists the postings behind the company's numbers."), "from": _s("First day (YYYY-MM-DD)."),
    "to": _s("Last day (YYYY-MM-DD)."), "pick": _s("Narrow to the row or cell clicked, e.g. city:pune,skill:docker or new."),
    "basis": _s("How the figure being opened was counted, e.g. programme categories."), "kw": _s("Theme keywords, comma-separated."),
    "pfunction": _s("Job function for the taught skills."), "pcategory": _s("Job category for the taught skills."),
    "specialisation": _s("Specialisation."), "widen": _s("off keeps the exact programme."),
    "unit": _s("Label~city1+city2~prog1+prog2."), "units": _s("Unit specs separated by |."),
    "priority_cities": _s("Cities to list first, comma-separated."),
}

# /v1/signals: (tool name, signal, title, description, parameters, required)
_SIGNALS = [
    ("market_overview", "overview", "Market overview", "Whole-index hiring overview.", (), ()),
    ("market_technologies", "technologies", "Technology adoption", "Technology adoption across employers.", (), ()),
    ("market_vendors", "vendors", "Vendor share", "Vendor share within a technology category.", ("category",), ()),
    ("market_posting_flow", "flow", "Recent posting flow", "Weekly opened and closed postings by the employer's posting date, covering at most the last 45 days.", ("company", "weeks"), ()),
    ("market_india", "india", "India hiring signal", "India hiring signal.", (), ()),
    ("market_gcc", "gcc", "GCC hiring signal", "Global capability centre hiring signal.", (), ()),
    ("market_quant", "quant", "Quant hiring signal", "Quantitative finance hiring, optionally for one city.", ("city",), ()),
    ("market_it_services", "it_services", "IT services hiring signal", "IT services hiring signal.", (), ()),
    ("market_semiconductors", "semis", "Semiconductor hiring signal", "Semiconductor hiring signal.", (), ()),
    ("market_baskets", "baskets", "Ticker baskets", "Hiring across ticker baskets.", (), ()),
    ("market_tickers", "sector", "Hiring for chosen tickers", "Hiring for a set of tickers.", ("tickers",), ("tickers",)),
    ("market_function_mix", "function_mix", "Function mix of a ticker", "Job function mix of one ticker.", ("ticker",), ("ticker",)),
]
_SIGNAL_PARAMS = {"category": _P["category"], "company": _s("Employer name."), "weeks": _P["weeks"],
                  "city": _P["city"], "tickers": _s("Comma-separated tickers."), "ticker": _s("Ticker.")}


def _operation_tool(name, title, description, params, required, schemas, open_world=False) -> dict:
    schema = {"type": "object", "properties": {k: schemas[k] for k in params}}
    if required:
        schema["required"] = list(required)
    return {"name": name, "title": title, "description": description + " Organisation accounts only.",
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True,
                            "openWorldHint": open_world},
            "inputSchema": schema}


def _intel_tool(row) -> dict:
    name, _, title, description, params, required = row
    schemas = {**_PARAMS_EXTRA, **_P, **_PARAM_OVERRIDES.get(name, {})}
    return _operation_tool(name, title, description, params, required, schemas,
                           open_world=name == "intel_workforce_news")


INTEL_TOOLS = {row[0]: row[1] for row in _INTEL}       # tool name -> /v1/intel endpoint
SIGNAL_TOOLS = {row[0]: row[1] for row in _SIGNALS}    # tool name -> /v1/signals signal
_at = next(i for i, t in enumerate(TOOLS) if t["name"] == "export_jobs")
TOOLS[_at:_at] = ([_operation_tool(r[0], r[2], r[3], r[4], r[5], _SIGNAL_PARAMS) for r in _SIGNALS]
                  + [_intel_tool(r) for r in _INTEL])

# The signed-in person's own account (/v1/me): not charged to a paid quota, a few requests a day on a free
# account (api_keys._account_gate), and the only tools that write. Kept as a set so hosts and tests can tell them apart.
ACCOUNT_TOOLS = frozenset({"get_my_profile", "profile_options", "update_my_profile",
                           "get_my_feed", "list_my_applications", "track_job", "untrack_job",
                           "get_my_alerts", "follow_company", "unfollow_company",
                           "set_email_alerts"})

# Output schemas. Deliberately loose (additionalProperties stays open): they tell a host
# which keys to expect and render, without turning a harmless new field into a validation
# failure for every connected client. Each tool result carries a matching structuredContent.
_JOB_ROW_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "integer"}, "company": {"type": "string"}, "title": {"type": "string"},
    "location": {"type": "string"}, "location_scope": {"type": "string"},
    "role_type": {"type": "string"}, "seniority_label": {"type": "string"},
    "employment_type": {"type": "string"}, "yoe_min": {"type": "number"},
    "work_arrangement": {"type": "string"}, "category_path": {"type": "string"},
    "tech_stack": {"type": "array", "items": {"type": "string"}},
    "posted_at": {"type": "string"}, "url": {"type": "string"},
    "visa_supported": {"type": "boolean"}, "visa_likelihood": {"type": "number"}}}
_OUTPUT_SCHEMAS = {
    "search_jobs": {"type": "object", "properties": {
        "showing": {"type": "integer"}, "has_more": {"type": "boolean"},
        "next_cursor": {"type": ["integer", "string", "null"]},
        "jobs": {"type": "array", "items": _JOB_ROW_SCHEMA}, "note": {"type": ["string", "null"]}},
        "required": ["showing", "jobs"]},
    "count_jobs": {"type": "object", "properties": {"count": {"type": "integer"}},
                   "required": ["count"]},
    "get_job": {"type": "object", "properties": {**_JOB_ROW_SCHEMA["properties"], "visa_quote": {"type": "string"}}},
    "list_companies": {"type": "object", "properties": {"companies": {"type": "array", "items": {
        "type": "object", "properties": {"company": {"type": "string"},
                                         "open_roles": {"type": "integer"}}}}},
        "required": ["companies"]},
    "company_profile": {"type": "object", "properties": {
        "company": {"type": "string"}, "open_roles": {"type": "integer"},
        "seniority_mix": {"type": "object"}, "function_mix": {"type": "object"},
        "function_mix_pct": {"type": "object"}, "seniority_mix_pct": {"type": "object"},
        "top_cities": {"type": "object"}, "tech_stack": {"type": "object"},
        "longest_open_roles": {"type": "array"}, "posting_flow": {"type": "object"}},
        "required": ["company"]},
    **{n: {"type": "object"} for n in (*SIGNAL_TOOLS, *INTEL_TOOLS)},
    "api_meta": {"type": "object"},
    "export_jobs": {"type": "object", "properties": {"written": {"type": "string"},
                                                     "bytes": {"type": "integer"}}},
}
_OUTPUT_SCHEMAS.update({
    "get_my_profile": {"type": "object", "properties": {
        "plan_tier": {"type": "string"}, "onboarding_completed": {"type": "boolean"},
        "preferences": {"type": "object"}}},
    "profile_options": {"type": "object"},
    "update_my_profile": {"type": "object", "properties": {
        "saved": {"type": "boolean"}, "preferences": {"type": "object"}},
        "required": ["saved"]},
    "get_my_feed": {"type": "object", "properties": {
        "showing": {"type": "integer"}, "total": {"type": "integer"},
        "has_more": {"type": "boolean"}, "next_page": {"type": ["integer", "null"]},
        "jobs": {"type": "array", "items": _JOB_ROW_SCHEMA}, "note": {"type": ["string", "null"]}},
        "required": ["showing", "jobs"]},
    "list_my_applications": {"type": "object", "properties": {
        "applications": {"type": "array", "items": {"type": "object"}}},
        "required": ["applications"]},
    "track_job": {"type": "object", "properties": {
        "job_id": {"type": "integer"}, "status": {"type": "string"},
        "history": {"type": "array"}}},
    "untrack_job": {"type": "object", "properties": {"removed": {"type": "boolean"}}},
    "get_my_alerts": {"type": "object", "properties": {
        "companies": {"type": "array"}, "email_alerts": {"type": "object"}}},
    "follow_company": {"type": "object", "properties": {"companies": {"type": "array"}}},
    "unfollow_company": {"type": "object", "properties": {"companies": {"type": "array"}}},
    "set_email_alerts": {"type": "object", "properties": {"enabled": {"type": "boolean"}}},
})


def _allow_null(schema: dict) -> dict:
    """Every declared field may also be null. A posting's location, seniority, posted date or
    visa signal is often unknown, and get_job returns the full row with those as null; a host
    that validates structuredContent against outputSchema (the MCP SDKs do) turned each such
    result into a tool error (MCPJam swarm 2026-10-12: get_job failed 72 times). The result
    itself stays an object; only its fields, and the fields of objects inside it, widen."""
    out = dict(schema)
    if isinstance(out.get("properties"), dict):
        props = {}
        for key, sub in out["properties"].items():
            sub = _allow_null(sub)
            kind = sub.get("type")
            if isinstance(kind, str) and kind != "null":
                sub["type"] = [kind, "null"]
            elif isinstance(kind, list) and "null" not in kind:
                sub["type"] = kind + ["null"]
            props[key] = sub
        out["properties"] = props
    if isinstance(out.get("items"), dict):
        out["items"] = _allow_null(out["items"])
    return out


_OUTPUT_SCHEMAS = {name: _allow_null(s) for name, s in _OUTPUT_SCHEMAS.items()}
for _t in TOOLS:
    _t["outputSchema"] = _OUTPUT_SCHEMAS[_t["name"]]
    _t["annotations"]["title"] = _t["title"]

# Field sets kept deliberately narrow - see note 1 in the module docstring.
_ROW_FIELDS = ("id", "company", "title", "location", "location_scope", "role_type",
               "seniority_label", "employment_type", "yoe_min", "work_arrangement",
               "category_path", "tech_stack", "posted_at", "visa_supported",
               "visa_likelihood", "url")


def _trim(row: dict) -> dict:
    return {k: row.get(k) for k in _ROW_FIELDS if row.get(k) is not None}


def _filters(args: dict) -> dict:
    out = {k: v for k, v in args.items() if k in _FILTERS and k != "skills" and v not in (None, "")}
    # Sent as `tech`, the name every version of the API knows; `tech` is also what this filter used to be called here.
    skills = [str(s) for k in ("skills", "tech") for s in (args.get(k) if isinstance(args.get(k), list) else [args.get(k)]) if s]
    if skills:
        out["tech"] = ",".join(skills)
    return out


def _feed_row(card: dict) -> dict:
    """A feed card (the web app's shape) as a search_jobs row, so the same view renders it."""
    mins = card.get("mins")
    posted = None
    if card.get("posted_known") and isinstance(mins, (int, float)):
        import datetime as _dt
        posted = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(minutes=mins)).date().isoformat()
    mode = (card.get("mode") or "").lower().replace("onsite", "on_site")
    row = {"id": card.get("id"), "company": card.get("co"), "title": card.get("role"),
           "location": card.get("city"), "seniority_label": card.get("level"),
           "employment_type": card.get("employment"), "yoe_min": card.get("yoe_min"),
           "work_arrangement": mode or None, "category_path": card.get("category") or None,
           "tech_stack": card.get("tech_stack") or None, "posted_at": posted,
           "visa_supported": card.get("visa"), "visa_likelihood": card.get("visa_odds"),
           "url": card.get("url"), "match": card.get("match"),
           "salary": card.get("salary")}
    return {k: v for k, v in row.items() if v not in (None, "", [])}


def _profile_view(p: dict) -> dict:
    """The profile without the web app's bookkeeping keys."""
    prefs = dict(p.get("preferences") or {})
    for k in ("plan_tier", "is_pro", "referral_code", "coins", "friends_joined",
              "onboarding_completed", "platform_role", "organization", "telegram"):
        prefs.pop(k, None)
    return {"plan_tier": p.get("plan_tier"), "onboarding_completed": p.get("onboarding_completed"),
            "preferences": prefs,
            "edit_in_browser": "https://jobs.guaqai.me/profile"}


def call_tool(g: Guaq, name: str, args: dict):
    if name == "get_my_profile":
        return _profile_view(g.my_profile())
    if name == "profile_options":
        return g.profile_options()
    if name == "update_my_profile":
        fields = {k: v for k, v in args.items() if v is not None}
        if not fields:
            raise GuaqError("Nothing to update: pass at least one profile field.", 400)
        # "changed" is what actually differs afterwards, read back from the store: an agent
        # resending a value the profile already holds (the live test of 2026-10-13 sent
        # cities=[] to an empty list) must not be told it changed something.
        before = _profile_view(g.my_profile())
        g.update_my_profile(**fields)
        out = _profile_view(g.my_profile())

        def stored(view, k):
            return view.get("onboarding_completed") if k == "completed" else view["preferences"].get(k)
        changed = sorted(k for k in fields if stored(before, k) != stored(out, k))
        return {"saved": True, "changed": changed,
                "unchanged": sorted(k for k in fields if k not in changed), **out}
    if name == "get_my_feed":
        limit = max(1, min(int(args.get("limit") or 10), 25))
        page = g.my_feed(search=args.get("q"), sort_by=args.get("sort") or "match",
                         posted_within=args.get("posted_within_hours"),
                         page=args.get("page"), page_size=max(10, limit))
        rows = [_feed_row(c) for c in (page.get("jobs") or [])][:limit]
        more = bool(page.get("has_more")) or len(page.get("jobs") or []) > limit
        note = None
        if page.get("paywall_triggered"):
            note = (f"This account's feed shows the top {page.get('free_tier_rows')} of "
                    f"{page.get('total_count')} matching roles.")
        elif page.get("widened"):
            note = "Few exact matches, so the feed widened to similar roles."
        return {"showing": len(rows), "total": page.get("total_count"), "has_more": more,
                "next_page": (int(args.get("page") or 0) + 1) if page.get("has_more") else None,
                "jobs": rows, "note": note}
    if name == "list_my_applications":
        apps = g.my_applications().get("applications") or []
        return {"applications": [{k: a.get(k) for k in ("job_id", "title", "company", "location",
                                                        "url", "status", "status_label",
                                                        "updated_at", "history")}
                                 for a in apps]}
    if name == "track_job":
        res = g.track(args["job_id"], status=args.get("status") or "saved",
                      remarks=args.get("remarks") or "")
        return {"job_id": int(args["job_id"]), "status": res.get("status"),
                "history": res.get("history")}
    if name == "untrack_job":
        return {"job_id": int(args["job_id"]), "removed": bool(g.untrack(args["job_id"]).get("removed"))}
    if name == "get_my_alerts":
        ca, ea = g.company_alerts(), g.email_alerts()
        return {"companies": ca.get("tracked_details") or ca.get("tracked") or [],
                "company_alerts_available": ca.get("entitled"), "max_companies": ca.get("max_tracked"),
                "email_alerts": ea}
    if name in ("follow_company", "unfollow_company"):
        fn = g.follow_company if name == "follow_company" else g.unfollow_company
        res = fn(args["company"])
        return {"companies": res.get("tracked_details") or res.get("tracked") or []}
    if name == "set_email_alerts":
        return g.set_email_alerts(bool(args.get("enabled")))
    if name == "search_jobs":
        # No count here: it would double the caller's quota and run the expensive COUNT
        # on every search. count_jobs exists for when the size is the question.
        limit = max(1, min(int(args.get("limit") or 25), 50))
        page = g.jobs(limit=limit, cursor=args.get("cursor"), **_filters(args))
        rows = page["data"]
        return {"showing": len(rows), "has_more": bool(page.get("has_more")),
                "next_cursor": page.get("next_cursor"), "filters": _filters(args),
                "jobs": [_trim(r) for r in rows],
                "note": ("More rows match. Narrow the filters, pass next_cursor for the "
                         "next page, or use export_jobs for the full set."
                         if page.get("has_more") else None)}
    if name == "count_jobs":
        return {"count": g.count(**_filters(args))}
    if name == "get_job":
        raw = args.get("id")
        try:
            job_id = int(raw)
        except (TypeError, ValueError):
            raise GuaqError(f"id must be an integer job id, got {raw!r}", 400)
        return g.job(job_id)
    if name == "list_companies":
        rows = g.companies(limit=max(1, min(int(args.get("limit") or 50), 200)),
                           **_filters(args))
        return {"companies": rows}
    if name == "company_profile":
        return g.company(args["name"])
    if name in SIGNAL_TOOLS or name in INTEL_TOOLS:
        allowed = next(t for t in TOOLS if t["name"] == name)["inputSchema"]["properties"]
        params = {k: v for k, v in args.items() if k in allowed and v not in (None, "")}
        if name in SIGNAL_TOOLS:
            return g.signal(SIGNAL_TOOLS[name], **params)
        if "career_level" in params:            # the API calls it `level`
            params["level"] = params.pop("career_level")
        if params.get("include_coverage") is True:
            params["include_coverage"] = "true"
        if name == "intel_resolve_entity":
            params["key"] = params.pop("entity", "")
        return g.intel(INTEL_TOOLS[name], **params)
    if name == "export_jobs":
        path = args["path"]
        n = g.export(path, fmt=args.get("format") or "jsonl", **_filters(args))
        return {"written": path, "bytes": n,
                "note": "Read it with pandas/polars; it is the complete match, not a page."}
    if name == "api_meta":
        return g.meta()
    raise GuaqError(f"Unknown tool: {name}", 404)


# A tool result larger than this is cut for the text block (the model's context); the
# structured copy is capped separately by the tools themselves (50 rows, trimmed fields).
MAX_TEXT_CHARS = 60_000


def _result(payload) -> dict:
    text = json.dumps(payload, indent=2, default=str)
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS] + "\n... [truncated; narrow the filters for the rest]"
    out = {"content": [{"type": "text", "text": text}]}
    if isinstance(payload, dict):
        # json round trip: structuredContent must be plain JSON (dates, Decimals -> text).
        out["structuredContent"] = json.loads(json.dumps(payload, default=str))
    return out


def _error(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": True}


class RpcError(Exception):
    """A JSON-RPC protocol error, as opposed to a tool failure (which is a normal result
    with isError set, so the model can read it and act)."""
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def handle(g: Guaq, msg: dict):
    method = msg.get("method")
    if not isinstance(method, str):
        raise RpcError(-32600, "Invalid Request: no method")
    if method == "initialize":
        wanted = (msg.get("params") or {}).get("protocolVersion")
        return {"protocolVersion": wanted if wanted in SUPPORTED_PROTOCOL_VERSIONS
                else PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
                "instructions": INSTRUCTIONS}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name", "")
        args = params.get("arguments") or {}
        spec = next((t for t in TOOLS if t["name"] == name), None)
        if spec is None:
            return _error(f"Unknown tool: {name}")
        missing = [k for k in spec["inputSchema"].get("required", []) if args.get(k) in (None, "")]
        if missing:
            return _error("Missing required argument: " + ", ".join(missing))
        try:
            return _result(call_tool(g, name, args))
        except GuaqError as e:
            hint = ""
            # Factual, not promotional: ChatGPT's review rejects upgrade prompts in a tool
            # reply. The account page is where the person manages their own plan.
            if e.payload.get("trial_exhausted") or e.payload.get("tier") == "free":
                hint = " Account details: https://jobs.guaqai.me/profile"
                per_day = e.payload.get("account_calls_per_day")
                if per_day and name not in ACCOUNT_TOOLS:
                    # What does work here, or the assistant stops at "not included".
                    hint = (" get_my_feed works on this account: it lists live roles that match the saved "
                            "profile, and update_my_profile changes what it matches. The profile, feed, "
                            f"tracker and alert tools share {per_day} requests a day.") + hint
            elif e.payload.get("reconnect"):
                hint = (" The search and job tools still work on this connection. To use the profile, "
                        "feed, tracker and alert tools, disconnect Employed in your assistant's "
                        "settings and connect it again, approving account access.")
            elif e.payload.get("limit_reached"):
                hint = ""       # the message already says when it resets and where the plans are
            elif e.payload.get("upgrade_required") and name in ACCOUNT_TOOLS:
                hint = " Account details: https://jobs.guaqai.me/profile"
            elif e.payload.get("upgrade_required"):
                hint = (" This needs a higher plan - Ultimate for bulk export, an "
                        "organisation seat for market signals. Contact hello@guaqai.me.")
            elif e.status == 429:
                hint = " The daily quota resets at 00:00 UTC."
            elif e.status == 401:
                hint = " Run 'npx -y employed-mcp login' (or click Authenticate in your agent) or set GUAQ_API_KEY from https://jobs.guaqai.me/profile."
            return _error(f"{e}{hint}")
        except Exception as e:
            return _error(f"{type(e).__name__}: {e}")
    if method == "ping":
        return {}
    if method.startswith("notifications/"):
        return None      # notifications (notifications/initialized) get no reply
    raise RpcError(-32601, f"Method not found: {method}")


def _reply(stdout, msg_id, result=None, error=None) -> None:
    out = {"jsonrpc": "2.0", "id": msg_id}
    if error is not None:
        out["error"] = error
    else:
        out["result"] = result
    stdout.write(json.dumps(out) + "\n")
    stdout.flush()


def serve(stdin=None, stdout=None, client=None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    g = client or Guaq(os.getenv("GUAQ_API_KEY", ""), os.getenv("GUAQ_API_BASE", ""))
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            _reply(stdout, None, error={"code": -32700, "message": "Parse error"})
            continue
        if not isinstance(msg, dict):
            _reply(stdout, None, error={"code": -32600, "message": "Invalid Request"})
            continue
        msg_id = msg.get("id")
        try:
            result, error = handle(g, msg), None
        except RpcError as e:
            result, error = None, {"code": e.code, "message": str(e)}
        except Exception:
            traceback.print_exc(file=sys.stderr)
            result, error = None, {"code": -32603, "message": "Internal error"}
        # A notification has no id and must get no response at all - replying to one is
        # a protocol violation that some hosts treat as a fatal error.
        if msg_id is None:
            continue
        _reply(stdout, msg_id, result, error)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help", "help"):
        print("Employed MCP Server (JSON-RPC 2.0 over stdio)")
        print("Usage: guaq_mcp.py (reads JSON-RPC messages from stdin, writes to stdout)")
        print("Environment variables: GUAQ_API_KEY, GUAQ_API_BASE")
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] in ("login", "auth"):
        from guaq_client import run_oauth_flow
        base = os.getenv("GUAQ_API_BASE", "https://jobs.guaqai.me")
        sys.exit(0 if run_oauth_flow(base) else 1)
    serve()
