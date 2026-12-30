# Measurements

## The results in short

### Vein 0.4.3 and pi 1.12.0

Milliseconds, launch included, median of 11 checked runs on Linux with 2 cores, on 30 December 2026. The machine was slower that day than for the older tables below, so compare within a table only.

| | Vein | pi |
|---|---|---|
| Ready to type | **4.6** | 439 |
| Edit a file | **4.4** | 466 |
| Search 300 files | **9.6** | 478 |
| Search, read, edit, write, run | **31** | 508 |
| 100 tool calls | **152** | 1347 |
| Open 2,000 messages | **8.9** | 596 |
| Codemode, 300 tool calls | **9.4** | 1012 |
| Codemode, sort 20,000 lines | **64** | 676 |
| Codemode, CPU loop | **533** | 3309 |
| Processor time for an answer that streams for 5 s | **112** | 1004 |
| Memory for the five steps, MB | **11** | 124 |
| Memory of 10 open sessions, MB | **17** | 688 |

The first request of a short prompt is 6.3 KB with Vein and 5.5 KB with pi; with project rules and 50 skills it is 18.7 KB and 21.2 KB. Everything measured is in `seven/results-0.4.3.json` and `duel/results-0.4.3.txt`.

### Seven agents

What the agent itself costs, with a scripted model that answers at once. Milliseconds, launch included:

| | Vein | fx | Crush | Claude Code | Codex | pi | OpenCode |
|---|---|---|---|---|---|---|---|
| `--help` | 1.0 | **0.3** | 37 | 33 | 6 | 233 | 450 |
| Ready to type | **3.5** | 4.5 | 110 | 145 | 20 | 264 | 3265 |
| Edit a file | **3.6** | 11 | 82 | 146 | 149 | 347 | 2523 |
| Search 300 files | **6.6** | 8.5 | 80 | 168 | 177 | 352 | 2589 |
| Search, read, edit, write, run | **23** | 50 | 114 | 242 | 254 | 393 | 2893 |
| 100 tool calls | **92** | 592 | 425 | 1363 | 2061 | 1005 | 5843 |
| Memory for the five steps, MB | **11** | 14 | 86 | 143 | 162 | 124 | 556 |

Median of 7 runs on Linux with 2 cores, on 26 December 2026: Vein 0.2.0, fx 0.0.21, Crush 1.2.1, Claude Code 2.1.358, Codex 0.180.0, pi 1.12.0, OpenCode 1.19.6. The others do more than Vein, and a small machine is harder on some than on others.

### Codemode

What it changes with a real model: GPT-6 Luna at low thinking on a ChatGPT plan, three runs each, every result checked. The same Vein with codemode and without it:

| Average of 3 runs | With | Without |
|---|---|---|
| Run 12 slow checks and list those that fail | **13 s** | 51 s |
| Change 12 pages with the edit tool | **23 s** | 38 s |
| Rename a function in 30 files | **10 s** | 13 s |

Where one shell command does the job, as in adding up numbers from many files, it gained nothing.

