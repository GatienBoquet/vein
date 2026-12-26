// The same scripted model for every agent, in the three protocols they speak. The model id names
// the action; every tool result is checked here, and the answer is "PASS" only if all were right.
import http from "node:http"; import fs from "node:fs";
const LOG = process.env.LOG5, big = "src/big.py", body = "def hi():\n    return 'hi'\n".repeat(200);
const A = {
  script: [["bash", "python3 script.py", /total 499500/]], read: [["read", big, /def f1\b[\s\S]*def f130\b/]],
  write: [["write", null, /./]], edit: [["edit", null, /./]], search: [["bash", "grep -rn needle_here src", /src\/m\/file250\.py/]], none: [],
};
A.task = [A.search[0], A.read[0], A.edit[0], A.write[0], A.script[0]];
A.long = Array.from({length: 100}, (_, i) => i % 2 ? ["bash", `echo step ${i}`, new RegExp(`step ${i}\\b`)] : ["read", "src/m/file1.py", /line 1\b/]);
const OLD = "    return 777 * x", NEW = "    return 778 * x";
// [tool, arguments] of `act` with the names this agent offers.
function use(names, [what, arg], cwd) {
  const has = n => names.includes(n), abs = p => `${cwd}/${p}`;
  if (what === "bash") {
    if (arg.startsWith("grep") && has("grep_files")) return ["grep_files", {pattern: "needle_here", path: "src"}];
    if (has("exec_command")) return ["exec_command", {cmd: arg}];
    if (has("shell_command")) return ["shell_command", {command: arg}];
    if (has("shell")) return ["shell", {command: has("read_file") ? arg : ["bash", "-lc", arg]}];
    return [has("Bash") ? "Bash" : "bash", {command: arg, ...(has("Bash") || has("filePath") || has("view") || has("webfetch") ? {description: "run it"} : {})}];
  }
  if (what === "read") {
    if (has("Read")) return ["Read", {file_path: abs(arg)}];
    if (has("view")) return ["view", {file_path: arg, limit: 2000}];
    if (has("read_file")) return ["read_file", {path: arg}];
    if (has("webfetch")) return ["read", {filePath: abs(arg)}];
    if (has("read")) return ["read", {path: arg}];
    return use(names, ["bash", `cat ${arg}`], cwd);
  }
  if (what === "edit") {
    if (has("Edit")) return ["Edit", {file_path: abs(big), old_string: OLD, new_string: NEW}];
    if (has("view")) return ["edit", {file_path: big, old_string: OLD, new_string: NEW}];
    if (has("edit_file")) return ["edit_file", {path: big, old_string: OLD, new_string: NEW}];
    if (has("webfetch")) return ["edit", {filePath: abs(big), oldString: OLD, newString: NEW}];
    if (has("edit")) return ["edit", {path: big, edits: [{oldText: OLD, newText: NEW}]}];
    return patch(has, `*** Begin Patch\n*** Update File: ${big}\n@@ def f100(x):\n-${OLD}\n+${NEW}\n*** End Patch\n`);
  }
  if (has("Write")) return ["Write", {file_path: abs("new.py"), content: body}];
  if (has("view")) return ["write", {file_path: "new.py", content: body}];
  if (has("write_file")) return ["write_file", {path: "new.py", content: body}];
  if (has("webfetch")) return ["write", {filePath: abs("new.py"), content: body}];
  if (has("write")) return ["write", {path: "new.py", content: body}];
  return patch(has, `*** Begin Patch\n*** Add File: new.py\n${body.trimEnd().split("\n").map(l => "+" + l).join("\n")}\n*** End Patch\n`);
}
const patch = (has, p) => has("apply_patch") ? ["apply_patch", p] : ["exec_command", {cmd: `apply_patch <<'EOF'\n${p}EOF`}];
const text = c => typeof c === "string" ? c : Array.isArray(c) ? c.map(p => p.text ?? text(p.content)).join("") : c?.output ?? "";
const say = (s, type, o) => s.write(`${type ? `event: ${type}\n` : ""}data: ${JSON.stringify(type ? {type, ...o} : o)}\n\n`);
const bits = a => { const o = []; for (let i = 0; i < a.length; i += 60) o.push(a.slice(i, i + 60)); return o; };
const srv = http.createServer((q, s) => { let d = ""; q.on("data", c => d += c); q.on("end", () => {
  if (LOG) fs.appendFileSync(LOG, `${q.method} ${q.url} ${d.length}\n${process.env.FULL5 ? d + "\n" : ""}`);
  if (q.method !== "POST" || !/responses|completions|messages$|messages\?/.test(q.url)) { s.writeHead(q.url.includes("models") ? 200 : 404, {"content-type": "application/json"}); return s.end('{"data":[],"models":[]}'); }
  const b = JSON.parse(d), cwd = process.env.CWD5, kind = q.url.includes("responses") ? "R" : q.url.includes("messages") ? "M" : "C";
  let plan = A[b.model.split("act-")[1]] ?? []; const msgs = kind === "R" ? b.input : b.messages;
  const tools = (b.tools ?? []).flatMap(t => t.type === "namespace" ? [] : [t.name ?? t.function?.name ?? t.type]);
  const isAsk = m => m.role === "user" && !(Array.isArray(m.content) && m.content.some(c => c.type === "tool_result"));
  // Crush refuses to edit a file it has not read, so there a read comes first.
  if (b.model.endsWith("act-edit") && tools.includes("view")) plan = [A.read[0], ...plan];
  const last = msgs.findLastIndex(isAsk), after = msgs.slice(last + 1);
  const res = kind === "R" ? after.filter(m => /call_output$/.test(m.type)).map(m => text(m.output))
    : kind === "M" ? after.flatMap(m => Array.isArray(m.content) ? m.content.filter(c => c.type === "tool_result").map(c => text(c.content)) : [])
    : after.filter(m => m.role === "tool").map(m => text(m.content));
  const count = msgs.length;
  let call = null, answer = "Title";
  if (tools.length) {
    if (res.length < plan.length) call = use(tools, plan[res.length], cwd);
    else { const bad = plan.findIndex((p, i) => !p[2].test(res[i] ?? "")); answer = bad < 0 ? `PASS ${count}` : `FAIL ${bad}: ${(res[bad] ?? "").slice(0, 300)}`; }
  }
  const id = `call_${count}_${res.length}`, args = call && (typeof call[1] === "string" ? call[1] : JSON.stringify(call[1]));
  if (b.stream === false || (kind === "C" && !b.stream)) { s.writeHead(200, {"content-type": "application/json"}); return s.end(JSON.stringify(kind === "M" ? {id: "m", type: "message", role: "assistant", model: b.model, content: [{type: "text", text: answer}], stop_reason: "end_turn", usage: {input_tokens: 1, output_tokens: 1}} : {id: "c", object: "chat.completion", created: 1, model: b.model, choices: [{index: 0, message: {role: "assistant", content: answer}, finish_reason: "stop"}], usage: {prompt_tokens: 1, completion_tokens: 1, total_tokens: 2}})); }
  s.writeHead(200, {"content-type": "text/event-stream"});
  if (kind === "C") {
    const D = (delta, f = null) => say(s, "", {id: "c", object: "chat.completion.chunk", created: 1, model: b.model, choices: [{index: 0, delta, finish_reason: f}]});
    D({role: "assistant", content: ""});
    if (call) { D({tool_calls: [{index: 0, id, type: "function", function: {name: call[0], arguments: ""}}]}); for (const p of bits(args)) D({tool_calls: [{index: 0, function: {arguments: p}}]}); D({}, "tool_calls"); }
    else { D({content: answer}); D({}, "stop"); }
    say(s, "", {id: "c", object: "chat.completion.chunk", created: 1, model: b.model, choices: [], usage: {prompt_tokens: 100, completion_tokens: 20, total_tokens: 120}});
    return s.end("data: [DONE]\n\n");
  }
  if (kind === "M") {
    say(s, "message_start", {message: {id: `msg_${count}`, type: "message", role: "assistant", model: b.model, content: [], stop_reason: null, stop_sequence: null, usage: {input_tokens: 100, output_tokens: 1}}});
    say(s, "content_block_start", {index: 0, content_block: call ? {type: "tool_use", id: `toolu_${id}`, name: call[0], input: {}} : {type: "text", text: ""}});
    for (const p of call ? bits(args) : [answer]) say(s, "content_block_delta", {index: 0, delta: call ? {type: "input_json_delta", partial_json: p} : {type: "text_delta", text: p}});
    say(s, "content_block_stop", {index: 0});
    say(s, "message_delta", {delta: {stop_reason: call ? "tool_use" : "end_turn", stop_sequence: null}, usage: {output_tokens: 20}});
    say(s, "message_stop", {});
    return s.end();
  }
  const custom = call && typeof call[1] === "string";
  const item = !call ? {type: "message", id: `msg_${count}`, role: "assistant", status: "completed", content: [{type: "output_text", text: answer, annotations: []}]}
    : custom ? {type: "custom_tool_call", id: `ctc_${count}`, call_id: id, name: call[0], input: args, status: "completed"}
    : {type: "function_call", id: `fc_${count}`, call_id: id, name: call[0], arguments: args, status: "completed"};
  say(s, "response.created", {response: {id: `resp_${count}`, status: "in_progress", output: []}});
  say(s, "response.output_item.added", {output_index: 0, item: {...item, ...(call ? {arguments: "", input: custom ? "" : undefined} : {content: []})}});
  if (!call) say(s, "response.output_text.delta", {item_id: item.id, output_index: 0, content_index: 0, delta: answer});
  else for (const p of bits(args)) say(s, custom ? "response.custom_tool_call_input.delta" : "response.function_call_arguments.delta", {item_id: item.id, output_index: 0, delta: p});
  say(s, "response.output_item.done", {output_index: 0, item});
  say(s, "response.completed", {response: {id: `resp_${count}`, status: "completed", output: [item], usage: {input_tokens: 100, input_tokens_details: {cached_tokens: 0}, output_tokens: 20, output_tokens_details: {reasoning_tokens: 0}, total_tokens: 120}}});
  s.end();
}); });
srv.keepAliveTimeout = 60000; srv.listen(8096, "127.0.0.1", () => console.log("up"));
