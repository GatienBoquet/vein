![Vein, a small, fast coding agent written in Blood. Coming very soon.](assets/banner.png)

# Vein

**Coming very soon.** The code is not public yet. Watch this repo to know when it lands.

Vein is a minimal coding agent for the terminal. It is the core of [pi](https://github.com/badlogic/pi-mono), rewritten in [Blood](https://github.com/anomalyco/blood).

## Early numbers

| | Vein | pi 1.12.0 | |
|---|---|---|---|
| Start (`--help`) | 2.5 ms | 248 ms | 99× |
| Read a file | 3.6 ms | 322 ms | 90× |
| Edit a file | 4.5 ms | 335 ms | 75× |
| Search 300 files | 8.0 ms | 329 ms | 41× |
| Run a script | 18.3 ms | 358 ms | 20× |
| Memory, full task | 17 MB | 125 MB | 7× less |

Median of 30 runs on Linux. Each action is a complete command, launch included, and both agents talk to the same local mock model. With a real model, most of the wait is the model itself. pi also does much more than Vein: extensions, skills, images and others.

## What works today

- Full-screen terminal interface: Markdown, colored diffs, scrolling, interruption
- Four tools: read, write, edit and bash, with confirmation before commands
- OpenAI-compatible APIs, or your ChatGPT subscription
- Saved sessions you can resume

Vein is an independent project, not affiliated with pi or Blood.
