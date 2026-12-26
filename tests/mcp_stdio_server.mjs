// An MCP server on stdio with bad manners. The first argument picks them.
import { createInterface } from "node:readline";
import { answer, notes, TOOLS } from "./mcp_tools.mjs";

const mode = process.argv[2] ?? "good";
const say = (m) => process.stdout.write(JSON.stringify(m) + "\n");

if (mode === "dead") {
  process.stderr.write("no config found\nplease run setup\n");
  process.exit(7);
}
if (mode === "stubborn") {
  process.on("SIGTERM", () => {});
  setInterval(() => {}, 1000);
}
if (mode === "flood") setInterval(() => process.stdout.write("y".repeat(1 << 20)), 1);
if (mode === "junk") process.stdout.write("Welcome to the server!\n\n[1,2\n{\"hello\":true}\n");

const waiting = new Map();
let asked = 0;
const ask = (method) => new Promise((resolve) => {
  const id = `s${++asked}`;
  waiting.set(id, resolve);
  say({ jsonrpc: "2.0", id, method });
});

createInterface({ input: process.stdin }).on("line", async (line) => {
  const m = JSON.parse(line);
  if (mode === "mute") return;
  if (!m.method) return waiting.get(m.id)?.(m.result ?? m.error.code);
  if (m.id === undefined) return void notes.push(m.method === "notifications/cancelled" ? `cancelled ${m.params.requestId}` : m.method);
  if (m.method === "initialize") {
    const protocolVersion = { old: "2024-11-05", alien: "1999-01-01" }[mode] ?? m.params.protocolVersion;
    say({ jsonrpc: "2.0", method: "notifications/message", params: { level: "info", data: "hi" } });
    return say({ jsonrpc: "2.0", id: m.id, result: { protocolVersion, capabilities: mode === "toolless" ? {} : { tools: {} }, serverInfo: { name: "test", version: "1" } } });
  }
  if (mode === "paged" && m.method === "tools/list") {
    const at = Number(m.params.cursor ?? 0);
    const nextCursor = at + 5 < TOOLS.length ? String(at + 5) : undefined;
    return say({ jsonrpc: "2.0", id: m.id, result: { tools: TOOLS.slice(at, at + 5), nextCursor } });
  }
  if (mode === "deaf" && m.method === "tools/call") return process.stdin.pause();
  const a = await answer(m, ask);
  if (a) say({ jsonrpc: "2.0", id: m.id, ...a });
});
