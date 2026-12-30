# The Vein manual

Everything beyond the [README](../README.md). `vein --help` lists every option.

## With an API key

```sh
export OPENAI_API_KEY=...
vein --list-models                   # tests the address and the key
vein                                 # chat; asks for a model the first time
vein -p --model MODEL "fix the failing test"     # one answer, then exit
```

Use `@FILE` on the command line to attach an ordinary file up to 256 MiB. Pictures are limited to 15 MiB. Pipes and devices cannot be attached this way.

For another server that speaks OpenAI's API, a local one included, name it:

```sh
export OPENAI_BASE_URL=http://localhost:11434/v1
```

If a Responses reply hits its output limit, Vein keeps the text and skips tool calls from that incomplete reply.

OpenAI itself is asked through its Responses API, every other server through Chat Completions. If one refuses `stream_options` or `max_completion_tokens`, add `--legacy`.

## With a ChatGPT plan

```sh
vein --login                       # opens the browser; add --paste if it is on another machine
vein --chatgpt                     # chat, or add -p for one answer
vein --logout
```

Run `--login` and `--logout` separately. Combining them leaves your sign-in unchanged and reports an error.

To use the plan without `--chatgpt`, turn it on in `/settings`; `--api` then goes back to the key for one run.

This uses OpenAI's [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source) for open-source tools and personal projects that run locally. A paid or hosted app needs OpenAI's approval first. Usage counts against your plan: see <https://chatgpt.com/settings/usage>.

The sign-in is kept in `~/.vein/chatgpt.json`, readable only by you. Treat it like a password. Commands the agent runs have your rights, so they can read it too. If signing in again keeps failing, delete that file to register afresh.

The plan keeps its own sessions, so `--continue` does not carry over from API-key chats. `--max-tokens`, `--legacy` and `--base-url` don't apply to it.

Vein names each conversation to OpenAI (`session-id`), so that all its calls reach the machine that has the earlier ones in its cache, where they cost a tenth or less. `/session` shows how much came from there, and `--mode json` reports it as `cached`.


## Searching the web

On a ChatGPT plan the model can search the web, on OpenAI's side, and links its sources. `--no-web` or `/settings` turns that off.

## Codemode

For a step that takes many calls, the model can write a script instead of making them one by one: it reads 200 files, keeps three lines, and only those come back. You see the script, and a line for each command and change it makes; Ctrl-O shows them in full.

```js
// Which files still use the old name?
const { output } = await tools.bash("git ls-files 'src/*.ts'");
const files = await Promise.all(output.trim().split("\n").map(async path => ({ path, text: await tools.read({ path }) })));
return files.filter(f => f.text.includes("oldName")).map(f => f.path);
```

- `tools.read({ path })` gives the whole file, `tools.bash({ command })` gives `{ output, exit_code }`, `tools.edit` and `tools.write` throw when they fail, and MCP tools are there under their names. Up to 16 commands and MCP calls run side by side.
- `console.log` and `return` print; more than 24 KB loses its middle. `image(await tools.read({ path: "shot.png" }))` shows the model a picture. `store(key, value)` and `load(key)` keep JSON values between scripts until Vein closes.
- A script has no files, network, programs, environment or timers of its own. That is not a check while it runs: the package it runs in is compiled without any of those rights.
- **Every call a script makes asks like any other**, or goes to the reviewer. With `ask`, that can mean many questions for one script; `a` answers the rest.
- A script that computes for a minute without a call is stopped, and so is one that needs more than 256 MB. Esc stops it at any time, with the commands it started. What it did before that stays done.

`--no-codemode`, or `"codemode": false` in `settings.json`, takes it away.

## Subagents

For a search whose reading would fill the conversation, or for parts of a job that don't depend on each other, the model can start subagents: copies of itself with the same tools and an empty conversation. Up to eight work at the same time, and only their final reports come back. Reports longer than 2,000 lines or 50 KiB include a note showing how much was kept.

- Each has a line with what it does right now, its calls and the tokens it took that were not in the cache. Ctrl-O shows its task, every call and its report. Esc stops all of them.
- Their calls ask like any other, one question at a time, or go to the reviewer, who is told what you asked for and not what the agent told the subagent.
- They can't start others, and what they did is not saved with the session, only their reports.
- They cost tokens: each reads what it needs for itself. You can ask for them ("look at the four services with a subagent each") or tell the model not to use any.

