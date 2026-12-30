// The tools of both test servers, and what they answer to every request that is not about the transport.
import { spawn } from "node:child_process";

const tool = (name, inputSchema = { type: "object" }) => ({ name, description: `Test tool ${name}`, inputSchema });

export const TOOLS = [
  tool("echo", { type: "object", properties: { text: { type: "string" } } }),
  tool("big"), tool("image"), tool("mixed"), tool("structured"), tool("fails"), tool("refuses"), tool("slow"),
  tool("env"), tool("child"), tool("noisy"), tool("asks"), tool("notes"), tool("die"), tool("die.later"),
  { name: "bare" },
];

export const notes = [];
const text = (t) => ({ content: [{ type: "text", text: t }] });

/// Answers `{ result }` or `{ error }`, or nothing when the request is never answered.
export async function answer(message, ask) {
  const { method, params = {} } = message;
  if (method === "tools/list") return { result: { tools: TOOLS } };
  if (method !== "tools/call") return { error: { code: -32601, message: `no method ${method}` } };
  const a = params.arguments ?? {};
  switch (params.name) {
    case "echo": return { result: text(a.text ?? "") };
    case "big": return { result: text("x".repeat(a.bytes)) };
    case "image": return { result: { content: [{ type: "image", mimeType: "image/png", data: "iVBORw0KGgo".padEnd(a.bytes ?? 16, "A") }] } };
    case "mixed": return { result: { content: [
      { type: "text", text: "one" },
      { type: "resource", resource: { uri: "file:///a.txt", mimeType: "text/plain", text: "two" } },
      { type: "resource_link", uri: "file:///b.txt", name: "b" },
      { type: "audio", mimeType: "audio/wav", data: "AAAA" },
    ] } };
    case "structured": return { result: { content: [], structuredContent: { answer: 42 } } };
    case "fails": return { result: { ...text("it went wrong"), isError: true } };
    case "refuses": return { error: { code: -32602, message: "bad arguments" } };
    case "slow": await new Promise((r) => setTimeout(r, a.ms)); return { result: text("slept") };
    case "env": return { result: text(`${process.env[a.name]} in ${process.cwd()}`) };
    case "child": return { result: text(String(spawn("sleep", ["300"], { stdio: "ignore" }).pid)) };
    case "noisy": process.stderr.write("n".repeat(1 << 20)); return { result: text("quiet again") };
    case "asks": return { result: text(JSON.stringify([await ask("ping"), await ask("roots/list")])) };
    case "notes": return { result: text(notes.join(",")) };
    case "die": process.stderr.write("fatal: out of cheese\n", () => process.exit(3)); return;
    case "die.later": setTimeout(() => process.exit(0), 50); return { result: text(String(process.pid)) };
    default: return { error: { code: -32602, message: `no tool ${params.name}` } };
  }
}
