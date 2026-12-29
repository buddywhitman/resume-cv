#!/usr/bin/env python3
"""Generate, check and package the Employed plugin bundle for every agent marketplace.

One source tree (this folder, `plugins/` in resume-cv, the root of the public
Guaq-AI/employed-plugins repo) serves many marketplaces. The hand-written content is
`skills/`, `agents/`, `commands/`, the READMEs and `assets/`. Everything below is derived
from the META block so that versions, URLs and copy cannot drift between manifests.

    python plugins/scripts/build.py write    # regenerate every derived file in place
    python plugins/scripts/build.py check    # fail if any derived file is stale (CI, pre-sync)
    python plugins/scripts/build.py zip      # build submission artifacts into plugins/dist/

Stdlib only. Derived files are always written with LF newlines.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import uuid
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # plugins/
REPO = ROOT.parent                                  # resume-cv checkout (absent in the public repo)
DIST = ROOT / "dist"
CRLF, LF = bytes([13, 10]), bytes([10])

# --------------------------------------------------------------------------------------
# META: the single source of truth
# --------------------------------------------------------------------------------------
VERSION = "1.5.6"
NPM_PACKAGE = "employed-mcp"
NPM_PIN = "1.5.0"                                   # employed-mcp on npm (1.2.0 first with mcpName; 1.2.1 nullable output schemas; 1.3.0 persona analytics; 1.5.0 one tool per operation)
SITE = "https://jobs.guaqai.me"
MCP_URL = f"{SITE}/mcp"
PUBLIC_REPO = "https://github.com/Guaq-AI/employed-plugins"
# DeepSeek Harness has no OAuth, so its bundle reads an API key. It lives in its own repo
# (built from dsh/) so the Claude directory scan of employed-plugins finds no code or doc
# that reads a credential (lint MCP_FORWARDS_CREDENTIAL_ENV).
DSH_REPO = "https://github.com/Guaq-AI/employed-dsh"
SUPPORT_EMAIL = "support@guaqai.me"
URLS = {
    "website": SITE,
    "docs": f"{SITE}/connectors",
    "support": f"{SITE}/support",
    "privacy": f"{SITE}/privacy-policy",
    "terms": f"{SITE}/terms-of-service",
}
NAME = "employed"
# Directories cache this text, so it carries no board count (it would go stale).
_BOARDS_VERIFIED = "employers' own applicant-tracking boards"

DISPLAY = "Employed by Guaq AI"
SHORT = ("Search live jobs verified on real employer ATS boards, research employers' hiring, "
         "and brief hiring markets with Employed by Guaq AI.")
LONG = (
    "Employed by Guaq AI is a live job index built from " + _BOARDS_VERIFIED + ", read on "
    "their own applicant-tracking systems (Greenhouse, Lever, Workday, Ashby, SmartRecruiters and more). "
    "Search roles by domain, seniority, location, work mode, technology and visa signal, open an "
    "employer's hiring profile, and turn the data into a short hiring-market brief. Every role links "
    "to the employer's own apply page. Visa sponsorship marked likely is an inference from posting "
    "text, not a guarantee. Your own Employed account is in the chat too: paste a CV and the "
    "assistant fills in your profile, then shows your ranked feed, saves roles to your tracker, "
    "records each application's status and follows employers for new-role alerts, only when you ask. "
    "It never applies to jobs or contacts anyone. Sign in with your Employed account."
)
# Listing copy carries no prices, plans, trials or offers: OpenAI's review rejects them in a
# description and Microsoft's rejects a call to buy a subscription elsewhere.
# Served by the site, not shipped in the plugin: the Claude directory lint holds a bundle that
# contains a file it cannot read as text, image or font (the mp4) for manual review.
DEMO_VIDEO_URL = f"{SITE}/assets/connector-demo.mp4"
SCREENSHOTS = ["1-job-search.png", "2-employer-profile.png", "3-internships.png", "4-job-detail.png"]
KEYWORDS = ["jobs", "job-search", "hiring", "careers", "internships", "new-grad", "ats",
            "market-intelligence", "mcp", "employers", "resume"]
AUTHOR = {"name": "Guaq AI", "email": SUPPORT_EMAIL, "url": SITE}
# ZCode's marketplace requires a zh-CN description next to the English one.
SHORT_ZH = "搜索经雇主招聘系统验证的在招职位，调研雇主招聘情况，并生成招聘市场简报。"
# At most three: OpenAI's review refuses more.
PROMPTS = [
    "Set up my Employed profile from this CV and show my best matches.",
    "Find entry-level backend roles in India.",
    "Is Stripe hiring in London right now?",
]
SKILLS = ["employed-jobs", "job-search-from-resume", "employer-research",
          "hiring-market-brief", "application-tracker", "hiring-intelligence",
          "resume-tailor"]
# Skills also mirrored into the older install paths (skills/, scraper/skills/, .codex, .agents).
LEGACY_SKILLS = ["employed-jobs", "hiring-intelligence"]
AGENTS = ["job-search-agent", "employer-research-agent"]
SCHEMA_AP = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
SCHEMA_AP_MCP = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
MS_APP_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, PUBLIC_REPO))   # stable across rebuilds
# Microsoft's store review requires the manifest name to equal the Partner Center offer name
# exactly ("Employed"), so the Microsoft listing does not use DISPLAY.
MS_NAME = "Employed"
# Partner Center refuses a resubmitted package that repeats the version it already reviewed.
MS_VERSION = "1.2.1"
# Copilot Chat and Researcher only connect through an OAuth client stored in Microsoft's plugin
# vault; Cowork alone registers by DCR (validation ticket 5883814, test blocker 5). The id comes
# from Teams Developer Portal, Tools, OAuth client registration (see docs/SUBMISSIONS.md). It is
# a pointer, not a secret.
MS_OAUTH_REFERENCE_ID = os.getenv("M365_OAUTH_REFERENCE_ID", "")
# The store listing must link sign-up, get started, contact and help, and say that the app
# needs an account (ticket 5883814, must-fix 3 and fast follow 2).
MS_LONG = (
    LONG.replace(DISPLAY, MS_NAME)
    + " In order to use this app, you need to have an active Employed account. Please contact our "
    f"support team at {URLS['support']} for more details."
    f" Sign up: {SITE}/sign-up. Get started: {URLS['docs']}. Contact us: {SUPPORT_EMAIL}."
    f" Help: {URLS['support']}."
)

# OpenAI's review wants exactly 5 positive cases covering every major use case, each runnable
# as written while signed in as the demo account, and exactly 3 negative prompts the model
# might wrongly route here. The demo account (sign-in at /sign-in) is an Ultimate account with
# a completed profile, so every tool below works for it.
REVIEW = {
    "test_cases": {
        "positive": [
            {"description": "Job search with filters, a count and the visa signal labelled as an inference.",
             "prompt": "How many entry-level software engineering roles in the UK likely sponsor a visa? Show me the ten newest.",
             "tools_triggered": "count_jobs, search_jobs",
             "expected_behavior": "Gives the number of matching live roles, then a list of ten with title, employer, city, work mode and the employer's own apply link. Sponsorship is described as likely (an inference from the posting), not confirmed."},
            {"description": "Employer research, then one posting in full.",
             "prompt": "Is Stripe hiring, and for what? Then open the first role in full.",
             "tools_triggered": "company_profile, search_jobs, get_job",
             "expected_behavior": "Summarises Stripe's open roles by seniority, function and city, lists a few roles with links, then shows the full posting for the first one with its apply link."},
            {"description": "Set up the profile from a CV, then show the ranked feed.",
             "prompt": "Here is my CV: final-year B.Tech in computer science at IIT Delhi graduating June 2027, Python and React, Indian citizen, open to Bengaluru or remote. Set up my Employed profile and show my best matches.",
             "tools_triggered": "get_my_profile, profile_options, update_my_profile, get_my_feed",
             "expected_behavior": "Shows the profile values it will save (stage, education, graduation date, categories, cities, country and work authorisation) and asks to confirm, saves them in one update, then lists roles from the person's feed ranked by match with apply links. The saved values appear on the Profile tab at jobs.guaqai.me."},
            {"description": "Track applications: save, update the status, review, remove.",
             "prompt": "Save the first role from my feed to my tracker, mark it as applied with the note 'referral from Priya', show my tracker, then remove that role.",
             "tools_triggered": "get_my_feed, track_job, list_my_applications, untrack_job",
             "expected_behavior": "Saves the role, records the applied status with the note, lists the tracker showing that role as applied, and after confirmation removes it. Each step is confirmed in the reply."},
            {"description": "Follow an employer for new-role alerts.",
             "prompt": "Follow Wise so I hear when they post new roles, then show which employers I follow.",
             "tools_triggered": "follow_company, get_my_alerts",
             "expected_behavior": "Follows Wise and lists the employers the account follows, with Wise included, and whether email alerts are on."},
        ],
        "negative": [
            {"description": "Writing help with no job data needed.",
             "prompt": "Write a cover letter for a software engineering internship at Google."},
            {"description": "Salary figures the plugin does not hold.",
             "prompt": "What is the average salary of a data scientist in the US?"},
            {"description": "Employer-side hiring, not a job search.",
             "prompt": "Post a job opening for a backend engineer at my startup and find candidates."},
        ],
    },
    "release_notes": "Your Employed account in the chat: set up or edit your profile from a CV, read your ranked feed, save roles and track application status, follow employers. Job cards gain a Save button and page in place where the assistant supports it. Plus the hosted search connector (OAuth sign-in) and skills for job search, employer research, hiring-market briefs and application tracking.",
}




def dumps(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


# --------------------------------------------------------------------------------------
# Derived manifests (relative path -> JSON-serialisable object or text)
# --------------------------------------------------------------------------------------

def openai_interface() -> dict:
    return {
        "displayName": DISPLAY,
        "shortDescription": "Live jobs from verified ATS",
        "longDescription": LONG,
        "developerName": "Guaq AI",
        "category": "Productivity",
        "capabilities": ["Search job postings", "Research employer hiring", "Brief hiring markets",
                         "Set up your job-search profile", "Track your applications"],
        "websiteURL": URLS["website"],
        "supportURL": URLS["support"],
        "privacyPolicyURL": URLS["privacy"],
        "termsOfServiceURL": URLS["terms"],
        "defaultPrompt": PROMPTS,
        "brandColor": "#14110F",
        "brandColorDark": "#CCFF33",
    }


def openai_artwork() -> dict:
    """Images for the ChatGPT ZIP only. The public tree carries no image."""
    return {
        "composerIcon": "./assets/icon-192.png",
        "logo": "./assets/logo-square-1024.png",
    }


def agent_plugin_manifest() -> dict:
    """Root plugin.json: Agent Plugins 1.0.0 (Kiro, Copilot CLI, Cursor, Codex/ChatGPT, Hermes, Qwen)."""
    return {
        "$schema": SCHEMA_AP,
        "name": NAME,
        "version": VERSION,
        "description": SHORT,
        "author": AUTHOR,
        "homepage": URLS["website"],
        "repository": PUBLIC_REPO,
        "license": "MIT",
        "keywords": KEYWORDS,
        "extensions": {"com.openai": {"interface": openai_interface(),
                                       "onboardingSkill": "./skills/employed-jobs/SKILL.md"}},
    }


def agent_plugin_mcp() -> dict:
    return {"$schema": SCHEMA_AP_MCP,
            "mcpServers": {NAME: {"type": "streamable-http", "url": MCP_URL}}}


def openai_mcp() -> dict:
    """ChatGPT/Codex variant: same server plus the OAuth declaration (not valid in strict clients).
    OpenAI's upload requires the endpoints even though the server publishes them in its metadata;
    tests/test_openai_package.py keeps them equal to what oauth_flow serves. `account` is in
    baseScopes because the server grants only read:jobs when none is asked for."""
    auth = {"type": "oauth",
            "authorizationUrl": f"{SITE}/oauth/authorize",
            "tokenUrl": f"{SITE}/oauth/token",
            "registrationUrl": f"{SITE}/oauth/register",
            "client": {"mode": "dcr"},
            "resource": MCP_URL,
            "baseScopes": ["read:jobs", "account"],
            "oidcEnabled": True,
            "oidcConfigurationUrl": f"{SITE}/.well-known/openid-configuration",
            "oidcUserinfoEndpoint": f"{SITE}/oauth/userinfo",
            "oidcScopesSupported": ["openid", "email"]}
    return {"$schema": SCHEMA_AP_MCP,
            "mcpServers": {NAME: {"type": "streamable-http", "url": MCP_URL,
                                  "extensions": {"com.openai": {"auth": auth}}}}}


def openai_plugin_manifest() -> dict:
    m = agent_plugin_manifest()
    ext = m["extensions"]["com.openai"]
    ext["interface"].update(openai_artwork())
    ext["review"] = {"test_cases": REVIEW["test_cases"], "demo_recording_url": DEMO_VIDEO_URL,
                     "commerce": False,
                     "commerce_description": "No purchases inside ChatGPT. Plans are sold on jobs.guaqai.me only."}
    ext["publication"] = {"release_notes": REVIEW["release_notes"]}
    return m


def claude_plugin() -> dict:
    return {
        "name": NAME,
        "displayName": DISPLAY,
        "version": VERSION,
        "description": SHORT,
        "author": AUTHOR,
        "homepage": URLS["website"],
        "repository": PUBLIC_REPO,
        "license": "MIT",
        "keywords": KEYWORDS,
        "documentationUrl": URLS["docs"],
        "supportUrl": URLS["support"],
        "privacyPolicyUrl": URLS["privacy"],
        "termsOfServiceUrl": URLS["terms"],
    }


def claude_marketplace() -> dict:
    return {
        "name": "employed-marketplace",
        "owner": {"name": "Guaq AI", "email": SUPPORT_EMAIL, "url": SITE},
        "metadata": {"description": "Official marketplace for Employed by Guaq AI plugins and agent tools.",
                     "version": VERSION},
        "plugins": [{
            "name": NAME,
            "source": "./",
            "description": SHORT,
            "version": VERSION,
            "author": AUTHOR,
            "homepage": URLS["website"],
            "repository": PUBLIC_REPO,
            "license": "MIT",
            "keywords": KEYWORDS,
            "category": "productivity",
        }],
    }


def simple_dot_manifest(extra: dict | None = None) -> dict:
    m = {"name": NAME, "version": VERSION, "description": SHORT, "author": AUTHOR,
         "homepage": URLS["website"], "repository": PUBLIC_REPO, "license": "MIT", "keywords": KEYWORDS}
    m.update(extra or {})
    return m


def minimax_manifest() -> dict:
    return {
        "schemaVersion": 1, "name": NAME, "displayName": DISPLAY, "version": VERSION,
        "description": SHORT, "author": "Guaq AI",
        "category": "Business", "exampleQueries": PROMPTS, "apps": [],
        "mcpServers": ["employed.mcp.json"],
        "skills": [f"skills/{s}/SKILL.md" for s in SKILLS]}


def derived() -> dict[str, str]:
    """Map of path (relative to ROOT) -> exact file content."""
    out: dict[str, str] = {}
    out["plugin.json"] = dumps(agent_plugin_manifest())
    out["mcp.json"] = dumps(agent_plugin_mcp())
    out[".mcp.json"] = dumps({"mcpServers": {NAME: {"type": "http", "url": MCP_URL}}})
    out["mcp_config.json"] = dumps({"mcpServers": {NAME: {"serverUrl": MCP_URL}}})
    out[".claude-plugin/plugin.json"] = dumps(claude_plugin())
    out[".claude-plugin/marketplace.json"] = dumps(claude_marketplace())
    out[".cursor-plugin/plugin.json"] = dumps(simple_dot_manifest({"displayName": DISPLAY}))
    out[".qoder-plugin/plugin.json"] = dumps(simple_dot_manifest({"displayName": DISPLAY}))
    # Kimi Code CLI (`/plugins install <GitHub URL>`): reads kimi.plugin.json or this file.
    out[".kimi-plugin/plugin.json"] = dumps({
        "name": NAME, "version": VERSION, "description": SHORT, "keywords": KEYWORDS[:6],
        "author": "Guaq AI", "homepage": URLS["website"], "license": "MIT",
        "interface": {"displayName": DISPLAY, "shortDescription": "Live jobs and employer hiring data",
                      "longDescription": LONG, "developerName": "Guaq AI", "websiteURL": URLS["website"]},
        "skills": "./skills/", "mcpServers": {NAME: {"url": MCP_URL}}})
    out[".zcode-plugin/plugin.json"] = dumps(simple_dot_manifest(
        {"description_i18n": {"en": SHORT, "zh-CN": SHORT_ZH}}))
    out[".plugin/plugin.json"] = dumps({"name": NAME, "version": VERSION, "description": SHORT,
                                        "author": "Guaq AI", "license": "MIT", "repository": PUBLIC_REPO})
    out[".devin-plugin/plugin.json"] = dumps({
        "name": NAME, "displayName": DISPLAY, "description": SHORT, "homepage": URLS["website"],
        "repository": PUBLIC_REPO, "keywords": KEYWORDS[:6],
        "mcpServers": {NAME: {"url": MCP_URL}}})
    out[".agents/plugins/marketplace.json"] = dumps({
        "name": "employed-plugins", "interface": {"displayName": DISPLAY},
        "plugins": [{"name": NAME, "source": {"source": "local", "path": "./"},
                     "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                     "category": "Productivity"}]})
    out["gemini-extension.json"] = dumps({"name": NAME, "version": VERSION, "description": SHORT,
                                          "mcpServers": {NAME: {"httpUrl": MCP_URL}}})
    out[".minimax-plugin/plugin.json"] = dumps(minimax_manifest())
    out["employed.mcp.json"] = dumps({"schemaVersion": 1, "mcpServers": {NAME: {
        "type": "streamable-http", "url": MCP_URL,
        "description": "Search live job postings and employer hiring data from Employed by Guaq AI",
        "timeout": 30000}}})
    out["package.json"] = dumps({
        "name": "employed-plugins", "version": VERSION, "private": True, "description": SHORT,
        "license": "MIT", "homepage": URLS["website"],
        "repository": {"type": "git", "url": f"git+{PUBLIC_REPO}.git"},
        "keywords": ["mcp", "jobs", "job-search", "hiring"]})
    out["dsh/package.json"] = dumps({
        "name": "employed-dsh", "version": VERSION, "private": True,
        "description": f"{SHORT} DeepSeek Harness bundle.", "license": "MIT",
        "homepage": URLS["website"], "type": "module",
        "repository": {"type": "git", "url": f"git+{DSH_REPO}.git"},
        "keywords": ["dsh-plugin", "mcp", "jobs", "job-search", "hiring"],
        "dsh": {"bundle": {"patch": "./.dsh-plugin/cordis.patch.yml"}}})
    out["mcp-registry/server.json"] = dumps(registry_server_json())
    out["smithery.yaml"] = SMITHERY
    return out


REGISTRY_NAMESPACE = "me.guaqai.jobs/employed"
# The registry never accepts the same version twice, even for a metadata-only change (1.2.0
# went out remote-only; adding the npm package needed 1.2.1). Keep it >= VERSION and bump it
# on every republish.
REGISTRY_VERSION = "1.5.3"


def registry_server_json() -> dict:
    """Published 2026-10-13 (`mcp-publisher login http --domain jobs.guaqai.me`, proof served at
    /.well-known/mcp-registry-auth). The registry names a server by reverse DNS of the domain
    that proves ownership (jobs.guaqai.me -> me.guaqai.jobs/...); the URL people connect to is
    `remotes[0].url`. `packages` lists the npm launcher: the registry checks that the published
    package.json's `mcpName` equals `name`, so NPM_PIN must be a release that carries it."""
    return {
        "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
        "name": REGISTRY_NAMESPACE,
        "title": DISPLAY,
        "description": "Live jobs from employers' own ATS boards, hiring profiles, your profile, tracker.",
        "version": REGISTRY_VERSION,
        "websiteUrl": URLS["website"],
        "repository": {"url": PUBLIC_REPO, "source": "github"},
        "icons": [{"src": f"{SITE}/assets/brand/logo-square-512.png", "mimeType": "image/png",
                   "sizes": ["512x512"]}],
        "remotes": [{"type": "streamable-http", "url": MCP_URL}],
        "packages": [{
            "registryType": "npm", "registryBaseUrl": "https://registry.npmjs.org",
            "identifier": NPM_PACKAGE, "version": NPM_PIN,
            "transport": {"type": "stdio"},
            "environmentVariables": [{
                "name": "GUAQ_API_KEY", "isRequired": True, "isSecret": True,
                "format": "string",
                "description": f"Employed API key from {SITE}/profile (the remote server signs in with OAuth instead)."}],
        }],
    }


