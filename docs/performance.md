# Performance

## Paseo v0.22.4 on Porffor alpha 28

2026-12-24, one shared Linux x64 host with 32 hardware threads, Node 26.15.1 running
the same patched source. Two interleaved rounds of `scripts/porffor-bench.py` with
`--runs 3 --requests 100 --idle-seconds 8` and synthetic web assets (5 KB of HTML, a
2.9 MB Brotli file). Each cell is the mean of the two rounds. Load moved single rounds
by up to 40%, so small differences mean nothing.

| Workload | Node | `-O2` (default) | `-O3` |
| --- | ---: | ---: | ---: |
| `--version`, CPU | 59 ms | 16 ms | 16 ms |
| `ls`, CPU | 101 ms | 21 ms | 22 ms |
| `daemon status`, stopped, CPU | 222 ms | 38 ms | 38 ms |
| `daemon status`, running, CPU | 222 ms | 40 ms | 40 ms |
| Daemon start, CPU | 4,150 ms | 690 ms | 740 ms |
| Daemon start, wall | 3,221 ms | 838 ms | 891 ms |
| Daemon stop, wall | 253 ms | 130 ms | 132 ms |
| Daemon process-tree RSS | 411 MB | 222 MB | 224 MB |
| Idle daemon, CPU over 8 s | 30 ms | 75 ms | 80 ms |
| HTML, CPU per 100 requests | 40 ms | 60 ms | 65 ms |
| Brotli asset, CPU per 100 requests | 1,655 ms | 540 ms | 540 ms |

Node is ahead on the idle daemon and on small HTML responses.

