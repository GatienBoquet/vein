// A small MCP server for tests, over stdio or streamable HTTP. It wants the handshake in order.
//
//   node mcp.mjs LOG.jsonl            stdio; ends when its input does
//   node mcp.mjs LOG.jsonl PORT       http://127.0.0.1:PORT/mcp, with "Authorization: Bearer hunter2"
//
// Tools: add(a, b), slow() which takes a minute, broken() which reports an error, and env() which
// tells $GREETING. They come in two pages.
import http from "node:http"
import fs from "node:fs"
import { createInterface } from "node:readline"

const [logPath, port] = process.argv.slice(2)
const log = entry => fs.appendFileSync(logPath, JSON.stringify(entry) + "\n")
log({ started: process.pid })

const none = { type: "object", properties: {} }
const PAGES = [
  [
    { name: "add", description: "Add two numbers", inputSchema: { type: "object", properties: { a: { type: "number" }, b: { type: "number" } }, required: ["a", "b"] } },
    { name: "slow", description: "Take a minute", inputSchema: none },
  ],
  [
    { name: "broken", description: "Fail", inputSchema: none },
    { name: "env", description: "Tell the greeting", inputSchema: none },
  ],
]
const VERSIONS = ["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"]
const text = (t, isError = false) => ({ content: [{ type: "text", text: t }], isError })
const sleep = ms => new Promise(done => setTimeout(done, ms))

/** One client's handshake: "new", then "greeted", then "ready". */
class Peer {
  state = "new"

  /** The reply to a message, or null for a notification. */
  async take(m) {
    log({ got: m })
    if (m.jsonrpc !== "2.0") return this.fail(m, -32600, "jsonrpc has to be 2.0")
    if (m.method === undefined) return null
    if (m.id === undefined) {
      if (m.method === "notifications/initialized" && this.state === "greeted") this.state = "ready"
      return null
    }
    if (m.method === "ping") return this.reply(m, {})
    if (m.method === "initialize") {
      const p = m.params ?? {}
      if (typeof p.protocolVersion !== "string" || !p.clientInfo?.name || !p.clientInfo?.version || typeof p.capabilities !== "object") {
        return this.fail(m, -32602, "initialize needs protocolVersion, capabilities and clientInfo with name and version")
      }
      this.state = "greeted"
      return this.reply(m, {
        protocolVersion: VERSIONS.includes(p.protocolVersion) ? p.protocolVersion : "2025-06-18",
        capabilities: { tools: { listChanged: true } }, serverInfo: { name: "e2e", version: "1.0.0" },
      })
    }
    if (this.state !== "ready") return this.fail(m, -32002, "Received a request before initialization was complete")
    if (m.method === "tools/list") {
      const page = m.params?.cursor === "page-2" ? 1 : 0
      return this.reply(m, { tools: PAGES[page], ...(page === 0 ? { nextCursor: "page-2" } : {}) })
    }
    if (m.method === "tools/call") return this.call(m)
    return this.fail(m, -32601, `Method not found: ${m.method}`)
  }

  async call(m) {
    const args = m.params?.arguments ?? {}
    switch (m.params?.name) {
      case "add":
        if (typeof args.a !== "number" || typeof args.b !== "number") return this.fail(m, -32602, "a and b have to be numbers")
        return this.reply(m, text(`The sum is ${args.a + args.b}`))
      case "slow":
        await sleep(60000)
        return this.reply(m, text("finally"))
      case "broken": return this.reply(m, text("it broke on purpose", true))
      case "env": return this.reply(m, text(`greeting=${process.env.GREETING ?? "none"}`))
    }
    return this.fail(m, -32602, `Unknown tool: ${m.params?.name}`)
  }

  reply(m, result) { return { jsonrpc: "2.0", id: m.id, result } }
  fail(m, code, message) {
    log({ refused: message })
    return { jsonrpc: "2.0", id: m.id ?? null, error: { code, message } }
  }
}

/** Something a server may send at any time, which a client has to put up with. */
const chatter = { jsonrpc: "2.0", method: "notifications/message", params: { level: "info", data: "just talking" } }

function stdio() {
  const peer = new Peer()
  const send = m => process.stdout.write(JSON.stringify(m) + "\n")
  console.error("NOISE-ON-STDERR")
  const lines = createInterface({ input: process.stdin })
  lines.on("line", async line => {
    const m = JSON.parse(line)
    if (m.method === "tools/call") send(chatter)
    const out = await peer.take(m)
    if (out) send(out)
  })
  lines.on("close", () => {
    log({ ended: process.pid })
    process.exit(0)
  })
}

function streamable() {
  const peers = new Map()
  http.createServer(async (req, res) => {
    let raw = ""
    for await (const p of req.setEncoding("utf8")) raw += p
    const refuse = (status, why) => {
      log({ refused: why })
      res.writeHead(status, { "Content-Type": "text/plain" }).end(why)
    }
    if (req.url !== "/mcp") return refuse(404, "The endpoint is /mcp")
    if (req.headers.authorization !== "Bearer hunter2") return refuse(401, "The configured header is missing")
    const id = req.headers["mcp-session-id"]
    if (req.method === "DELETE") {
      log({ deleted: id })
      peers.delete(id)
      return res.writeHead(200).end()
    }
    if (req.method !== "POST") {
      // No stream of its own on offer: allowed, and not the client's fault.
      return res.writeHead(405, { Allow: "POST, DELETE" }).end()
    }
    const accept = req.headers.accept ?? ""
    if (!accept.includes("application/json") || !accept.includes("text/event-stream")) return refuse(406, "Accept has to list application/json and text/event-stream")
    const version = req.headers["mcp-protocol-version"]
    if (version !== undefined && !VERSIONS.includes(version)) return refuse(400, `Bad MCP-Protocol-Version: ${version}`)
    const m = JSON.parse(raw)
    let peer = peers.get(id)
    const head = { "Content-Type": "application/json" }
    if (m.method === "initialize") {
      peer = new Peer()
      head["Mcp-Session-Id"] = `s-${Date.now()}`
      peers.set(head["Mcp-Session-Id"], peer)
    } else if (id === undefined) return refuse(400, "Mcp-Session-Id is missing")
    else if (!peer) return refuse(404, "No such session")
    const out = peer.take(m)
    if (m.method === "tools/call") {
      res.writeHead(200, { ...head, "Content-Type": "text/event-stream" })
      res.write(`event: message\ndata: ${JSON.stringify(chatter)}\n\n`)
      return res.end(`event: message\ndata: ${JSON.stringify(await out)}\n\n`)
    }
    const reply = await out
    if (!reply) return res.writeHead(202).end()
    res.writeHead(200, head).end(JSON.stringify(reply))
  }).listen(Number(port), "127.0.0.1", () => console.log("ready"))
}

if (port) streamable()
else stdio()
