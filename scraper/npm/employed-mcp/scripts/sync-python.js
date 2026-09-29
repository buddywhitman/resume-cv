#!/usr/bin/env node
"use strict";
// Copies the canonical Python source (scraper/guaq_*.py) into py/ before packing/
// publishing, so scraper/ stays the single source of truth and this package never
// carries a hand-edited fork of it. Runs on `npm pack`/`npm publish` (see
// package.json's prepack) and can be run by hand for local testing.
const fs = require("fs");
const path = require("path");

const SRC_DIR = path.join(__dirname, "..", "..", "..");   // scraper/
const DEST_DIR = path.join(__dirname, "..", "py");
const FILES = ["guaq_client.py", "guaq_cli.py", "guaq_mcp.py"];

fs.mkdirSync(DEST_DIR, { recursive: true });
for (const f of FILES) {
  const src = path.join(SRC_DIR, f);
  if (!fs.existsSync(src)) {
    console.error(`sync-python: missing source file ${src}`);
    process.exit(1);
  }
  fs.copyFileSync(src, path.join(DEST_DIR, f));
  console.log(`synced ${f}`);
}
