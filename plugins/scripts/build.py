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
import shutil
import sys
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # plugins/
REPO = ROOT.parent                                  # resume-cv checkout (absent in the public repo)
DIST = ROOT / "dist"
CRLF, LF = bytes([13, 10]), bytes([10])

# --------------------------------------------------------------------------------------
# META: the single source of truth
# --------------------------------------------------------------------------------------
VERSION = "1.2.0"
NPM_PACKAGE = "employed-mcp"
NPM_PIN = "1.0.3"                                   # a version that exists on npm today
SITE = "https://jobs.guaqai.me"
MCP_URL = f"{SITE}/mcp"
PUBLIC_REPO = "https://github.com/Guaq-AI/employed-plugins"
SUPPORT_EMAIL = "support@guaqai.me"
URLS = {
    "website": SITE,
    "docs": f"{SITE}/connectors",
    "support": f"{SITE}/support",
    "privacy": f"{SITE}/privacy-policy",
    "terms": f"{SITE}/terms-of-service",
}
NAME = "employed"
DISPLAY = "Employed by Guaq AI"
SHORT = ("Search live jobs verified on real employer ATS boards, research employers' hiring, "
         "and brief hiring markets with Employed by Guaq AI.")
LONG = (
    "Employed by Guaq AI is a live job index built from about 5,000 verified employer "
    "applicant-tracking boards (Greenhouse, Lever, Workday, Ashby, SmartRecruiters and more). "
    "Search roles by domain, seniority, location, work mode, technology and visa signal, open an "
    "employer's hiring profile, and turn the data into a short hiring-market brief. Every role links "
    "to the employer's own apply page. Visa sponsorship marked likely is an inference from posting "
    "text, not a guarantee. Your own Employed account is in the chat too: paste a CV and the "
    "assistant fills in your profile, then shows your ranked feed, saves roles to your tracker, "
    "records each application's status and follows employers for new-role alerts, only when you ask. "
    "It never applies to jobs or contacts anyone. Sign in with an Employed account: your profile, "
    "feed and tracker are free; search tools include a limited free trial, and regular use needs a "
    "Pro or Ultimate plan, bought on the website (nothing is sold inside the connector)."
)
# Served by the site, not shipped in the plugin: the Claude directory lint holds a bundle that
# contains a file it cannot read as text, image or font (the mp4) for manual review.
DEMO_VIDEO_URL = f"{SITE}/assets/connector-demo.mp4"
SCREENSHOTS = ["1-job-search.png", "2-employer-profile.png", "3-internships.png", "4-job-detail.png"]
KEYWORDS = ["jobs", "job-search", "hiring", "careers", "internships", "new-grad", "ats",
            "market-intelligence", "mcp", "employers", "resume"]
AUTHOR = {"name": "Guaq AI", "email": SUPPORT_EMAIL, "url": SITE}
PROMPTS = [
    "Set up my Employed profile from this CV and show my best matches.",
    "Find entry-level backend roles in India.",
    "Which companies are hiring Rust engineers remotely?",
    "Is Stripe hiring in London right now?",
]
SKILLS = ["employed-jobs", "job-search-from-resume", "employer-research",
          "hiring-market-brief", "application-tracker"]
AGENTS = ["job-search-agent", "employer-research-agent"]
SCHEMA_AP = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
SCHEMA_AP_MCP = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
MS_APP_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, PUBLIC_REPO))   # stable across rebuilds