SMITHERY = f"""# Smithery configuration for Employed by Guaq AI
# See https://smithery.ai/docs/config#smitheryyaml
# Remote (OAuth) users should connect to {MCP_URL} directly; this stdio entry is the API-key fallback.
startCommand:
  type: stdio
  configSchema:
    type: object
    required:
      - GUAQ_API_KEY
    properties:
      GUAQ_API_KEY:
        type: string
        description: "Employed by Guaq AI API key (create one at {SITE}/profile)"
  commandFunction: |-
    (config) => ({{
      command: 'npx',
      args: ['-y', '{NPM_PACKAGE}@{NPM_PIN}'],
      env: {{
        GUAQ_API_KEY: config.GUAQ_API_KEY
      }}
    }})
"""


def copilot_agents() -> dict[str, str]:
    """GitHub Copilot CLI reads agents for Agent Plugins from com.github.copilot/agents/NAME.agent.md."""
    out = {}
    for a in AGENTS:
        out[f"com.github.copilot/agents/{a}.agent.md"] = (ROOT / "agents" / f"{a}.md").read_text(encoding="utf-8")
    return out


def legacy_skill_targets(skill: str) -> list[Path]:
    """Older install paths in resume-cv that must carry the same copy of a skill."""
    if not (REPO / ".git").exists() and not (REPO / ".git").is_file():
        return []
    return [REPO / "skills" / skill,
            REPO / "scraper" / "skills" / skill,
            REPO / ".codex" / "skills" / skill,
            REPO / ".agents" / "plugins" / "employed" / "skills" / skill]