`"agent_model"` in `settings.json` gives them another model than the one in use. `--no-agents`, or `"agents": false`, takes them away.

## Extensions

A `.js` file in `~/.vein/extensions` adds tools, commands and hooks. It needs no Node and no build step. Three to start from are in [`examples/extensions`](../examples/extensions). `/extensions` lists what is loaded, `/reload` loads the files again after a change, and `--no-extensions` loads none.

```js
// A tool for the model. `parameters` is a JSON schema, or for short names with a description or a schema; `?` makes one optional.
vein.tool({
  name: "word_count",
  description: "Counts the words of a file",
  parameters: { path: "The file", "least?": { type: "number" } },
  async run({ path, least = 1 }) {
    const text = await tools.read({ path });
    return text.split(/\s+/).filter(w => w.length >= least).length;
  },
});

// A command for you: /review src. What it returns is shown; { prompt } goes to the model instead.
vein.command({ name: "review", description: "review a folder", run: text => ({ prompt: `Review the code in ${text || "."}.` }) });

// Before a call: { block: "why" } stops it, changed `args` are what runs.
vein.on("call", ({ tool, args }) => { if (args.path?.endsWith(".env")) return { block: "Secrets stay closed." } });
// After a call: a text you return takes the place of the result.
vein.on("result", ({ tool, args, text, error }) => {});
// Your message is about to go out: a text you return is added below it.
vein.on("prompt", async ({ text }) => "Branch: " + (await tools.bash("git branch --show-current")).output.trim());
// The agent is done; `text` is its last answer.
vein.on("done", async ({ text }) => {});
```

- `tools.read`, `tools.bash`, `tools.edit` and `tools.write` work as in codemode. `console.log` shows you a line. `store(key, value)` and `load(key)` keep JSON values in `NAME.json` beside the file, for the next start too; variables last until Vein closes or you reload.
- Extensions run on the engine of codemode with the same limits: no files, network, programs, `import` or timers but through the tools.
- **Their calls ask like the model's.** `"trust_extensions": true` in `settings.json` lets those of your own extensions run without a question.
- The hooks see the calls of scripts and subagents too, but not those that extensions make. When a `call` hook fails, the call does not run; when another hook fails, you get a note.
- A subagent has the extensions too, with variables of its own; what `store` keeps is the same for all. When two of them change one value at the same moment, the last one counts.
- A project can bring extensions in `.vein/extensions`. They are loaded once you say that you trust the folder, always ask, and keep their values only until Vein closes.
- Names of Vein's own tools and commands can't be taken. A command of an extension that you send while the agent works runs once it is done.

## The screen