These runs had no workspace open, so they missed the folder polling described in the
[port log](porffor-port.md#native-verification). With a clone of the Paseo repository
open (one 2026-12-25 run each, `packages/app` removed for the 693-folder rows), after
20 s to settle:

| Folders | Build | CPU over about 20 s | Request, median / longest | File change reported after |
| ---: | --- | ---: | ---: | ---: |
| 693 | Published v0.22.4 | 19.16 s | 38 / 702 ms | 1.4 s |
| 693 | Patch 13 | 0.11 s | 1.6 / 11 ms | 1.0 s |
| 1,063 | Published v0.22.4 | 0.63 s, watcher setup timed out | 1.1 / 10 ms | 7.5 s |
| 1,063 | Patch 13 | 0.24 s | 1.1 / 39 ms | 1.2 s |
| 1,063 | Node | 0.11 s | 1.4 / 10 ms | 1.3 s |

### Three-hour soak

2026-12-25, `scripts/porffor-soak.mjs` on the same shared host: 10,000 agents, a round of
listing, timeline, terminal and web requests every two seconds, and 90 mock agent turns.
One run each.

| | Node | Published v0.22.4 | Patch 13 |
| --- | ---: | ---: | ---: |
| Failed requests | 0 | 0 | 0 |
| Idle CPU over 5 minutes, before / after | 1.00 / 0.65 s | 7.28 / 7.11 s | 0.99 / 0.35 s |
| CPU, whole run | 619 s | 1,189 s | 977 s |
| Agent list, median in the last hour | 52 ms | 101 ms | 74 ms |
| RSS, median in the last 20 minutes | 399 MB | 266 MB | 313 MB |

Under this steady load, the native daemon uses more CPU than Node.

With patch 13, the live heap grew from 65 to 87 MB over the three hours. The mock provider
keeps every event. In a one-hour run without turns (`--no-turns`), the live heap was
63.6 MB after 15 minutes and 63.7 MB after 60. RSS excludes swapped memory, so it
understates growth.

The [release workflow](https://github.com/maci0/turbopaseo/actions/runs/51597967634)
compared the installed archive with npm Paseo v0.22.4, one round each on a GitHub runner:

| Workload | Node | Porffor |
| --- | ---: | ---: |
| `--version`, CPU | 41 ms | 21 ms |
| `ls`, CPU | 84 ms | 26 ms |
| `daemon status`, stopped, CPU | 172 ms | 36 ms |
| `daemon status`, running, CPU | 199 ms | 38 ms |
| Daemon start, CPU | 3,120 ms | 580 ms |
| Daemon start, wall | 2,282 ms | 746 ms |
| Daemon stop, wall | 222 ms | 134 ms |
| Daemon process-tree RSS | 499 MB | 243 MB |
| Idle daemon, CPU | 50 ms | 40 ms |
| HTML, CPU per 100 requests | 40 ms | 60 ms |
| Brotli asset, CPU per 100 requests | 1,080 ms | 340 ms |

`-O3` is not worth using. CLI commands execute within 1% of the same number of
instructions as `-O2`; five CPU-bound programs saved 1 to 5%, and the binaries are
slightly larger.

| Binary | v0.20.1, `-O0` | v0.22.4, `-O2 -s` |
| --- | ---: | ---: |
| CLI | 121.6 MB | 34.9 MB |
| Supervisor | 14.3 MB | 7.0 MB |
| Terminal worker | 17.3 MB | 7.7 MB |
| Speech worker | 16.1 MB | 7.3 MB |
| Daemon worker | 313.6 MB | 87.4 MB |

### Build time

One C file, `porf_main.c`, held up the daemon worker: clang spent over 11 CPU minutes,
mostly in register allocation, on a 56,000-case switch that dispatches dynamic calls. Our compiler
patch 12 makes it a function table. That file now takes under 2 minutes, and no compiler
process needs more than 1.6 GB. The first `-O2` worker build took 32 minutes with
six jobs; rebuilding 1,387 of its 2,176 units with the patch took 11. A change that
touches one unit rebuilds the terminal or speech worker in about 20 seconds.

The JavaScript step no longer builds the protocol and relay packages twice, and builds
the three independent packages at the same time.

Older figures below are `-O0` builds. The v0.20.1 CI comparison is in the
[research notes](porffor-research.md#paseo-v0201-in-ci).

## Paseo v0.20.0

Compared the published Linux x64 Porffor archive and npm `@getpaseo/cli@0.20.0`
on Node v24.22.3. Both used isolated homes, loopback, no relay or speech, and
the same Expo web assets. The host had a four-CPU Linux quota on a Xeon Platinum
8573C. CLI results are median CPU time across five runs after one warm-up.
CPU time excludes scheduler wait. Wall time varies with host load.

| CLI command | Node CPU | Porffor CPU | Porffor / Node |
| --- | ---: | ---: | ---: |
| `--version` | 101 ms | 62 ms | 0.62× |
| `--help` | 238 ms | 54 ms | 0.23× |
| `daemon status`, stopped | 1,903 ms | 6,055 ms | 3.18× |
| `daemon status`, running | 2,300 ms | 5,016 ms | 2.18× |
| `ls` | 212 ms | 93 ms | 0.44× |
| `workspace ls` | 299 ms | 52 ms | 0.18× |
| `terminal ls` | 275 ms | 50 ms | 0.18× |

Daemon start and stop are medians of three runs. CPU totals cover live
supervisor and worker descendants. RSS sums their resident pages and can
count shared pages more than once. HTTP batches used serial loopback
requests and a 2,833,594-byte Brotli asset.

| Daemon workload | Node | Porffor |
| --- | ---: | ---: |
| Daemon start, CPU | 18.48 s | 14.12 s |
| Daemon start, wall | 18.88 s | 15.68 s |
| Daemon stop, wall | 2.07 s | 4.88 s |
| Daemon idle, CPU over 10 s | 240 ms | 180 ms |
| Daemon idle, process-tree RSS | 694 MB | 467 MB |
| HTML, CPU per 100 requests | 130 ms | 840 ms |
| HTML, median wall per request | 1.13 ms | 6.87 ms |
| Brotli asset, CPU per 100 requests | 3.35 s | 2.45 s |
| Brotli asset, median wall per request | 13.50 ms | 19.68 ms |

The released Porffor daemon needed a temporary `NODE_PATH` pointing at a
`node_modules` with `tsx`. Its built-in plugins failed to load from the
relocated archive, so daemon startup and memory include different plugin work.
[Release](https://github.com/maci0/turbopaseo/releases/tag/v0.20.0)

Run the same workloads with `python3 scripts/porffor-bench.py <paseo> <web-ui-dir>`.
Pass each executable and the same unpacked web UI directory. The harness checks
HTTP status and Brotli bytes and reports CLI CPU and wall time, daemon startup
and shutdown, daemon CPU and RSS, and HTTP service times.

## Paseo Bun performance port

Source pin `545ba17be463d6617300a1d464e9273476ccc3b5` from Paseo Bun revision 26.
The shared changes cover conversation and workspace catalogs, Git discovery and
selected patches, timeline and Chat Find reads, and browser workspace layout and
navigation. The archive builds the browser UI from patched source. Bun AOT,
Tauri packaging, and distribution version changes stay in the Bun project.
[Paseo Bun workloads](https://github.com/maci0/paseo-bun/tree/235861f3e17502f7d082c5515403e21992aa6e75/benchmarks)

Merged-source probes on Node v24.22.3. These isolate the algorithms before the
native archive comparison.

| Workload | Legacy path | Optimized path |
| --- | ---: | ---: |
| Rank the first page of one million conversations, CPU | 2,066 ms | 568 ms |
| Rank one million conversations with a cursor, CPU | 940 ms | 571 ms |
| Wrap backward across one million Chat Find hits, requests | 4,999 | 245 |
| Focus history across one million tabs, wall | 11.31 ms | 0.0035 ms |

The Chat Find fixture had no request latency. Its optimized path took 621 ms
wall time versus 576 ms. Streaming 100,000 worktrees used 176,000 KiB peak RSS
and 525 ms CPU, versus 190,000 KiB and 360 ms CPU when buffered. A selected
patch among 10,000 Git paths opened in 111 ms wall time. The focus fixture
compares copied membership with reused membership.

For 1,000 verified daemon-execution lookups over 10,000 SQLite catalog records,
Porffor used 16.37 s of CPU without the execution index and 110 ms with it.
Node used 12.17 s and 67 ms. Each value is the median of three runs of the
same query. The unindexed fixture drops only the execution index.

The end-to-end Node comparison ran stock npm Paseo and the merged checkout
with the same new Expo export on the same host. Startup and CLI values are
medians of three runs. Both served the same 2,860,112-byte Brotli asset.

| Workload | Stock Node | Merged Node |
| --- | ---: | ---: |
| Daemon start CPU | 14.78 s | 13.11 s |
| Daemon status CPU, stopped | 1.15 s | 2.32 s |
| Daemon status CPU, running | 1.47 s | 1.48 s |
| Idle daemon CPU over 10 s | 380 ms | 140 ms |
| Daemon process-tree RSS | 669 MB | 679 MB |
| Serve Brotli 100 times, CPU | 4.17 s | 3.93 s |

### Installed Porffor archive versus stock Node

GitHub Actions verified the installed archive, then ran both builds on one
Linux x64 runner with the same 2,860,112-byte Brotli asset. CLI and startup
values are medians of five runs. Both daemons loaded their bundled plugins.

| Workload | Stock Node | Merged Porffor |
| --- | ---: | ---: |
| CLI version CPU | 36 ms | 19 ms |
| CLI help CPU | 37 ms | 19 ms |
| List agents CPU | 83 ms | 27 ms |
| List workspaces CPU | 83 ms | 26 ms |
| List terminals CPU | 82 ms | 27 ms |
| Daemon status CPU, stopped | 0.66 s | 1.83 s |
| Daemon status CPU, running | 0.69 s | 1.83 s |
| Daemon startup CPU | 4.07 s | 5.16 s |
| Idle daemon CPU over 10 s | 40 ms | 80 ms |
| Idle daemon process-tree RSS | 745 MB | 432 MB |
| HTML CPU per 100 requests | 30 ms | 200 ms |
| Brotli asset CPU per 100 requests | 2880 ms | 640 ms |
| Brotli asset median wall per request | 3.83 ms | 5.41 ms |

[Verification and benchmark artifacts](https://github.com/maci0/turbopaseo/actions/runs/47859872088)