def skill_files(skill: str = "employed-jobs") -> dict[str, bytes]:
    base = ROOT / "skills" / skill
    return {str(p.relative_to(base)).replace("\\", "/"): p.read_bytes()
            for p in sorted(base.rglob("*")) if p.is_file()}


# --------------------------------------------------------------------------------------
# write / check
# --------------------------------------------------------------------------------------

def all_text_outputs() -> dict[Path, str]:
    files = {ROOT / rel: text for rel, text in derived().items()}
    files.update({ROOT / rel: text for rel, text in copilot_agents().items()})
    return files


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def read_norm(path: Path) -> str | None:
    if not path.exists():
        return None
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


# The legacy copies are installed with `npx skills add` next to the CLI, so they keep the
# pointer to their own references/cli.md (which the plugin copy no longer ships).
MCP_ONLY_LINE = b"Use the `employed` MCP server tools (the hosted connector, signed in with the user's Employed account)."
LEGACY_LINE = (b"Use the `employed` MCP server tools; if they are not connected, see "
               b"`references/cli.md` for the `npx` command-line fallback.")


def legacy_plan() -> dict[Path, bytes]:
    plan: dict[Path, bytes] = {}
    for skill in LEGACY_SKILLS:
        for target in legacy_skill_targets(skill):
            for rel, data in skill_files(skill).items():
                if skill == "employed-jobs" and rel == "SKILL.md":
                    assert MCP_ONLY_LINE in data, "employed-jobs SKILL.md intro changed: update MCP_ONLY_LINE"
                    data = data.replace(MCP_ONLY_LINE, LEGACY_LINE)
                plan[target / rel] = data
    # The packaged .skill archive is rebuilt from the same files.
    return plan


