# Performance

## Paseo v0.22.4-8

2026-12-25, quiet Linux x64 host (4-core Intel Xeon @ 2.00 GHz, 15.64 GiB RAM, glibc 2.39,
load 0.04). Alternating 3-way comparison of installed `v0.22.4-8` (`tp8`), `v0.22.4-3`
(`tp3`), and Node `v24.22.3` with the same 2,520,479-byte (2.52 MB) Brotli asset and
non-GIL Node `http.Agent` for `c=8` HTTP bursts.

### Binary sizes and ELF sections

| Binary | `v0.22.4-8` | `v0.22.4-3` | Delta | `.text` (`tp8` / `tp3`) | `.rodata` (`tp8` / `tp3`) | `.rela.dyn` (`tp8` / `tp3`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `paseo` | 30.51 MB | 35.52 MB | -14.1% | 25.52 / 29.94 MB | 4.68 / 4.66 MB | 288 B / 628,008 B |
| `paseo-daemon` | 6.52 MB | 7.18 MB | -9.2% | 5.29 / 5.67 MB | 1.10 / 1.15 MB | 240 B / 225,096 B |
| `paseo-worker` | 84.81 MB | 87.53 MB | -3.1% | 77.65 / 78.50 MB | 6.30 / 6.02 MB | 288 B / 2,189,592 B |
| `paseo-speech-worker` | 6.36 MB | 7.29 MB | -12.8% | 5.07 / 6.25 MB | 1.12 / 0.65 MB | 288 B / 236,256 B |
| `paseo-terminal-worker` | 6.72 MB | 7.65 MB | -12.2% | 5.39 / 6.61 MB | 1.18 / 0.67 MB | 240 B / 247,800 B |
| **Total (5 binaries)** | **134.91 MB** | **145.17 MB** | **-7.1%** | — | — | **1,344 B / 3,526,752 B (-99.96%)** |

### Quiet-host 3-way comparison

| Metric | `v0.22.4-8` | `v0.22.4-3` | Node `v24.22.3` | `tp8` vs `tp3` | `tp8` vs Node |
| --- | ---: | ---: | ---: | ---: | ---: |
| CLI `--version` (p50, n=10; `wait4` med) | 9.17 ms (8.30) | 52.41 ms | 93.10 ms | 5.72× faster | 10.15× faster |
| CLI `--help` (p50, n=10) | 12.26 ms | 53.77 ms | 101.31 ms | 4.39× faster | 8.26× faster |
| CLI `daemon status`, stopped (p50, n=10) | 45.88 ms | 87.17 ms | 311.34 ms | 1.90× faster | 6.79× faster |
| CLI `daemon status`, running (p50, n=5) | 55.69 ms | 93.66 ms | 354.16 ms | 1.68× faster | 6.36× faster |
| CLI `ls --json` (p50, n=5) | 24.56 ms | 65.46 ms | 169.39 ms | 2.67× faster | 6.90× faster |
| Daemon cold start, wall (p50, n=5; min) | 1,237.0 ms (1,133) | 1,584.2 ms (1,578) | 5,829.9 ms (5,620) | 1.28× (1.39× min) | 4.71× (4.96× min) |
| Daemon cold start, CPU (p50, n=5) | 1,060 ms | 1,390 ms | 7,320 ms | 1.31× less | 6.91× less |
| Daemon cold start, minor faults (p50, n=5) | 28,262 | 47,157 | 143,942 | 1.67× fewer | 5.09× fewer |
| Daemon stop, wall (p50, n=5) | 134.27 ms | 168.37 ms | 485.12 ms | 1.25× faster | 3.61× faster |
| Daemon idle RSS / PSS | 144.86 / 137.71 MB | 206.97 / 198.86 MB | 473.96 / 320.07 MB | 1.43× / 1.44× smaller | 3.27× / 2.32× smaller |
| Daemon idle CPU over 10 s | 100 ms (1.0%) | 20 ms (0.2%) | 70 ms (0.7%) | 0.20× | 0.70× |
| Post-workload end RSS / PSS | 166.77 / 159.80 MB | 227.96 / 219.97 MB | 592.23 / 430.26 MB | 1.37× / 1.38× smaller | 3.55× / 2.69× smaller |
| HTTP `/api/health`, serial (p50 / rps) | 0.53 ms / 1,686 | 0.64 ms / 1,485 | 0.66 ms / 1,221 | 1.14× faster | 1.38× faster |
| HTTP `/api/health`, `c=8` (1.6K burst; 10K sweep) | 4,336 rps (220 ms CPU) / 8,318 rps | 4,392 (340 ms) / 4,810 | 5,111 (350 ms) / 7,753 | 1.73× (10K) | 1.07× (10K), 1.59× less CPU |
| HTTP `/api/status`, serial (p50 / rps) | 0.56 ms / 1,718 | 0.63 ms / 1,482 | 0.57 ms / 1,586 | 1.16× faster | 1.08× faster |
| HTTP `/` HTML, serial (p50 / rps) | 0.68 ms / 1,328 | 1.78 ms / 527 | 0.88 ms / 904 | 2.52× faster | 1.47× faster |
| HTTP Brotli 2.52 MB, serial (p50 / rps / CPU) | 1.60 ms / 493.0 / 90 ms | 8.75 / 90.6 / 950 ms | 10.25 / 70.5 / 2,790 ms | 5.44× (10.6× less CPU) | 6.99× (31.0× less CPU) |
| HTTP Brotli 2.52 MB, `c=8` (rps / MB/s / CPU) | 291.2 / 699.9 / 70 ms | 156.7 / 376.7 / 530 ms | 119.6 / 287.6 / 1,540 ms | 1.86× (7.6× less CPU) | 2.43× (22.0× less CPU) |
| WS connect, fresh-daemon 1st (warm client) | 8.40 ms | 10.43 ms | 13.46 ms | 1.24× faster | 1.60× faster |
| WS connect, warm (p50, n=5) | 5.67 ms | 6.54 ms | 9.76 ms | 1.15× faster | 1.72× faster |
| WS `getDaemonStatus`, serial (p50) | 1.08 ms | 1.37 ms | 1.93 ms | 1.27× faster | 1.79× faster |
| WS `getDaemonStatus`, `c=16` (rps / p95) | 2,104.9 / 10.53 ms | 1,486.4 / 14.57 ms | 786.9 / 24.67 ms | 1.42× faster | 2.67× faster |
| WS `fetchAgents`, serial (p50) | 0.67 ms | 0.69 ms | 0.78 ms | 1.03× faster | 1.16× faster |
| WS `fetchAgents`, `c=16` (rps) | 4,860.9 rps | 4,294.4 rps | 3,722.7 rps | 1.13× faster | 1.31× faster |
| Git `checkoutStatus` (p50, 500f/50m/10u) | 14.03 ms | 30.54 ms | 24.69 ms | 2.18× faster | 1.76× faster |
| Git `checkoutDiff` (p50, n=10; 1st cold) | 46.23 ms (249.7) | 688.52 ms (705.6) | 490.36 ms (490.9) | 14.89× (2.83× cold) | 10.61× (1.97× cold) |
| Git `checkoutCommit` (p50, n=5) | 75.27 ms | 115.74 ms | 98.11 ms | 1.54× faster | 1.30× faster |
| `fs.watch` 1,000-dir idle CPU (10 s) | 70 ms (0.7%) | 40 ms (0.4%) | 150 ms (1.5%) | 0.57× | 2.14× less CPU |
| `fs.watch` change latency (p50, n=5) | 52.61 ms | 52.85 ms | 52.49 ms | 1.00× | 1.00× (50 ms debounce) |

### 12-decade scaling sweeps

`scripts/porffor-scale-report.py` sweeps 12 powers of ten (`10⁰`–`10¹¹`), labeling each
point measured (`M`), projected (`P`, validated linear fit), or not applicable (`N/A`,
runtime or host limit), and emits a JSON sidecar plus a self-contained offline HTML/SVG
report (byte-identical on `--from-json` regeneration). All fits achieved `R²_log ≥ 0.92`:

| Sweep | Measured range | Porffor `-O2` / `v0.22.4-8` | Node `v24.22.3` | Notes |
| --- | --- | --- | --- | --- |
| `json_stringify` | 1 B–100 MB | `0.12 µs → 229.3 ms` (`436 MB/s`, M=9, P=1, N/A=2, `R²_log=0.9514`) | `0.14 µs → 344.4 ms` (`290 MB/s`, M=9, P=0, N/A=3, `R²_log=0.99997`) | Porffor `1.50×` faster at 100 MB; Node hits V8 512 MiB string cap at `1 GB` (`10⁹ B`), Porffor hits 2 GiB i32 / 4 GiB u32 cap at `10 GB` (`10¹⁰ B`) |
| `fs_read_file_sync` | 1 B–100 MB | `8.0 µs → 188.9 ms` (M=9, P=1, N/A=2, `R²_log=0.9204`) | `11.2 µs → 63.9 ms` (M=9, P=1, N/A=2, `R²_log=0.9994`) | Porffor faster through 1 MB (`0.52` vs `0.62 ms`); Node faster at `≥10 MB` (`6.36` vs `12.30 ms`); both N/A above 2 GiB |
| `http_operations` (`/api/health`, `c=8`) | 1–10K reqs | `0.79 ms → 1,202.2 ms` (`8,318 req/s`, M=5, P=7, N/A=0, `R²_log=0.9824`) | `1.76 ms → 1,289.8 ms` (`7,753 req/s`, M=5, P=7, N/A=0, `R²_log=0.9675`) | `v0.22.4-3`: `1.12 ms → 2,078.8 ms` (`4,810 req/s`, `R²_log=0.9900`); `v0.22.4-8` is `1.73×` `v0.22.4-3` and `1.07×` Node |
| `git_file_counts` (`git status -z`) | 1–10K files | `4.69 ms → 22.03 ms` (M=5, P=2, N/A=5, `R²_log=0.9871`) | `5.89 ms → 22.33 ms` (M=5, P=2, N/A=5, `R²_log=0.9935`) | Both N/A at `≥10M` files (host `/tmp` free inode and single-repo Git index cap) |

```sh
python3 scripts/porffor-scale-report.py \
  --input <compare.json> --porf-bin <paseo> --profile <profile.json> \
  --out-html <report.html> --out-json <scale.json>
```

### Physical-floor assessment

- **CLI `--version` (`8.30–9.17 ms`, `169` syscalls, `0` `io_uring_setup` / `epoll_create1`,
  `1,193` minor faults)**: A C `puts("0.22.4")` binary linked against the same 12 shared
  libraries (`libcrypto`, `libssl`, `libuv`, `libstdc++`, `libbrotli*`, `libzstd`) takes
  `5.38 ms` (`809` minor faults; `2.07 ms` bare libc), leaving `2.9–3.8 ms` above `ld.so`
  and library constructors. Closing that gap requires `dlopen` or static-linking rewrites.
- **Daemon cold start (`1,133–1,237 ms`, `Server listening` at `+915 ms`) and RSS
  (`144.86 MB` idle / `166.77 MB` end)**: Waterfall is CLI→supervisor→worker spawn
  (`+56 ms`), pre-log `paseo-worker` init (`~744 ms`, `24,409` minor faults, `120.85 MB`
  RSS vs `167.28 MB` and `43,394` minor faults in `v0.22.4-3`), SQLite `Agent storage
  initialized` (`~106 ms`, `0` WAL-checkpointer errors), and post-listen readiness
  (`+915 → +1,224 ms`, `~309 ms` for 21 built-in plugins and `paseo-terminal-worker`
  launch). Further `>10%` gains require splitting the `84.81 MB` `paseo-worker` binary or
  changing the upstream readiness contract.
- **HTTP and Brotli (`699.9 MB/s` `c=8`, `8,318 req/s` 10K sweep, `22–31×` less CPU on
  Brotli)**: Bounded by kernel loopback copies, single event loop, and benchmark client
  parsing.
- **WebSocket RPC (`0.67–1.08 ms` serial, `2,105–4,861 req/s` `c=16`, `5.67 ms` warm
  connect)**: Ahead of both `v0.22.4-3` (`1.13×–1.42×`) and Node (`1.31×–2.67×`) across
  every metric; restoring `-O2` on hot `zod/v4/core` and `zod/v4/classic` raised
  `fetchAgents` (`4,002 → 4,861 req/s`) and `getDaemonStatus` (`1,373 → 2,105 req/s`).
  Bounded by protocol and loopback overhead.
- **Git (`checkoutStatus` `14.03 ms`, `checkoutDiff` `46.23 ms`, `checkoutCommit`
  `75.27 ms`)**: Raw sequential `git` commands in this 500-file / 50-modified repo take
  `~30–35 ms` (`status` `8.9 ms`, `diff HEAD` `14.9 ms`, `diff --cached` `6.1 ms`). Warm
  `checkoutDiff` (`10.61×` faster than Node; 1-file cache miss `54.6 ms`) sits `~12–16 ms`
  above raw `git` exec (at most ~10–15 ms possible by overlapping post-`rev-parse` spawns).
- **`fs.watch` (`52.61 ms` latency, `0.7%` idle CPU)**: Floored by the `50 ms` debounce
  timer (`~2.6 ms` actual inotify and WS delivery).

No `>5–10%` optimization remains across these axes without architectural rewrites
(splitting `paseo-worker`, `dlopen`-ing CLI shared libraries, or relaxing the
21-plugin/terminal-worker readiness gate) or parity/safety trade-offs.

## Paseo v0.22.4 on Porffor alpha 28

2026-12-24, one shared Linux x64 host with 32 hardware threads, Node 26.15.1 running
the same patched source. Two interleaved rounds of `scripts/porffor-bench.py` with
`--runs 3 --requests 100 --idle-seconds 8` and synthetic web assets (5 KB of HTML, a
2.9 MB Brotli file). Each cell is the mean of the two rounds. Load moved single rounds
by up to 40%, so ignore small differences.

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
mostly in register allocation, on a 56,000-case switch that dispatches dynamic calls.
Compiler patch 12 makes it a function table. The file now takes under 2 minutes, and no
compiler process needs more than 1.6 GB. The first `-O2` worker build took 32 minutes with
six jobs; rebuilding 1,387 of its 2,176 units with the patch took 11. A change that
touches one unit rebuilds the terminal or speech worker in about 20 seconds.

The JavaScript step builds the protocol and relay packages once instead of twice, and
the three independent packages in parallel.

Older figures below are `-O0` builds. The v0.20.1 CI comparison is in the
[research notes](porffor-research.md#paseo-v0201-in-ci).

## Paseo v0.20.0

Published Linux x64 Porffor archive against npm `@getpaseo/cli@0.20.0` on Node
v24.22.3. Both used isolated homes, loopback, no relay or speech, and the same Expo
web assets, on a four-CPU Linux quota of a Xeon Platinum 8573C. CLI results are median
CPU time across five runs after one warm-up. CPU time excludes scheduler wait; wall
time varies with host load.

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
supervisor and worker descendants. RSS sums their resident pages, so shared
pages can count more than once. HTTP batches used serial loopback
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

To rerun, pass each executable and the same unpacked web UI directory to
`python3 scripts/porffor-bench.py <paseo> <web-ui-dir>`. It checks HTTP status and
Brotli bytes and reports CLI CPU and wall time, daemon startup and shutdown, daemon
CPU and RSS, and HTTP service times.

## Paseo Bun performance port

Source pin `545ba17be463d6617300a1d464e9273476ccc3b5` from Paseo Bun revision 26.
The shared changes cover conversation and workspace catalogs, Git discovery and
selected patches, timeline and Chat Find reads, and browser workspace layout and
navigation. The archive's browser UI is built from patched source. Bun AOT,
Tauri packaging, and distribution version changes stay in the Bun project.
[Paseo Bun workloads](https://github.com/maci0/paseo-bun/tree/235861f3e17502f7d082c5515403e21992aa6e75/benchmarks)

Merged-source probes on Node v24.22.3 isolate the algorithms before the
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
Porffor used 16.37 s of CPU without the execution index and 110 ms with it;
Node used 12.17 s and 67 ms. Values are medians of three runs of the same
query. The unindexed fixture drops only the execution index.

End to end on Node, stock npm Paseo and the merged checkout ran on the same host
with the same new Expo export and 2,860,112-byte Brotli asset. Startup and CLI
values are medians of three runs.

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
