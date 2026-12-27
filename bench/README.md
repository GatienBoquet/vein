# Measurements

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