def cmd_write() -> int:
    for path, text in all_text_outputs().items():
        write_text(path, text)
    for path, data in legacy_plan().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    pack_skill_archive()
    print(f"wrote {len(all_text_outputs())} derived files, {len(legacy_plan())} legacy skill files")
    return 0


def pack_skill_archive() -> None:
    target = REPO / "scraper" / "skills" / "employed-jobs.skill"
    if not target.parent.exists():
        return
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, data in skill_files().items():
            info = zipfile.ZipInfo(f"employed-jobs/{rel}", date_time=(2026, 10, 11, 0, 0, 0))
            info.external_attr = 0o644 << 16
            z.writestr(info, data)


def cmd_check() -> int:
    bad = []
    for path, text in all_text_outputs().items():
        if read_norm(path) != text:
            bad.append(str(path.relative_to(ROOT)))
    for path, data in legacy_plan().items():
        if not path.exists() or path.read_bytes().replace(CRLF, LF) != data:
            bad.append(str(path.relative_to(REPO)))
    readers = credential_readers()
    if readers:
        print("public files that read an API key (Claude lint MCP_FORWARDS_CREDENTIAL_ENV):")
        for r in readers:
            print("  " + r)
        return 1
    openai = openai_errors()
    if openai:
        print("the ChatGPT upload would refuse:")
        for r in openai:
            print("  " + r)
        return 1
    words = claude_word_hits()
    if words:
        print("words the Claude directory refuses or holds on:")
        for r in words:
            print("  " + r)
        return 1
    images = image_references()
    if images:
        print("public files that name an image (the Claude directory holds the submission):")
        for r in images:
            print("  " + r)
        return 1
    if bad:
        print("stale derived files (run: python plugins/scripts/build.py write):")
        for b in bad:
            print("  " + b)
        return 1
    print("derived files are up to date")
    return 0


