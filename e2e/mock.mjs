// A chat-completions server that is as picky as the pickiest real one, and answers from a script.
//
//   node mock.mjs PORT SCRIPT.json LOG.jsonl
//
// SCRIPT.json is read again for every request:
//   { "keywords": { "fix it": [STEP, ...] }, "ids": { "some-model": [STEP, ...] }, "models": ["a", ...] }
// The script whose keyword comes last in the last user message answers, one step per request; a
// script under the model's id comes first. Without a match the reply is "You said: ...".
//
// STEP, all fields optional:
//   text        what to say                      chunks, every  pieces to stream, and ms between them
//   calls       [{ name, args }] tools to call   finish         finish_reason, when not the usual one
//   delay       ms before the answer             status, message  fail with this HTTP status
//   wait        seconds for Retry-After, with status
//   drop        "before" | "during": hang up     streamError    report an error inside a 200 stream
//
// A model id with "ctxN" takes N tokens at most (four characters each) and refuses more as OpenAI
// does, or as llama.cpp does when the id also has "llama".
//
// A request to summarise the conversation gets a text with MARK in it, whatever the script says.
import http from "node:http"
import fs from "node:fs"

const [port, scriptPath, logPath] = process.argv.slice(2)
const KEY = "test-key"
const MARK = "KEPT-7431"
const EFFORTS = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]
const FIELDS = new Set(["model", "stream", "stream_options", "messages", "tools", "tool_choice", "parallel_tool_calls",
  "max_tokens", "max_completion_tokens", "temperature", "top_p", "stop", "seed", "user", "store", "metadata",
  "reasoning_effort", "prompt_cache_key", "prompt_cache_retention", "service_tier", "response_format", "verbosity"])
const TYPES = ["object", "array", "string", "number", "integer", "boolean", "null"]
const MAGIC = { "image/png": "89504e47", "image/jpeg": "ffd8ff", "image/gif": "47494638", "image/webp": "52494646" }

const log = entry => fs.appendFileSync(logPath, JSON.stringify({ at: Date.now(), ...entry }) + "\n")
const sleep = ms => new Promise(done => setTimeout(done, ms))
const isObject = x => x !== null && typeof x === "object" && !Array.isArray(x)

// --- validation: every function adds sentences to `bad`

function onlyKeys(bad, where, object, allowed) {
  for (const k of Object.keys(object)) if (!allowed.includes(k)) bad.push(`${where}: unknown field '${k}'`)
}

function checkText(bad, where, text) {
  if (typeof text !== "string") return bad.push(`${where}: expected a string`)
  if (!text.isWellFormed()) bad.push(`${where}: lone surrogate`)
}

function checkSchema(bad, where, s) {
  if (!isObject(s)) return bad.push(`${where}: a schema has to be an object`)
  const types = s.type === undefined ? [] : [s.type].flat()
  for (const t of types) if (!TYPES.includes(t)) bad.push(`${where}: '${t}' is not a type`)
  if (types.includes("array") && s.items === undefined) bad.push(`${where}: array schema missing items`)
  if (s.items !== undefined) checkSchema(bad, `${where}.items`, s.items)
  if (s.properties !== undefined) {
    if (!isObject(s.properties)) return bad.push(`${where}.properties: expected an object`)
    for (const [k, v] of Object.entries(s.properties)) checkSchema(bad, `${where}.${k}`, v)
  }
  if (s.required !== undefined) {
    if (!Array.isArray(s.required)) return bad.push(`${where}.required: expected an array`)
    for (const k of s.required) if (!s.properties || !(k in s.properties)) bad.push(`${where}: '${k}' is required but not described`)
  }
}

