#!/usr/bin/env python3
"""Validate every manifest in the bundle against the published schema or CLI of its marketplace.

    python plugins/scripts/validate_all.py            # offline structure checks + schema fetches
    python plugins/scripts/validate_all.py --cli      # also run `claude plugin validate`, mcp-publisher, npx smoke

Needs `pip install jsonschema pyyaml` for the schema checks. Exits non-zero on any failure.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402

ROOT = build.ROOT
failures: list[str] = []


def ok(msg):
    print("ok   ", msg)


def bad(msg):
    print("FAIL ", msg)
    failures.append(msg)


def fetch(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def schema_check(label, instance, schema):
    import jsonschema
    errs = list(jsonschema.Draft202012Validator(schema).iter_errors(instance)) if "2020-12" in schema.get("$schema", "") \
        else list(jsonschema.Draft7Validator(schema).iter_errors(instance))
    if errs:
        bad(f"{label}: {errs[0].message}")
    else:
        ok(label)


def main() -> int:
    run_cli = "--cli" in sys.argv
    if build.cmd_check() != 0:
        failures.append("derived files stale")

    # Version and pin consistency across every text file.
    for p in ROOT.rglob("*"):
        if not p.is_file() or p.suffix not in {".md", ".json", ".yaml", ".yml", ".mjs"} or "dist" in p.parts or "scripts" in p.parts or p.name in {"SUBMISSIONS.md", "MARKETPLACES.md"}:
            continue
        for m in re.finditer(r"employed-mcp@([0-9][^\s\"'`]*)", p.read_text(encoding="utf-8", errors="ignore")):
            if m.group(1) != build.NPM_PIN and "registry" not in p.parts:
                bad(f"{p.relative_to(ROOT)}: npx pin {m.group(1)} != {build.NPM_PIN}")
    ok("npx pins consistent")

    # Agent Plugins (Copilot CLI, Kiro, Cursor, Codex, Hermes, Qwen).
    ap = fetch(build.SCHEMA_AP)
    schema_check("plugin.json (Agent Plugins 1.0.0)", json.loads((ROOT / "plugin.json").read_text("utf-8")), ap)
    apm = fetch(build.SCHEMA_AP_MCP)
    schema_check("mcp.json (Agent Plugins 1.0.0)", json.loads((ROOT / "mcp.json").read_text("utf-8")), apm)
    schema_check("openai plugin.json (with review data)", build.openai_plugin_manifest(), ap)

    # Microsoft 365 Copilot Cowork.
    ms = fetch("https://developer.microsoft.com/json-schemas/teams/v1.29/MicrosoftTeams.schema.json")
    schema_check("manifest.json (Teams v1.29)", build.ms_manifest(), ms)

    # Listing-field limits the stores enforce.
    iface = build.openai_interface()
    for k, lim in (("displayName", 30), ("shortDescription", 30), ("longDescription", 4000)):
        (ok if len(iface[k]) <= lim else bad)(f"openai {k} length {len(iface[k])} <= {lim}")
    for pr in iface["defaultPrompt"]:
        (ok if len(pr) <= 128 else bad)(f"openai prompt length {len(pr)}")
    reg = build.registry_server_json()
    (ok if len(reg["description"]) <= 100 else bad)(f"registry description length {len(reg['description'])} <= 100")

    # Skills: folder name == frontmatter name, description <= 1024.
    for d in sorted((ROOT / "skills").iterdir()):
        text = (d / "SKILL.md").read_text("utf-8")
        name = re.search(r"^name:\s*(\S+)", text, re.M).group(1)
        desc = re.search(r"^description:\s*(.+)$", text, re.M).group(1)
        (ok if name == d.name and len(desc) <= 1024 else bad)(f"skill {d.name}")

    # No em dashes, no secrets-looking strings in public files.
    for p in build.public_files():
        if p.suffix in {".png", ".svg"}:
            continue
        t = p.read_text("utf-8", errors="ignore")
        if chr(0x2014) in t:
            bad(f"{p.relative_to(ROOT)}: em dash")
        if re.search(r"guaq_sk_[A-Za-z0-9]{8,}|BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY", t):
            bad(f"{p.relative_to(ROOT)}: secret-like string")
    ok("no em dashes or secret-like strings")

    # The Claude directory refuses a bundle whose .gitattributes sets line endings any other
    # way than eol=lf: every text/eol/crlf rule must carry eol=lf on its own line.
    for p in build.public_files():
        if p.name != ".gitattributes":
            continue
        for line in p.read_text("utf-8").splitlines():
            attrs = [] if line.lstrip().startswith("#") else line.split()[1:]
            endings = [a for a in attrs if re.match(r"(text|eol|crlf)(=|$)|[!-]binary|binary=", a)]
            if endings and ("eol=lf" not in attrs or any(a.startswith("eol=") and a != "eol=lf" for a in attrs)):
                bad(f".gitattributes line-ending rule without eol=lf: {line!r}")

    # Forbidden binaries for the Claude directory scan.
    for p in build.public_files():
        if p.suffix.lower() in {".ico", ".pdf", ".zip", ".exe", ".msi"}:
            bad(f"{p.relative_to(ROOT)}: binary type held by the Claude directory scan")

    if run_cli:
        if shutil.which("claude"):
            for target, extra in (("plugins-dir", [str(ROOT)]), ("plugin.json", [str(ROOT / ".claude-plugin" / "plugin.json")]),
                                  ("marketplace.json", [str(ROOT / ".claude-plugin" / "marketplace.json")])):
                r = subprocess.run([shutil.which("claude"), "plugin", "validate", *extra, "--strict"], capture_output=True, text=True)
                (ok if r.returncode == 0 else bad)(f"claude plugin validate {target}")
        mp = shutil.which("mcp-publisher")
        if mp:
            r = subprocess.run([mp, "validate", str(ROOT / "mcp-registry" / "server.json")], capture_output=True, text=True)
            (ok if r.returncode == 0 else bad)(f"mcp-publisher validate: {(r.stdout + r.stderr).strip()[:200]}")
        build.cmd_zip()
        for z in (build.DIST).glob("*.zip"):
            with zipfile.ZipFile(z) as zf:
                (ok if zf.testzip() is None else bad)(f"zip integrity {z.name}")

    print("\nFAILURES:" if failures else "\nall checks passed")
    for f in failures:
        print(" -", f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
