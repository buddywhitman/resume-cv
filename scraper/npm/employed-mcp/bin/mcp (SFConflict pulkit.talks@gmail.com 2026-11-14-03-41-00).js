#!/usr/bin/env node
"use strict";
// When invoked with CLI subcommands or help flags, route to the CLI;
// otherwise run the stdio MCP server for JSON-RPC hosts.
const args = process.argv.slice(2);
const cliSubcommands = ["jobs", "count", "job", "companies", "company", "export", "signals", "meta", "login", "auth"];
const isHelp = args.includes("--help") || args.includes("-h");
const isCli = isHelp || args.some(a => cliSubcommands.includes(a)) || args.includes("--json") || args.includes("--api-key") || args.includes("--base");

if (isCli) {
  require("./_run").run("guaq_cli.py");
} else {
  require("./_run").run("guaq_mcp.py");
}
