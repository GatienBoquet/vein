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