function checkTools(bad, tools) {
  if (!Array.isArray(tools) || tools.length === 0) return bad.push("tools: expected a non-empty array")
  const seen = new Set()
  tools.forEach((t, i) => {
    const where = `tools[${i}]`
    if (!isObject(t) || t.type !== "function" || !isObject(t.function)) return bad.push(`${where}: not a function tool`)
    onlyKeys(bad, where, t, ["type", "function"])
    const f = t.function
    onlyKeys(bad, `${where}.function`, f, ["name", "description", "parameters", "strict"])
    if (!/^[a-zA-Z0-9_-]{1,64}$/.test(f.name ?? "")) bad.push(`${where}: bad name '${f.name}'`)
    if (seen.has(f.name)) bad.push(`${where}: the name '${f.name}' is used twice`)
    seen.add(f.name)
    if (f.description !== undefined) checkText(bad, `${where}.description`, f.description)
    if (f.parameters !== undefined) {
      if (f.parameters?.type !== "object") bad.push(`${where}.parameters: type has to be 'object'`)
      checkSchema(bad, `${where}.parameters`, f.parameters)
    }
  })
}

function checkContent(bad, where, content, images) {
  if (typeof content === "string") return checkText(bad, where, content)
  if (!Array.isArray(content) || content.length === 0) return bad.push(`${where}: expected a string or a non-empty array`)
  content.forEach((p, i) => {
    const at = `${where}[${i}]`
    if (p?.type === "text") {
      onlyKeys(bad, at, p, ["type", "text"])
      checkText(bad, at, p.text)
      if (p.text === "") bad.push(`${at}: empty text part`)
    } else if (p?.type === "image_url" && images) {
      onlyKeys(bad, at, p, ["type", "image_url"])
      if (!isObject(p.image_url)) return bad.push(`${at}: image_url has to be an object`)
      onlyKeys(bad, at, p.image_url, ["url", "detail"])
      const m = /^data:(image\/[a-z]+);base64,([A-Za-z0-9+/]+={0,2})$/.exec(p.image_url.url ?? "")
      if (!m || m[2].length % 4 !== 0) return bad.push(`${at}: not a base64 data URI`)
      if (!MAGIC[m[1]]) return bad.push(`${at}: unsupported image type ${m[1]}`)
      if (!Buffer.from(m[2], "base64").toString("hex").startsWith(MAGIC[m[1]])) bad.push(`${at}: the data is not ${m[1]}`)
    } else bad.push(`${at}: part type '${p?.type}' is not allowed here`)
  })
}

function checkMessages(bad, messages) {
  if (!Array.isArray(messages) || messages.length === 0) return bad.push("messages: expected a non-empty array")
  const ids = new Set()
  let open = [] // calls still waiting for their result
  messages.forEach((m, i) => {
    const where = `messages[${i}]`
    if (!isObject(m)) return bad.push(`${where}: expected an object`)
    if (m.role !== "tool" && open.length > 0) {
      bad.push(`${where}: tool calls without a result directly after them: ${open.join(", ")}`)
      open = []
    }
    switch (m.role) {
      case "system": case "developer":
        onlyKeys(bad, where, m, ["role", "content"])
        if (i > 0) bad.push(`${where}: a ${m.role} message is only allowed first`)
        checkContent(bad, where, m.content, false)
        break
      case "user":
        onlyKeys(bad, where, m, ["role", "content"])
        checkContent(bad, where, m.content, true)
        if (m.content === "") bad.push(`${where}: empty user message`)
        break
      case "assistant": {
        onlyKeys(bad, where, m, ["role", "content", "tool_calls"])
        if (messages[i - 1]?.role === "system" || i === 0) bad.push(`${where}: the conversation has to start with a user message`)
        const calls = m.tool_calls
        if (m.content !== null && m.content !== undefined) checkContent(bad, where, m.content, false)
        if (calls === undefined) {
          if (!m.content) bad.push(`${where}: neither content nor tool calls`)
          break
        }
        if (!Array.isArray(calls) || calls.length === 0) { bad.push(`${where}.tool_calls: expected a non-empty array`); break }
        for (const c of calls) {
          onlyKeys(bad, `${where}.tool_calls`, c, ["id", "type", "function"])
          if (c.type !== "function" || !isObject(c.function)) { bad.push(`${where}: not a function call`); continue }
          onlyKeys(bad, `${where}.tool_calls.function`, c.function, ["name", "arguments"])
          if (typeof c.id !== "string" || c.id === "") bad.push(`${where}: a call without an id`)
          if (ids.has(c.id)) bad.push(`${where}: the call id ${c.id} is used twice`)
          ids.add(c.id)
          open.push(c.id)
          if (!/^[a-zA-Z0-9_-]{1,64}$/.test(c.function.name ?? "")) bad.push(`${where}: bad function name '${c.function.name}'`)
          try {
            if (!isObject(JSON.parse(c.function.arguments))) throw 0
          } catch { bad.push(`${where}: the arguments of ${c.id} are not a JSON object`) }
        }
        break
      }
      case "tool":
        onlyKeys(bad, where, m, ["role", "tool_call_id", "content"])
        if (!open.includes(m.tool_call_id)) bad.push(`${where}: a result for '${m.tool_call_id}', which no call just before asked for`)
        open = open.filter(id => id !== m.tool_call_id)
        checkContent(bad, where, m.content, false)
        break
      default:
        bad.push(`${where}: unknown role '${m.role}'`)
    }
  })
  if (open.length > 0) bad.push(`messages: tool calls without a result: ${open.join(", ")}`)
  if (!["user", "tool"].includes(messages.at(-1)?.role)) bad.push("messages: the last one has to come from the user or a tool")
}