| Key | Does |
|---|---|
| Enter | sends; while the agent works, it reads the message at its next step |
| Ctrl-Q, Alt-Enter | sends once the agent is done |
| Ctrl-J, or `\` then Enter | new line; Shift-Enter too, in terminals that tell it from Enter |
| Esc | stops the agent and what it started, or closes a menu |
| Ctrl-C | stops the agent, or clears the input; twice to leave |
| Up, Down | move in the input, then through earlier prompts |
| Ctrl-A, Ctrl-E, Ctrl-Left, Ctrl-Right | to the start or end of the line, a word back or on; also Alt-B, Alt-F, Ctrl-Home and Ctrl-End |
| Ctrl-W, Alt-D, Ctrl-U, Ctrl-K, then Ctrl-Y | cut a word back or on, or to the start or end of the line, and put it back |
| Ctrl-Z | undoes the last change |
| `@`, Tab | find a file |
| Alt-V, Ctrl-V | attach the picture on the clipboard. On Linux, Vein tries other offered formats if the first fails. Backspace in an empty input removes the picture. |
| Ctrl-L, Shift-Tab | the model; how hard it thinks |
| Ctrl-O | long output, prompts and summaries in full |
| Page Up, Page Down, wheel | scroll |

Windows Terminal keeps Alt-Enter and Ctrl-V for itself, hence Ctrl-Q and Alt-V. Drag over text with the mouse to copy it; at the top or bottom edge the view moves on. Shift gives the mouse back to the terminal. The path of a picture (PNG, JPEG, GIF or WebP), pasted or dropped, attaches the picture. On Linux, when the clipboard offers a list of file URLs, Vein picks the first picture path and skips comments and other file types.

`!command` runs a command and shows it to the model; `!!command` keeps it from the model.

| Command | Does |
|---|---|
| `/model`, `/thinking` | choose; what you choose is kept |
| `/compact` | summarises the conversation; words after it say what to keep in mind |
| `/new`, `/resume`, `/name` | sessions |
| `/session`, `/export`, `/copy` (`/copy all` for the whole conversation) | facts about the session; write it as HTML or `.md`; copy the last answer |
| `/settings`, `/mcp`, `/help` | defaults; MCP servers; keys |
| `/extensions`, `/reload` | what extensions add; load them again after a change |
| `/permissions` | who decides about commands: you, a second model, or nobody |
| `/auto` | stops or starts asking before commands |
| `/quit` | leaves |

Commands, MCP tools, and changes outside the working folder, through a link or to hidden files and folders such as `.git` ask first: `y` once, `a` for the rest of this run, `n` no. `--auto` or `/auto` turns that off. **`-p` and `--plain` never ask**, and run everything unless review is on. 

**`/permissions review`** (or `--permission review`) puts a second model in between: it reads each of those calls next to what you asked for, lets ordinary work run, and leaves the rest to you with its reason. On a ChatGPT plan that is GPT-6 Luna, elsewhere the model in use; `"reviewer"` in `settings.json` names another. Commands that plainly only look, such as `ls` or `grep`, skip it. It never forbids, and an answer that is unclear, late or missing counts as a doubt. With `-p` and `--plain`, where nobody can be asked, a doubt means the call is not run. It does not see what is inside a script that a command starts, and it can be wrong.

All of this is a check on the agent, not a sandbox: a command you allow has all your rights. Reading never asks, wherever the file is. Commands and MCP servers inherit your environment, `OPENAI_API_KEY` included.

`--plain` is a simpler chat, line by line. `--mode json` prints one event per line.


## Its files

They are in `~/.vein`, or the folder in `VEIN_DIR`.

- `settings.json`: `model`, `base_url`, `chatgpt`, `thinking`, `window` (tokens the model takes, when the server doesn't say), `auto_compact`, `web_search`, `codemode`, `agents`, `agent_model`, `trust_extensions`, `permission` (`ask`, `review` or `auto`) and `reviewer`. Options come first, then the environment, then this file.
- `AGENTS.md`, or else `CLAUDE.md`: instructions for every project. When you work inside the configuration folder, Vein includes those instructions only once. Those of the project and the folders above it are read too, without asking; `--no-context-files` leaves all of them out.
- `skills/NAME/SKILL.md`: skills in the [Agent Skills](https://agentskills.io) format, also read from `~/.agents/skills`. The model reads one when it needs it, or you call it with `/skill:NAME`.
- `prompts/NAME.md`: prompt templates, called with `/NAME arguments`. `$1`, `$2` and `$@` stand for the arguments.
- `extensions/NAME.js`: extensions, and `NAME.json` beside one that keeps values.
- `mcp.json`: MCP servers, over stdio or HTTP.
- `sessions/`, with a folder of its own for the ChatGPT plan (`chatgpt/`) and for OpenAI with a key (`openai/`): one JSONL file per session, by folder. `-c` carries on the latest, `--resume` lists them.

```json
{ "mcpServers": {
  "files": { "command": "npx", "args": ["-y", "some-mcp-server"] },
  "tickets": { "url": "https://example.com/mcp", "headers": { "Authorization": "Bearer ${MY_TOKEN}" } }
} }
```

A project can bring its own `.vein/skills`, `.agents/skills`, `.vein/prompts` and `.vein/mcp.json`. Vein asks once per project whether to load them and keeps the answer in `trust.json`. A yes holds for that repository, also for what a later `git pull` brings, but not for another one cloned into it. `-p` and `--plain` cannot ask: they leave them out until you have said yes in the screen.

Long conversations are summarised before they reach the model's limit, unless you turn that off in `/settings`.

## Known limits

- TLS 1.3 only, and no proxies: `HTTPS_PROXY` is ignored.
- MCP servers get no OAuth; put a token in `headers`.
- Closing the terminal window while a command runs can leave that command running. Stop it first with Esc.
- Two copies of Vein carrying on the same session at once mix it up.
- No themes, and no sign-in for providers other than OpenAI.
