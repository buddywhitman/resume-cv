#!/usr/bin/env node
"use strict";
// Proves the package actually runs end to end, not just that it packs cleanly — a
// wrapper this thin has almost no logic of its own, so the one thing worth automating
// is "does invoking it do the right thing," not unit-testing _run.js's thirty lines.
const { spawnSync } = require("child_process");
const path = require("path");

const BIN = path.join(__dirname, "..", "bin");
let failures = 0;

function check(label, fn) {
  try {
    fn();
    console.log(`PASS  ${label}`);
  } catch (e) {
    failures++;
    console.log(`FAIL  ${label}: ${e.message}`);
  }
}

check("CLI --help exits 0 and lists subcommands", () => {
  const r = spawnSync("node", [path.join(BIN, "cli.js"), "--help"], { encoding: "utf8" });
  if (r.status !== 0) throw new Error(`exit ${r.status}`);
  if (!r.stdout.includes("jobs") || !r.stdout.includes("export")) {
    throw new Error("subcommand list missing from --help output");
  }
});

check("MCP server answers a real initialize call over stdio", () => {
  const req = JSON.stringify({ jsonrpc: "2.0", id: 1, method: "initialize", params: {} });
  const r = spawnSync("node", [path.join(BIN, "mcp.js")], { input: req + "\n", encoding: "utf8" });
  if (r.status !== 0) throw new Error(`exit ${r.status}`);
  const reply = JSON.parse(r.stdout.trim().split("\n")[0]);
  if (reply.id !== 1 || !reply.result || !reply.result.serverInfo) {
    throw new Error(`unexpected reply: ${r.stdout}`);
  }
});

check("MCP server exits cleanly on immediate EOF (no hang)", () => {
  const r = spawnSync("node", [path.join(BIN, "mcp.js")], { input: "", encoding: "utf8", timeout: 5000 });
  if (r.status !== 0) throw new Error(`exit ${r.status} (signal ${r.signal})`);
});

if (failures) {
  console.error(`\n${failures} check(s) failed.`);
  process.exit(1);
}
console.log("\nAll checks passed.");