function check(req, body) {
  const bad = []
  if (!/^application\/json\b/.test(req.headers["content-type"] ?? "")) bad.push("Content-Type is not application/json")
  if (!isObject(body)) return ["the body is not a JSON object"]
  for (const k of Object.keys(body)) if (!FIELDS.has(k)) bad.push(`unknown parameter '${k}'`)
  if (typeof body.model !== "string" || body.model === "") bad.push("model: required")
  if (body.stream !== undefined && typeof body.stream !== "boolean") bad.push("stream: expected a boolean")
  if (body.stream_options !== undefined) {
    if (!body.stream) bad.push("stream_options: only allowed when stream is true")
    onlyKeys(bad, "stream_options", body.stream_options ?? {}, ["include_usage"])
  }
  if (body.max_tokens !== undefined && body.max_completion_tokens !== undefined) bad.push("both max_tokens and max_completion_tokens")
  for (const k of ["max_tokens", "max_completion_tokens"]) {
    if (body[k] !== undefined && !(Number.isInteger(body[k]) && body[k] > 0)) bad.push(`${k}: expected a positive integer`)
  }
  if (body.reasoning_effort !== undefined && !EFFORTS.includes(body.reasoning_effort)) bad.push(`reasoning_effort: '${body.reasoning_effort}' is not supported`)
  if (body.tools !== undefined) checkTools(bad, body.tools)
  else if (body.tool_choice !== undefined || body.parallel_tool_calls !== undefined) bad.push("tool_choice: only allowed with tools")
  checkMessages(bad, body.messages)
  return bad
}

// --- what a request holds

const textOf = m => typeof m?.content === "string" ? m.content
  : Array.isArray(m?.content) ? m.content.map(p => p.text ?? "").join("\n") : ""
const hasImage = m => Array.isArray(m?.content) && m.content.some(p => p.type === "image_url")

function tokens(body) {
  let chars = body.tools ? JSON.stringify(body.tools).length : 0
  for (const m of body.messages) {
    chars += textOf(m).length + (hasImage(m) ? 4000 : 0) + 16
    for (const c of m.tool_calls ?? []) chars += c.function.name.length + c.function.arguments.length
  }
  return Math.ceil(chars / 4)
}

const ABOUT = /summar|hand-?over|transcript|condens/i
let usual = null // the system prompt of the first request

