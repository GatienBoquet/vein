// An MCP server over streamable HTTP. The path picks how it behaves; the port it got goes to stdout.
import { createServer } from "node:http";
import { answer, notes } from "./mcp_tools.mjs";

// Whoever started us is gone when this ends.
process.stdin.on("end", () => process.exit()).resume();

const sessions = new Map();
const waiting = new Map();
const parked = new Map();
let made = 0;
let asked = 0;

createServer(async (req, res) => {
  const mode = req.url.slice(1);
  let body = "";
  for await (const piece of req) body += piece;
  const end = (status, headers = {}, text = "") => res.writeHead(status, headers).end(text);
  if (mode === "mute") return;
  if (mode === "html") return end(200, { "content-type": "text/html" }, "<h1>hello</h1>");
  if (mode === "moved") return end(307, { location: "/json" });
  if (mode === "auth" && req.headers.authorization !== "Bearer secret") return end(401, {}, "who are you?");
  const session = req.headers["mcp-session-id"];
  if (req.method === "DELETE") {
    notes.push(`deleted ${session}`);
    sessions.delete(session);
    return end(200);
  }
  if (req.method === "GET") {
    const result = parked.get(req.headers["last-event-id"]);
    if (!result) return end(405);
    return end(200, { "content-type": "text/event-stream" }, `data: ${result}\n\n`);
  }
  const m = JSON.parse(body);
  const json = { "content-type": "application/json" };
  if (m.method === "initialize") {
    const id = `session-${++made}`;
    sessions.set(id, 0);
    const result = { protocolVersion: "2025-06-18", capabilities: { tools: {} } };
    return end(200, { ...json, "mcp-session-id": id }, JSON.stringify({ jsonrpc: "2.0", id: m.id, result }, null, 2));
  }
  if (!sessions.has(session)) return end(404, json, `{"jsonrpc":"2.0","id":null,"error":{"code":-32001,"message":"Session not found"}}`);
  if (req.headers["mcp-protocol-version"] !== "2025-06-18") return end(400, {}, "no version");
  if (!m.method) {
    waiting.get(m.id)?.(m.result ?? m.error.code);
    return end(202);
  }
  if (m.id === undefined) {
    notes.push(m.method === "notifications/cancelled" ? `cancelled ${m.params.requestId}` : m.method);
    return end(202);
  }
  // Each session of this one is good for the list and a single call.
  if (mode === "expire" && m.method === "tools/call") sessions.delete(session);
  if (mode === "json") {
    const a = await answer(m, () => "not on this path");
    return a && end(200, json, JSON.stringify({ jsonrpc: "2.0", id: m.id, ...a }));
  }
  res.writeHead(200, { "content-type": "text/event-stream; charset=utf-8" });
  if (mode === "resume" && m.method === "tools/call") {
    const key = `event-${m.id}`;
    res.end(`id: ${key}\nretry: 150\ndata:\n\n`);
    const a = await answer(m);
    if (m.params.name !== "refuses") parked.set(key, JSON.stringify({ jsonrpc: "2.0", id: m.id, ...a }));
    return;
  }
  if (mode === "cut" && m.method === "tools/call") return res.end(": nothing\n\n");
  const event = (e) => res.write(`event: message\r\ndata: ${JSON.stringify(e)}\r\n\r\n`);
  const ask = (method) => new Promise((resolve) => {
    const id = `s${++asked}`;
    waiting.set(id, resolve);
    event({ jsonrpc: "2.0", id, method });
  });
  event({ jsonrpc: "2.0", method: "notifications/progress", params: {} });
  const a = await answer(m, ask);
  if (a) event({ jsonrpc: "2.0", id: m.id, ...a });
  res.end();
}).listen(0, "127.0.0.1", function () { console.log(this.address().port); });