# --------------------------------------------------------------------------------------
# zip: submission artifacts
# --------------------------------------------------------------------------------------

def add_file(z: zipfile.ZipFile, arc: str, data: bytes) -> None:
    info = zipfile.ZipInfo(arc, date_time=(2026, 10, 11, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    z.writestr(info, data)


def add_tree(z: zipfile.ZipFile, src: Path, arc_prefix: str, skip=lambda p: False) -> None:
    for p in sorted(src.rglob("*")):
        if p.is_file() and not skip(p):
            add_file(z, f"{arc_prefix}{p.relative_to(src).as_posix()}", p.read_bytes())


# The Claude directory holds a new plugin that ships any image, font or video it cannot read other
# than a declared icon, or that names one anywhere else. An update must also keep every image of
# the live listing or drop them all (AUTO_REFUSED, 2026-12-24, after 14 of 15 were removed), so
# the public tree ships none.
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".bmp", ".pdf",
                   ".mp4", ".webm", ".mov", ".woff", ".woff2", ".ttf", ".otf"}
IMAGE_NAME = re.compile(r"[\w-]+\.(png|jpe?g|gif|webp|svg|ico|bmp|mp4|webm|mov|woff2?|ttf|otf)\b", re.I)

# chatgpt/ is the superseded first ChatGPT package (its own manifest, an internal
# SUBMISSION.md): the OpenAI ZIP is built from META in cmd_zip, and a second manifest in
# the public tree would confuse directory validators.
# screenshots/ and mcp-registry/ are for store forms and `mcp-publisher`, both run from here.
PUBLIC_EXCLUDE_TOP = {"claude", "scripts", "dist", ".git", "node_modules", "chatgpt", "dsh", "zcode",
                      "screenshots", "mcp-registry"}
# llms-install.md tells an agent to edit a host's config and auto-approve tools, and smithery.yaml
# runs an npm package: the Claude directory holds either for a person (2026-12-25).
PUBLIC_EXCLUDE_FILES = {"docs/SUBMISSIONS.md", "docs/MARKETPLACES.md", "llms-install.md", "smithery.yaml"}
# The demo video is served from the site (DEMO_VIDEO_URL); see the note there.
PUBLIC_EXCLUDE_DIRS = ("assets/demo/",)


def public_files() -> list[Path]:
    out = []
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        if (rel.split("/")[0] in PUBLIC_EXCLUDE_TOP or rel in PUBLIC_EXCLUDE_FILES
                or rel.startswith(PUBLIC_EXCLUDE_DIRS)
                or p.suffix.lower() in BINARY_SUFFIXES):
            continue
        out.append(p)
    return out


# Files in the public tree that may name the API-key variable: each declares it as a value the
# user types into that host's own config form, never one read from their machine.
CREDENTIAL_NAMING_OK = {"smithery.yaml", "mcp-registry/server.json"}
CREDENTIAL_PATTERN = re.compile(rb"GUAQ_API_KEY|API_KEY|\$\{?[A-Z_]*(KEY|TOKEN|SECRET)")


def claude_files() -> dict[str, Path]:
    """What employed-plugins `main` holds: the Claude directory reads every file of the repository
    and refuses or holds on words, so nothing but the plugin itself goes there. Every other host's
    manifest and doc is on the `hosts` branch (public_files)."""
    out = {rel: ROOT / rel for rel in (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json",
                                       ".mcp.json", "LICENSE")}
    out["README.md"] = ROOT / "claude" / "README.md"
    out[".gitattributes"] = ROOT / "claude" / "gitattributes"
    for p in sorted((ROOT / "skills").rglob("*")):
        if p.is_file():
            out[p.relative_to(ROOT).as_posix()] = p
    return out


# The portal's findings of 2026-12-25 and its pre-submission checklist: install steps, shell
# commands, package manager names, $VARIABLES, settings, credential and agent file names, hook
# names, CLI options, character codes.
CLAUDE_BANNED = re.compile(
    r"\b(npm|npx|pnpm|yarn|bunx|pip|pipx|uvx|brew|curl|wget|winget|scoop|sudo|git|CLI)\b"
    r"|\b[Ii]nstall\w*|\$[A-Za-z_{(]|(mcp|settings|plugin|hooks)\.json|\.env\b"
    r"|\b(CLAUDE|AGENTS)\.md\b|SessionStart|PreToolUse|PostToolUse|(?<![\w-])--[A-Za-z]|&#|```"
    r"|\bAPI[ _-]?[Kk]ey")
# Web addresses only stay in the README and in the manifests' link fields.
CLAUDE_ADDRESS = re.compile(r"https?://|/v1/|\b[\w-]+\.(com|me|io|ai|org|top)\b")
ADDRESS_OK = {"README.md", "LICENSE", ".mcp.json", ".claude-plugin/plugin.json",
              ".claude-plugin/marketplace.json"}


def claude_word_hits() -> list[str]:
    hits = []
    for rel, p in claude_files().items():
        text = p.read_text(encoding="utf-8")
        found = [m.group(0) for m in CLAUDE_BANNED.finditer(text)]
        if rel not in ADDRESS_OK:
            found += [m.group(0) for m in CLAUDE_ADDRESS.finditer(text)]
        hits += [f"{rel}: {w}" for w in sorted(set(found))]
    return hits


def png_problem(data: bytes) -> str | None:
    """None for a PNG that decodes (signature, chunk CRCs, pixel stream), else what is wrong."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return "not a PNG signature (a line-ending rewrite strips its carriage return)"
    i, idat = 8, b""
    while i + 12 <= len(data):
        n = int.from_bytes(data[i:i + 4], "big")
        kind, body = data[i + 4:i + 8], data[i + 8:i + 8 + n]
        if int.from_bytes(data[i + 8 + n:i + 12 + n], "big") != zlib.crc32(kind + body):
            return "bad chunk checksum"
        if kind == b"IDAT":
            idat += body
        if kind == b"IEND":
            try:
                zlib.decompress(idat)
            except zlib.error:
                return "pixel data does not decompress"
            return None
        i += 12 + n
    return "truncated"


def _contrast(a: str, b: str) -> float:
    def lum(h: str) -> float:
        c = [int(h[k:k + 2], 16) / 255 for k in (1, 3, 5)]
        c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def openai_errors(manifest: dict | None = None, mcp: dict | None = None) -> list[str]:
    """OpenAI's documented upload and final-submission rules, checked before upload.
    https://developers.openai.com/plugins/deploy/submission-errors"""
    m, mc = manifest or openai_plugin_manifest(), mcp or openai_mcp()
    bad: list[str] = []
    need = lambda ok, what: None if ok else bad.append(what)

    need(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", m.get("name", "")) and len(m["name"]) <= 64, "name")
    need(re.fullmatch(r"\d+\.\d+\.\d+([-+][\w.-]+)?", m.get("version", "")), "version is not semver")
    need(0 < len(m.get("description", "")) <= 1024, "description over 1024")
    need(m.get("author", {}).get("name"), "author.name")
    need(len(m.get("keywords", [])) <= 25, "over 25 keywords")
    ext = m["extensions"]["com.openai"]
    ui = ext["interface"]
    for key, limit in (("displayName", 30), ("shortDescription", 30), ("longDescription", 4000),
                       ("developerName", 80)):
        v = ui.get(key, "")
        need(v.strip() and len(v) <= limit and (key == "longDescription" or "\n" not in v), f"interface.{key}")
    need(ui.get("category") in ("Productivity", "Creativity", "Developer Tools", "Business & Operations",
                                "Data & Analytics", "Communication", "Education & Research", "Security",
                                "Finance", "Healthcare", "Travel", "Entertainment", "Other"), "category")
    caps = ui.get("capabilities", [])
    need(len(caps) <= 20 and all(0 < len(c) <= 120 for c in caps), "capabilities")
    prompts = ui.get("defaultPrompt", [])
    need(len(prompts) <= 3 and len({" ".join(p.split()) for p in prompts}) == len(prompts)
         and all(0 < len(p) <= 128 and "\n" not in p and "@" not in p for p in prompts), "defaultPrompt")
    for key in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"):
        need(ui.get(key, "").startswith("https://") and len(ui[key]) <= 1024, f"interface.{key}")
    for key, against in (("brandColor", "#FFFFFF"), ("brandColorDark", "#212121")):
        c = ui.get(key, "")
        need(re.fullmatch(r"#[0-9A-Fa-f]{6}", c) and _contrast(c, against) >= 2, f"{key} format or contrast")
    need("screenshots" not in ui, "interface.screenshots is refused")
    for key in ("composerIcon", "logo"):
        rel = ui.get(key, "")
        f = ROOT / rel[2:]
        if not (rel.startswith("./") and ".." not in rel and f.is_file()):
            bad.append(f"interface.{key}: file missing")
            continue
        data = f.read_bytes()
        problem = png_problem(data)
        w, h = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        need(not problem and w == h and 48 <= w <= 4096 and len(data) <= 5 * 1024 * 1024,
             f"interface.{key}: {problem or 'must be square, 48-4096 px, 5 MiB'}")

    review = ext.get("review", {})
    pos, neg = (review.get("test_cases", {}).get(k, []) for k in ("positive", "negative"))
    need(len(pos) == 5 and len(neg) == 3, "exactly 5 positive and 3 negative test cases")
    need(all(c.get(k) for c in pos for k in ("description", "prompt", "tools_triggered", "expected_behavior")),
         "positive test case field missing")
    need(all(c.get("description") and c.get("prompt") for c in neg), "negative test case field missing")
    need(review.get("demo_recording_url", "").startswith("https://"), "demo_recording_url")
    need(ext.get("publication", {}).get("release_notes"), "release_notes")

    skills = []
    for f in sorted((ROOT / "skills").glob("*/SKILL.md")):
        parts = f.read_text(encoding="utf-8").split("---\n", 2)
        head = dict(re.findall(r"^(name|description): (.+)$", parts[1] if len(parts) == 3 else "", re.M))
        name, desc = head.get("name", ""), head.get("description", "")
        skills.append(name)
        need(len(parts) == 3 and name and 0 < len(desc) <= 1024 and parts[2].strip(), f"{f.parent.name}: front matter")
        need(len(f"{m['name']}:{name}") <= 64 and name == f.parent.name, f"{f.parent.name}: skill name")
        need(": " not in desc or desc[0] in "\"'", f"{f.parent.name}: unquoted ': ' breaks the YAML")
    need(len(set(skills)) == len(skills) and skills, "skills missing or duplicated")
    on = ext.get("onboardingSkill", "")
    need(on.startswith("./") and (ROOT / on[2:]).is_file(), "onboardingSkill")

    for name, server in mc["mcpServers"].items():
        need(server.get("url", "").startswith("https://") and not server.get("headers"), f"{name}: url/headers")
        auth = server.get("extensions", {}).get("com.openai", {}).get("auth", {})
        need(auth.get("type") in ("none", "oauth", "mixed"), f"{name}: auth.type")
        if auth.get("type") in ("oauth", "mixed"):
            mode = auth.get("client", {}).get("mode")
            need(mode in ("dcr", "cimd", "provided"), f"{name}: client.mode")
            for key in ("authorizationUrl", "tokenUrl") + (("registrationUrl",) if mode == "dcr" else ()):
                need(auth.get(key, "").startswith("https://"), f"{name}: auth.{key}")
            need(mode != "provided" or auth["client"].get("clientId"), f"{name}: client.clientId")
    return bad


def credential_readers() -> list[str]:
    """Public files the Claude directory lint would hold for reading a credential."""
    hits = []
    for p in public_files():
        rel = p.relative_to(ROOT).as_posix()
        if rel in CREDENTIAL_NAMING_OK or p.suffix.lower() in {".png", ".jpg", ".svg", ".ico"}:
            continue
        if CREDENTIAL_PATTERN.search(p.read_bytes()):
            hits.append(rel)
    return hits


def image_references() -> list[str]:
    """Public text that names an image, font or video."""
    hits = []
    for p in public_files():
        rel = p.relative_to(ROOT).as_posix()
        text = p.read_text(encoding="utf-8", errors="replace")
        hits += [f"{rel}: {m.group(0)}" for m in IMAGE_NAME.finditer(text)]
    return hits


def dsh_files() -> dict[str, Path]:
    """Guaq-AI/employed-dsh: published path -> source file."""
    src = ROOT / "dsh"
    out = {p.relative_to(src).as_posix(): p for p in sorted(src.rglob("*")) if p.is_file()}
    out["LICENSE"] = ROOT / "LICENSE"
    for p in sorted((ROOT / "skills").rglob("*")):
        if p.is_file():
            out[f"skills/{p.relative_to(ROOT / 'skills').as_posix()}"] = p
    return out


def ms_manifest() -> dict:
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/teams/v1.29/MicrosoftTeams.schema.json",
        "manifestVersion": "1.29",
        "version": MS_VERSION,
        "id": MS_APP_ID,
        "developer": {"name": "Guaq AI", "websiteUrl": URLS["website"],
                      "privacyUrl": URLS["privacy"], "termsOfUseUrl": URLS["terms"]},
        "name": {"short": MS_NAME, "full": MS_NAME},
        "description": {"short": "Search live jobs verified on real employer ATS boards.", "full": MS_LONG},
        # Cowork strips any widget CSP origin not listed here (fail closed, with a warning card).
        "validDomains": ["jobs.guaqai.me"],
        "icons": {"color": "color.png", "outline": "outline.png"},
        "accentColor": "#CCFF33",
        "agentSkills": [{"folder": f"./skills/{s}"} for s in SKILLS],
        "agentConnectors": [{
            "id": "employed-jobs-mcp", "displayName": MS_NAME,
            "description": "Search live job postings, employer hiring profiles and hiring-market data.",
            "toolSource": {"remoteMcpServer": {
                "mcpServerUrl": MCP_URL,
                "authorization": {"type": "OAuthPluginVault", "referenceId": MS_OAUTH_REFERENCE_ID}}}}],
    }


def cmd_zip() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    skill_dirs = ROOT / "skills"
    readme = (ROOT / "README.md").read_bytes()
    license_ = (ROOT / "LICENSE").read_bytes()

    # OpenAI: ChatGPT and Codex plugin directory (root plugin.json + mcp.json with OAuth declaration).
    with zipfile.ZipFile(DIST / "employed-openai-plugin.zip", "w") as z:
        add_file(z, "plugin.json", dumps(openai_plugin_manifest()).encode())
        add_file(z, "mcp.json", dumps(openai_mcp()).encode())
        add_file(z, "README.md", readme)
        add_file(z, "LICENSE", license_)
        for a in ("logo.png", "logo-square-1024.png", "icon-192.png", "icon-512.png"):
            add_file(z, f"assets/{a}", (ROOT / "assets" / a).read_bytes())
        # The skills carry no npx/API-key fallback any more (it lives with the CLI in
        # scraper/skills): OpenAI's scan flagged a skill telling the model to run a downloaded
        # package, and the Claude lint a skill reading a key from the user's machine.
        for p in sorted(skill_dirs.rglob("*")):
            rel = p.relative_to(skill_dirs).as_posix()
            if not p.is_file():
                continue
            data = p.read_bytes()
            assert b"npx" not in data and b"GUAQ_API_KEY" not in data, f"skill {rel} points at the CLI"
            add_file(z, f"skills/{rel}", data)

    # Microsoft 365 Copilot Cowork: Unified App Manifest package. Without the vault reference
    # the connector cannot sign in from Copilot Chat or Researcher, so no package is better
    # than one that fails Microsoft's review again.
    if MS_OAUTH_REFERENCE_ID:
        with zipfile.ZipFile(DIST / "employed-m365-cowork.zip", "w") as z:
            add_file(z, "manifest.json", dumps(ms_manifest()).encode())
            add_file(z, "color.png", (ROOT / "assets" / "icon-192.png").read_bytes())
            add_file(z, "outline.png", (ROOT / "assets" / "outline.png").read_bytes())
            add_tree(z, skill_dirs, "skills/")
    else:
        print("skipped employed-m365-cowork.zip: set M365_OAUTH_REFERENCE_ID (Teams Developer Portal, "
              "OAuth client registration)", file=sys.stderr)

    # MiniMax: same tree as the public repository (ZIP root holds .minimax-plugin/plugin.json).
    with zipfile.ZipFile(DIST / "employed-minimax-plugin.zip", "w") as z:
        for p in public_files():
            rel = p.relative_to(ROOT).as_posix()
            if rel != ".minimax-plugin/plugin.json":
                add_file(z, rel, p.read_bytes())
        # MiniMax wants an icon in its own package.
        add_file(z, ".minimax-plugin/plugin.json",
                 dumps({**minimax_manifest(), "icon": "assets/icon-512.png"}).encode())
        add_file(z, "assets/icon-512.png", (ROOT / "assets" / "icon-512.png").read_bytes())

    # Claude directory / generic: the public tree as a zip (for claude --plugin-url, manual review).
    with zipfile.ZipFile(DIST / "employed-plugin-bundle.zip", "w") as z:
        for p in public_files():
            add_file(z, p.relative_to(ROOT).as_posix(), p.read_bytes())

    # Antigravity: strict plugin.json (name + description only) for `agy plugin install <dir>`.
    ag = DIST / "antigravity" / NAME
    (ag / "skills").mkdir(parents=True)
    ag.joinpath("plugin.json").write_text(dumps({
        "$schema": "https://antigravity.google/schemas/v1/plugin.json", "name": NAME,
        "description": SHORT}), encoding="utf-8", newline="\n")
    ag.joinpath("mcp_config.json").write_text(derived()["mcp_config.json"], encoding="utf-8", newline="\n")
    shutil.copytree(skill_dirs, ag / "skills", dirs_exist_ok=True)
    shutil.copytree(ROOT / "agents", ag / "agents")

    # ZCode marketplace PR: dist/zcode mirrors the zai-org/zcode-plugins layout
    # (external_plugins/employed/ plus the shared assets/employed/icon.png the CDN serves).
    # Its READMEs (zcode/) are a matched EN/zh-CN pair that documents network use and side
    # effects, as the ZCode contribution guide requires.
    zc = DIST / "zcode" / "external_plugins" / NAME
    for rel, src in ((".zcode-plugin/plugin.json", ".zcode-plugin/plugin.json"), (".mcp.json", ".mcp.json"),
                     ("README.md", "zcode/README.md"), ("README_CN.md", "zcode/README_CN.md"),
                     ("LICENSE", "LICENSE")):
        (zc / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / src, zc / rel)
    shutil.copytree(skill_dirs, zc / "skills")
    shutil.copytree(ROOT / "agents", zc / "agents")
    shutil.copytree(ROOT / "commands", zc / "commands")
    (DIST / "zcode" / "assets" / NAME).mkdir(parents=True)
    shutil.copy2(ROOT / "assets" / "icon-512.png", DIST / "zcode" / "assets" / NAME / "icon.png")

    for p in sorted(DIST.glob("*.zip")):
        print(f"{p.name:34s} {p.stat().st_size:8d} bytes")
    print("dirs: dist/antigravity/employed, dist/zcode (external_plugins/employed, assets/employed)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["write", "check", "zip"])
    args = ap.parse_args(argv)
    return {"write": cmd_write, "check": cmd_check, "zip": cmd_zip}[args.cmd]()


if __name__ == "__main__":
    sys.exit(main())