/** Whether this asks for a summary, by any name. No test uses these words in a prompt of its own. */
function wantsSummary(body) {
  const system = body.messages[0].role === "user" ? "" : textOf(body.messages[0])
  usual ??= system
  const last = body.messages.at(-1)
  if (last.role !== "user") return false
  if ((system !== usual || !body.tools) && ABOUT.test(system)) return true
  const text = textOf(last)
  // A conversation that was summarised carries the last summary, with a word about what it is.
  return ABOUT.test(text) && !(text.includes(MARK) && text.length < 2500 && body.tools)
}

// --- answers

const at = new Map() // how far each script is
let current = null

function nextStep(body) {
  const script = JSON.parse(fs.readFileSync(scriptPath, "utf8"))
  const user = body.messages.findLast(m => m.role === "user")
  const text = textOf(user)
  let name = null
  if (script.ids?.[body.model]) name = body.model
  else {
    let best = -1
    for (const k of Object.keys(script.keywords ?? {})) {
      const i = text.lastIndexOf(k)
      if (i > best) { best = i; name = k }
    }
    // Pictures and summaries put user messages of their own into a running task.
    const inside = body.messages.at(-1).role === "tool" || text.includes(MARK) || hasImage(user)
    if (name === null && inside) name = current
  }
  if (name === null) return { text: `You said: ${text}` }
  current = name
  const steps = script.ids?.[name] ?? script.keywords[name] ?? []
  let i = at.get(name) ?? 0
  if (i >= steps.length && body.messages.at(-1).role === "user") i = 0
  at.set(name, i + 1)
  return steps[i] ?? { text: "There is nothing more in the script." }
}

let made = 0

async function answer(res, body, step, used) {
  const id = `chatcmpl-${++made}`
  const event = (choices, more = {}) => `data: ${JSON.stringify({ id, object: "chat.completion.chunk", created: 1, model: body.model, choices, ...more })}\n\n`
  const delta = (d, finish = null) => event([{ index: 0, delta: d, finish_reason: finish }])
  // Every event is cut in the middle, so that a character can end up in two packets.
  const send = async s => {
    const b = Buffer.from(s)
    res.write(b.subarray(0, b.length >> 1))
    await sleep(1)
    res.write(b.subarray(b.length >> 1))
  }
  const calls = (step.calls ?? []).map((c, i) => ({ id: `call_${made}_${i}`, name: c.name, args: typeof c.args === "string" ? c.args : JSON.stringify(c.args) }))
  const finish = step.finish ?? (calls.length > 0 ? "tool_calls" : "stop")
  const text = step.text ?? ""
  const chunks = step.chunks ?? (text ? [text.slice(0, text.length >> 1), text.slice(text.length >> 1)].filter(Boolean) : [])
  const said = chunks.join("")
  const usage = { prompt_tokens: used, completion_tokens: Math.ceil(said.length / 4) + 8, total_tokens: 0 }
  usage.total_tokens = usage.prompt_tokens + usage.completion_tokens
  if (!body.stream) {
    const message = { role: "assistant", content: said || null }
    if (calls.length > 0) message.tool_calls = calls.map(c => ({ id: c.id, type: "function", function: { name: c.name, arguments: c.args } }))
    res.writeHead(200, { "Content-Type": "application/json" })
    return res.end(JSON.stringify({ id, object: "chat.completion", created: 1, model: body.model, choices: [{ index: 0, message, finish_reason: finish }], usage }))
  }
  res.writeHead(200, { "Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-cache" })
  res.write(": a comment, which is allowed\n\n")
  await send(delta({ role: "assistant", content: "" }))
  for (const c of chunks) {
    if (res.destroyed) return
    await send(delta({ content: c }))
    if (step.every) await sleep(step.every)
  }
  if (step.drop === "during") return res.destroy()
  if (step.streamError) return res.end(`data: ${JSON.stringify({ error: { message: step.streamError, type: "server_error" } })}\n\n`)
  for (let i = 0; i < calls.length; i++) {
    const c = calls[i], half = c.args.length >> 1
    await send(delta({ tool_calls: [{ index: i, id: c.id, type: "function", function: { name: c.name, arguments: "" } }] }))
    await send(delta({ tool_calls: [{ index: i, function: { arguments: c.args.slice(0, half) } }] }))
    await send(delta({ tool_calls: [{ index: i, function: { arguments: c.args.slice(half) } }] }))
  }
  await send(delta({}, finish))
  if (body.stream_options?.include_usage) await send(event([], { usage }))
  res.end("data: [DONE]\n\n")
}