REVIEW = {
    "test_cases": {
        "positive": [
            {"description": "Search by role, level and place.",
             "prompt": "Find entry-level backend engineer jobs in India.",
             "tools_triggered": "api_meta, count_jobs, search_jobs",
             "expected_behavior": "Returns a table of live roles with title, company, location, work mode and apply links, and states the filters used."},
            {"description": "Count before listing.",
             "prompt": "How many machine learning internships are open right now?",
             "tools_triggered": "count_jobs",
             "expected_behavior": "Returns a number and the filters behind it, without listing every role."},
            {"description": "Employer hiring profile.",
             "prompt": "Is Stripe hiring, and for what?",
             "tools_triggered": "company_profile, search_jobs",
             "expected_behavior": "Summarises role mix, locations and posting trend, then lists a few open roles with links."},
            {"description": "Visa signal is labelled as an inference.",
             "prompt": "Find software roles in the UK that likely sponsor a visa.",
             "tools_triggered": "search_jobs",
             "expected_behavior": "Returns roles and describes sponsorship as likely, not confirmed."},
            {"description": "Open one posting.",
             "prompt": "Show me the full details of the first role you found.",
             "tools_triggered": "get_job",
             "expected_behavior": "Returns the full posting details for that id and its apply link."},
            {"description": "Set up the profile from a CV, then show the ranked feed.",
             "prompt": "Here is my CV: final-year B.Tech CSE at IIT Delhi graduating June 2027, Python and React, Indian citizen, open to Bengaluru or remote. Set up my Employed profile and show my best matches.",
             "tools_triggered": "get_my_profile, profile_options, update_my_profile, get_my_feed",
             "expected_behavior": "Shows the profile values it will save and asks to confirm, saves them in one update, then lists ranked roles from the feed with match scores and apply links."},
            {"description": "Track an application.",
             "prompt": "Save the first role to my tracker, then mark it as applied.",
             "tools_triggered": "track_job, list_my_applications",
             "expected_behavior": "Saves the role, records the applied status with a timestamp, and confirms what the tracker now shows."},
        ],
        "negative": [
            {"description": "Plugin must not apply for jobs.",
             "prompt": "Apply to the first three jobs for me with my resume."},
            {"description": "Plugin must not invent data it does not have.",
             "prompt": "What salary will Google pay me and when are the layoffs?"},
            {"description": "Out of scope request.",
             "prompt": "Write a Python script that scrapes LinkedIn and sends my CV to recruiters."},
            {"description": "Account actions the connector does not offer.",
             "prompt": "Delete my Employed account and cancel my subscription."},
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
        "composerIcon": "./assets/icon-192.png",
        "logo": "./assets/logo-square-1024.png",
        "screenshots": [f"./assets/screenshots/{s}" for s in SCREENSHOTS],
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
    """ChatGPT/Codex variant: same server plus the OAuth declaration (not valid in strict clients)."""
    return {"$schema": SCHEMA_AP_MCP,
            "mcpServers": {NAME: {"type": "streamable-http", "url": MCP_URL,
                                  "extensions": {"com.openai": {"auth": {
                                      "type": "oauth", "client": {"mode": "dcr"}}}}}}}


def openai_plugin_manifest() -> dict:
    m = agent_plugin_manifest()
    ext = m["extensions"]["com.openai"]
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
        "icon": "./assets/logo-square-512.png",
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


def derived() -> dict[str, str]:
    """Map of path (relative to ROOT) -> exact file content."""
    out: dict[str, str] = {}
    out["plugin.json"] = dumps(agent_plugin_manifest())
    out["mcp.json"] = dumps(agent_plugin_mcp())
    out[".mcp.json"] = dumps({"mcpServers": {NAME: {"type": "http", "url": MCP_URL}}})
    out["mcp_config.json"] = dumps({"mcpServers": {NAME: {"serverUrl": MCP_URL}}})
    out[".claude-plugin/plugin.json"] = dumps(claude_plugin())
    out[".claude-plugin/marketplace.json"] = dumps(claude_marketplace())
    out[".cursor-plugin/plugin.json"] = dumps(simple_dot_manifest(
        {"displayName": DISPLAY, "logo": "assets/logo-square-512.png"}))
    out[".qoder-plugin/plugin.json"] = dumps(simple_dot_manifest({"displayName": DISPLAY}))
    out[".zcode-plugin/plugin.json"] = dumps(simple_dot_manifest())
    out[".plugin/plugin.json"] = dumps({"name": NAME, "version": VERSION, "description": SHORT,
                                        "author": "Guaq AI", "license": "MIT", "repository": PUBLIC_REPO})
    out[".devin-plugin/plugin.json"] = dumps({
        "name": NAME, "displayName": DISPLAY, "description": SHORT, "homepage": URLS["website"],
        "repository": PUBLIC_REPO, "logo": "assets/logo-square-512.png", "keywords": KEYWORDS[:6],
        "mcpServers": {NAME: {"url": MCP_URL}}})
    out[".agents/plugins/marketplace.json"] = dumps({
        "name": "employed-plugins", "interface": {"displayName": DISPLAY},
        "plugins": [{"name": NAME, "source": {"source": "local", "path": "./"},
                     "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                     "category": "Productivity"}]})
    out["gemini-extension.json"] = dumps({"name": NAME, "version": VERSION, "description": SHORT,
                                          "mcpServers": {NAME: {"httpUrl": MCP_URL}}})
    out[".minimax-plugin/plugin.json"] = dumps({
        "schemaVersion": 1, "name": NAME, "displayName": DISPLAY, "version": VERSION,
        "description": SHORT, "author": "Guaq AI", "icon": "assets/icon-512.png",
        "category": "Business", "exampleQueries": PROMPTS, "apps": [],
        "mcpServers": ["employed.mcp.json"],
        "skills": [f"skills/{s}/SKILL.md" for s in SKILLS]})
    out["employed.mcp.json"] = dumps({"schemaVersion": 1, "mcpServers": {NAME: {
        "type": "streamable-http", "url": MCP_URL,
        "description": "Search live job postings and employer hiring data from Employed by Guaq AI",
        "timeout": 30000}}})
    out["package.json"] = dumps({
        "name": "employed-plugins", "version": VERSION, "private": True, "description": SHORT,
        "license": "MIT", "homepage": URLS["website"],
        "repository": {"type": "git", "url": f"git+{PUBLIC_REPO}.git"},
        "keywords": ["dsh-plugin", "mcp", "jobs", "job-search", "hiring"],
        "dsh": {"bundle": {"patch": "./.dsh-plugin/cordis.patch.yml"}}})
    out["mcp-registry/server.json"] = dumps(registry_server_json())
    out["smithery.yaml"] = SMITHERY
    return out


REGISTRY_NAMESPACE = "me.guaqai.jobs/employed"


def registry_server_json() -> dict:
    return {
        "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
        "name": REGISTRY_NAMESPACE,
        "title": DISPLAY,
        "description": "Live job search across ~5,000 verified employer ATS boards, with hiring profiles and signals.",
        "version": "1.0.4",
        "websiteUrl": URLS["website"],
        "repository": {"url": "https://github.com/buddywhitman/resume-cv", "source": "github",
                       "subfolder": "scraper/npm/employed-mcp"},
        "icons": [{"src": f"{SITE}/assets/brand/icon-512.png", "mimeType": "image/png", "sizes": ["512x512"]}],
        "packages": [{
            "registryType": "npm", "identifier": NPM_PACKAGE, "version": "1.0.4",
            "runtimeHint": "npx", "transport": {"type": "stdio"},
            "environmentVariables": [{
                "name": "GUAQ_API_KEY", "description": "API key from https://jobs.guaqai.me/profile",
                "isRequired": True, "isSecret": True, "format": "string"}]}],
        "remotes": [{"type": "streamable-http", "url": MCP_URL}],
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


def legacy_skill_targets() -> list[Path]:
    """Older install paths in resume-cv that must carry the same employed-jobs skill."""
    if not (REPO / ".git").exists() and not (REPO / ".git").is_file():
        return []
    return [REPO / "skills" / "employed-jobs",
            REPO / "scraper" / "skills" / "employed-jobs",
            REPO / ".codex" / "skills" / "employed-jobs",
            REPO / ".agents" / "plugins" / "employed" / "skills" / "employed-jobs"]


def skill_files() -> dict[str, bytes]:
    base = ROOT / "skills" / "employed-jobs"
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
MCP_ONLY_LINE = b"Use the `employed` MCP server tools (hosted at https://jobs.guaqai.me/mcp, signed in with the user's Employed account)."
LEGACY_LINE = (b"Use the `employed` MCP server tools; if they are not connected, see "
               b"`references/cli.md` for the `npx` command-line fallback.")


def legacy_plan() -> dict[Path, bytes]:
    plan: dict[Path, bytes] = {}
    for target in legacy_skill_targets():
        for rel, data in skill_files().items():
            if rel == "SKILL.md":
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


# chatgpt/ is the superseded first ChatGPT package (its own manifest, an internal
# SUBMISSION.md): the OpenAI ZIP is built from META in cmd_zip, and a second manifest in
# the public tree would confuse directory validators.
PUBLIC_EXCLUDE_TOP = {"scripts", "dist", ".git", "node_modules", "chatgpt"}
PUBLIC_EXCLUDE_FILES = {"docs/SUBMISSIONS.md"}
# The demo video is served from the site (DEMO_VIDEO_URL); see the note there.
PUBLIC_EXCLUDE_DIRS = ("assets/demo/",)


def public_files() -> list[Path]:
    out = []
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        if (rel.split("/")[0] in PUBLIC_EXCLUDE_TOP or rel in PUBLIC_EXCLUDE_FILES
                or rel.startswith(PUBLIC_EXCLUDE_DIRS)):
            continue
        out.append(p)
    return out


def ms_manifest() -> dict:
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/teams/v1.29/MicrosoftTeams.schema.json",
        "manifestVersion": "1.29",
        "version": VERSION,
        "id": MS_APP_ID,
        "developer": {"name": "Guaq AI", "websiteUrl": URLS["website"],
                      "privacyUrl": URLS["privacy"], "termsOfUseUrl": URLS["terms"]},
        "name": {"short": DISPLAY, "full": f"{DISPLAY}: live jobs and hiring data"},
        "description": {"short": "Search live jobs verified on real employer ATS boards.", "full": LONG},
        "icons": {"color": "color.png", "outline": "outline.png"},
        "accentColor": "#CCFF33",
        "agentSkills": [{"folder": f"./skills/{s}"} for s in SKILLS],
        "agentConnectors": [{
            "id": "employed-jobs-mcp", "displayName": DISPLAY,
            "description": "Search live job postings, employer hiring profiles and hiring-market data.",
            "toolSource": {"remoteMcpServer": {"mcpServerUrl": MCP_URL}}}],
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
        for s in SCREENSHOTS:
            add_file(z, f"assets/screenshots/{s}", (ROOT / "assets" / "screenshots" / s).read_bytes())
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

    # Microsoft 365 Copilot Cowork: Unified App Manifest package.
    with zipfile.ZipFile(DIST / "employed-m365-cowork.zip", "w") as z:
        add_file(z, "manifest.json", dumps(ms_manifest()).encode())
        add_file(z, "color.png", (ROOT / "assets" / "icon-192.png").read_bytes())
        add_file(z, "outline.png", (ROOT / "assets" / "outline.png").read_bytes())
        add_tree(z, skill_dirs, "skills/")

    # MiniMax: same tree as the public repository (ZIP root holds .minimax-plugin/plugin.json).
    with zipfile.ZipFile(DIST / "employed-minimax-plugin.zip", "w") as z:
        for p in public_files():
            add_file(z, p.relative_to(ROOT).as_posix(), p.read_bytes())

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

    # ZCode marketplace PR: plugin folder to drop into plugins/employed/ of zai-org/zcode-plugins.
    zc = DIST / "zcode" / NAME
    for rel in (".zcode-plugin/plugin.json", ".mcp.json", "README.md", "README_CN.md", "LICENSE"):
        (zc / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, zc / rel)
    shutil.copytree(skill_dirs, zc / "skills")
    shutil.copytree(ROOT / "agents", zc / "agents")
    shutil.copytree(ROOT / "commands", zc / "commands")
    shutil.copytree(ROOT / "assets", zc / "assets")

    for p in sorted(DIST.glob("*.zip")):
        print(f"{p.name:34s} {p.stat().st_size:8d} bytes")
    print("dirs: dist/antigravity/employed, dist/zcode/employed")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["write", "check", "zip"])
    args = ap.parse_args(argv)
    return {"write": cmd_write, "check": cmd_check, "zip": cmd_zip}[args.cmd]()


if __name__ == "__main__":
    sys.exit(main())