And what the program itself takes, beside [pi-blood](https://github.com/arhen/pi-blood) 0.1.5-alpha, another port of pi to Blood, and pi 1.12.0, with a scripted model. These are pi-blood's own jobs, moved to Linux; milliseconds, median of 11 runs:

| | Vein 0.3.0 | pi-blood | pi |
|---|---|---|---|
| Ready to type | **3.1** | 13 | 321 |
| Codemode, 300 tool calls | **5.9** | 75 | 716 |
| Codemode, sort 20,000 lines | **51** | 77 | 510 |
| Codemode, CPU loop | **328** | 539 | 2312 |
| Open 2,000 messages | **7.5** | 82 | 447 |
| 10 reads and 10 edits | **18** | 47 | 449 |
| 11 requests over HTTPS | **19** | 42 | 400 |
| Memory of 10 open sessions, MB | **18** | 54 | 684 |

pi-blood is made for macOS and has things Vein does not, such as more providers. We built it for Linux ourselves.

### A whole job

**With a real model, the model is most of the wait.** So here is a real job: a Next.js app in six steps with GPT-6 Luna at medium thinking on a ChatGPT plan, judged by 43 checks that the agents never see.

| Average of 3 runs | Vein | pi 1.12.0 |
|---|---|---|
| Checks passed | 43, 43, 43 | 42, 43, 43 |
| Time | 7.9 min | 9.9 min |
| Input tokens | 2.0 M | 2.0 M |
| of them from the cache | 97.4% | 97.1% |
| The agent's processor time | 1.0 s | 21.6 s |

Three runs are a small sample, and runs of one agent differ by more than the two averages do. Read it as "on a par with pi, and lighter".

## `seven/`: the agent alone

`bench5.py` runs seven agents on the same everyday actions. `mock5.mjs` plays the model in the three protocols they speak, with the same script for all of them, and checks every tool result; the files are compared afterwards. Every run starts from a fresh copy of its folder and home, the agents take turns in random order, and the network is cut off. `results5.json` holds the last run.

It expects this folder next to `vein/`, `pi-ref/` and `rivals/` (npm installs of the others) and `fx/bin/fx`: see the paths at the top of `bench5.py`.

```sh
gcc -O2 -static run.c -o run-static
sudo unshare -n python3 lo.py python3 bench5.py 7
```

OpenCode's time is its own work and not a wait for the network, but it had only two cores here.

## `next/`: a real job with a real model

`cause.py` lets pi and Vein build a Next.js app from `base.tgz` in the six steps of `etapes.json`, on a ChatGPT plan. `verif.py` then judges the app over HTTP: 43 checks that neither agent sees. Both run without the extensions and skills of the user. The messages of these scripts are in French.

Results of 26 December 2026, GPT-6 Luna, medium thinking:

| | Passed | Minutes | Input tokens | From the cache |
|---|---|---|---|---|
| Vein | 43 of 43 | 9.2 | 2443k | 97.9% |
| Vein | 43 of 43 | 6.5 | 1459k | 96.8% |
| Vein | 43 of 43 | 8.0 | 2092k | 97.4% |
| pi | 42 of 43 | 10.7 | 2232k | 97.0% |
| pi | 43 of 43 | 10.7 | 1929k | 97.3% |
| pi | 43 of 43 | 8.4 | 1932k | 97.2% |

## `cache/`: a smaller job

The same with a small Python project in four steps and 21 checks, six runs each: Vein 318k input tokens and 2.2 minutes, pi 384k and 2.7.

## `duel/`: Vein, pi-blood and pi

`theirs.py` is [pi-blood's own comparison](https://github.com/arhen/pi-blood/blob/main/bench/compare.py) ([its license](duel/LICENSE-pi-blood)), moved from macOS to Linux: memory and wakeups come from `/proc`, the model speaks chat completions, all three get a window of a million tokens, and the HTTPS job makes eleven requests to a local TLS 1.3 server instead of one to the network. `ours.py` is `seven/bench5.py` with pi-blood added. `theirs.json` and `ours.json` hold the last run, 27 December 2026, 2 cores. pi-blood was built from commit 951dddf with Blood 0.0.23 as its README says.

The paths in them are those of the machine they ran on.

| Everyday actions, ms | Vein 0.3.0 | pi-blood | pi |
|---|---|---|---|
| `--help` | **1.2** | 1.8 | 210 |
| Ready to type | **3.8** | 11.5 | 231 |
| One answer | **2.6** | 8.2 | 249 |
| Read a file | **3.0** | 9.3 | 302 |
| Edit a file | **3.7** | 10.0 | 308 |
| Write a file | **4.1** | 10.3 | 301 |
| Search 300 files | **6.3** | 13.2 | 312 |
| Run a script | **15.6** | 22.3 | 321 |
| Search, read, edit, write, run | **22.0** | 30.7 | 341 |
| 100 tool calls | **98.1** | 232 | 905 |
| Carry on a session of 100 calls | **3.3** | 12.3 | 272 |

## `scripts/`: what codemode does for a real model

`scripts.py` gives GPT-6 Luna three jobs, three times each, with codemode and with `--no-codemode`, and checks the files afterwards. `results.txt` is the last run.
