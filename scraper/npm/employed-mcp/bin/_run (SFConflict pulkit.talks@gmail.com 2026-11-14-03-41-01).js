#!/usr/bin/env node
"use strict";
// Shared launcher for both bins: this package is a thin wrapper, not a rewrite.
// guaq_mcp.py / guaq_cli.py / guaq_client.py are deliberately stdlib-only Python (see
// their own docstrings) so anyone can `curl` them onto a locked-down machine with zero
// installs - this npm package exists ONLY to make `npx employed-mcp` / `npx employed` fetch and
// run that same code without the user finding and copying the raw files themselves.
// Requires a Python 3 interpreter on PATH; it does not, and cannot, ship one.
const { spawnSync } = require("child_process");
const path = require("path");
const fs = require("fs");

function findPython() {
  const candidates = process.platform === "win32"
    ? ["python", "python3", "py"]
    : ["python3", "python"];
  for (const cmd of candidates) {
    const probe = spawnSync(cmd, ["--version"], { stdio: "ignore" });
    if (probe.status === 0) return cmd;
  }
  return null;
}

function run(scriptName) {
  const python = findPython();
  if (!python) {
    process.stderr.write(
      "employed-mcp: no Python 3 interpreter found on PATH.\n" +
      "This package wraps a Python client (see the README) - install Python 3.8+ " +
      "from https://python.org and make sure `python3` (or `python` on Windows) " +
      "resolves, then try again.\n"
    );
    process.exit(1);
  }
  let scriptPath = path.join(__dirname, "..", "py", scriptName);
  if (!fs.existsSync(scriptPath)) {
    const monoPath = path.join(__dirname, "..", "..", "..", scriptName);
    if (fs.existsSync(monoPath)) {
      scriptPath = monoPath;
    } else {
      process.stderr.write(`employed-mcp: bundled script missing: ${scriptPath}\n` +
        "This is a packaging bug, not a config problem - please open an issue.\n");
      process.exit(1);
    }
  }
  const result = spawnSync(python, [scriptPath, ...process.argv.slice(2)], {
    stdio: "inherit",
    env: process.env,
  });
  process.exit(result.status === null ? 1 : result.status);
}

module.exports = { run };