function refuse(res, status, message, more = {}) {
  res.writeHead(status, { "Content-Type": "application/json" })
  res.end(JSON.stringify({ error: { message, type: "invalid_request_error", param: null, code: null, ...more } }))
}

let count = 0

async function serve(req, res) {
  const parts = []
  for await (const p of req) parts.push(p)
  const n = ++count
  const path = req.url
  if (req.headers.authorization !== `Bearer ${KEY}`) {
    log({ n, event: "request", path, kind: "refused", bad: [`wrong key: ${req.headers.authorization}`] })
    return refuse(res, 401, "Incorrect API key provided.", { code: "invalid_api_key" })
  }
  if (req.method === "GET" && path.endsWith("/v1/models")) {
    log({ n, event: "request", path, kind: "models", bad: [] })
    const { models = ["alpha", "beta"] } = JSON.parse(fs.readFileSync(scriptPath, "utf8"))
    res.writeHead(200, { "Content-Type": "application/json" })
    return res.end(JSON.stringify({ object: "list", data: models.map(id => ({ id, object: "model", created: 1, owned_by: "mock" })) }))
  }
  if (req.method !== "POST" || !path.endsWith("/v1/chat/completions")) {
    log({ n, event: "request", path, kind: "refused", bad: [`no such endpoint: ${req.method} ${path}`] })
    return refuse(res, 404, `Invalid URL (${req.method} ${path})`)
  }
  let body
  try {
    body = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(Buffer.concat(parts)))
  } catch (e) {
    log({ n, event: "request", path, kind: "refused", bad: [`not JSON in UTF-8: ${e.message}`] })
    return refuse(res, 400, "We could not parse the JSON body of your request.")
  }
  const bad = check(req, body)
  if (bad.length > 0) {
    log({ n, event: "request", path, kind: "refused", bad, body })
    return refuse(res, 400, `Invalid request: ${bad.join("; ")}`)
  }
  const used = tokens(body)
  const limit = Number(/ctx(\d+)/.exec(body.model)?.[1] ?? Infinity)
  const summary = wantsSummary(body)
  const over = used > limit
  log({ n, event: "request", path, kind: over ? "overflow" : summary ? "summary" : "chat", bad, tokens: used, body })
  res.on("close", () => log({ n, event: "end", complete: res.writableFinished }))
  if (over && body.model.includes("llama")) return refuse(res, 400, `the request exceeds the available context size (${limit} tokens), try increasing it`, { type: "exceed_context_size_error", code: 400 })
  if (over) return refuse(res, 400, `This model's maximum context length is ${limit} tokens. However, your messages resulted in ${used} tokens. Please reduce the length of the messages.`, { param: "messages", code: "context_length_exceeded" })
  if (summary) return answer(res, body, { text: `${MARK}: the user had some files read; the port number is 4242.` }, used)
  const step = nextStep(body)
  if (step.delay) await sleep(step.delay)
  if (step.drop === "before") return req.socket.destroy()
  if (step.wait) res.setHeader("Retry-After", step.wait)
  if (step.status) return refuse(res, step.status, step.message ?? "The mock was told to fail.", { type: "server_error" })
  await answer(res, body, step, used)
}

http.createServer((req, res) => {
  serve(req, res).catch(e => {
    log({ event: "crash", error: String(e.stack) })
    res.destroy()
  })
}).listen(Number(port), "127.0.0.1", () => console.log("ready"))
