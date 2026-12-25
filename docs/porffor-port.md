# Porting Paseo to Porffor

Follow Rust Anything's whole-application [workflow](https://github.com/erkamyaman/rust-anything/tree/9dde0cbec5d146f7d902fc3a61b66f96f15b92a1#how-it-works):
record observable Paseo behavior, replay it against the Porffor AOT build of the same
pinned TypeScript tree, and fix the differences (its `app record`, `app replay`
and `app lift` steps).

## v0.22.4-5–v0.22.4-8 performance updates

2026-12-25. `v0.22.4-5` (Porffor patches `15`–`18`, `--compress-data`, and Paseo
`f5a8be239`) vs `v0.22.4-3` and Node `v24.22.3` (alternating benchmarks):

- CLI `--version` wall fell `55.8 → 27.3 ms` (2.05× faster), `daemon status` (running)
  `164.6 → 78.6 ms` (2.09×), and idle 10 s daemon CPU `30 → 10 ms`.
- HTTP `GET /` HTML fell `1.82 → 0.52 ms` p50 (3.53× rps, 7.5× less CPU; 1.83× faster than
  Node's `0.95 ms`), and 2.52 MB Brotli fell `8.57 → 1.74 ms` p50 with `90 ms` CPU per 100
  requests (10.1× less than `v0.22.4-3`'s `910 ms`; 33.9× less than Node's `3,050 ms`).
- Git `checkoutDiff` (500 files, 50 modified) fell `669.3 → 211.4 ms` p50 (3.17× faster;
  2.37× faster than Node's `502 ms`), `checkoutStatus` `22.7 → 19.1 ms`, and WS
  `getDaemonStatus` burst (c=16) p95 `90.5 → 15.7 ms`.
- `DT_RELR` shrank `paseo-worker` `.rela.dyn` from `2.19 MB` to `288 B` (+ `12 KB`
  `.relr.dyn`, 178× smaller); `--compress-data` reduced `paseo` `.text` `35.30 → 32.47 MB`
  and `paseo-daemon` `.text` `7.09 → 6.37 MB`.

`v0.22.4-5` hit a 10 s daemon cold-start wall regression (`1,714 → 12,095 ms`, unchanged
CPU): reporting real `process.versions.uv` (`1.48.0`, patch `16`) tripped the `uv >= 1.53.0`
check in `packages/server/src/process-launcher/internal/platform-policy.ts`, switching the
launcher from `"direct"` to `"proxy"` and recursively spawning `paseo-worker -e ...` until
the 10 s `ETIMEDOUT` fallback.

`v0.22.4-6` builds on `v0.22.4-5` with:

- **Cold-start fix (`931c6e936`)**: `resolveProcessLauncherMode` in `platform-policy.ts`
  returns `"direct"` when `process.versions.v8 === "0.0.0"`, since native Porffor binaries
  use `posix_spawn` directly and cannot execute `process.execPath -e`.
- **Round-2 Paseo optimizations (`f5a952a45`)**: zero-Commander argv subcommand selection
  (7–14× faster `createCliForArgv`), request-scoped `git-metadata` deduplication and
  parallelism (`checkoutStatus` 1.19–1.83× faster), and WS RPC fast paths (`getDaemonStatus`
  burst `+29.5%`, `fetchAgents` `+16.1%`, single-socket delivery, forwarded `frameBytes`).
- **Porffor patches `19`–`20`**: single-pass C `JSON.stringify` fast path (`19`: 89 KB diff
  `2,533 → 373 µs`, 6.8× faster and 1.19× faster than Node 24, plus 3 parity fixes) and
  `sendmsg` scatter-gather coalescing for `>= 16 KB` chunked HTTP writes (`20`: `-46.4%`
  write syscalls).

Verified `v0.22.4-6` vs `v0.22.4-3` and Node `v24.22.3` (alternating p50):

- Daemon cold start returned to `1,570 ms` (vs `1,714 ms` `v0.22.4-3`, `6,799 ms` Node;
  0 recursive `paseo-worker -e` / `ETIMEDOUT` warnings), with end RSS `225 MB` vs `605 MB`
  Node (`218` vs `448 MB` PSS).
- CLI `--version` `28.0 ms` (`4.0×` Node's `112.6 ms`), `checkoutStatus` `11.98 ms`
  (`1.90×` `v0.22.4-3`, `2.88×` Node), `checkoutDiff` `188.6 ms` (`3.55×` `v0.22.4-3`,
  `2.92×` Node), 2.52 MB Brotli `4.75 ms` / `160 ms` CPU per 100 req (`14.9×` less CPU than
  Node's `2,380 ms`), and WS `getDaemonStatus` burst (`c=16`) `1,470 rps` / `21.0 ms` p95
  (`3.20×` Node).
- Passed isolated install checks (8/8 CLI replay, daemon/builtins/terminal-restart checks,
  100/100 `10×10` CLI bursts, 600/600 TCP+Unix WS bursts) and headless Chrome/Playwright
  web UI parity against Node (`GET /` 200, 0 page/console/HTTP errors, persistent `/ws`,
  live workspace terminal prompt).

`v0.22.4-7` adds:

- **Build flags & Porffor patch `21`** (`Makefile`,
  `patches/porffor/21-compiler-cold-unit-size-and-lazy-init.patch`): uncompressed `-Oz` for
  CLI and helper workers (`paseo`, `paseo-terminal-worker`, `paseo-speech-worker`, `tp`),
  uncompressed `-Os` for `paseo-daemon`, and `-O2 --compress-data` for `paseo-worker` with
  patch `21` (cold-unit `-Oz`, single-run direct-into-`MEM` LZ4 decode cutting
  `porf_data_init()` `43.4 → 23.3 ms` and `-50%` minor faults, and eliding `-631` CLI /
  `-825` worker declaration-only `#mod_*` stubs). Total size across all 5 native binaries
  fell `141.75 → 131.93 MB` (`-9.82 MB`, `-6.9%`), and CLI `--version` reached `13.84 ms`
  median (`n=10`, `4.0×` `v0.22.4-3`, `8.1×` Node).
- **Daemon boot overlap & `checkoutDiff` pipeline (`744d20b2f`)**: overlap background
  terminal-worker launch with daemon assembly, HTTP listen, and parallelized 21-plugin
  loading (deterministic publish order); bundle `checkoutDiff` tracked git queries into
  `--raw --numstat --no-abbrev -z --patch` with overlapped untracked/index work (`7 → 4`
  git spawns), concurrent worktree highlight preloading, and a bounded parser-keyed LRU
  highlight cache (`256` entries / `2M` chars). On Node `v24.22.3`: daemon boot fell
  `2,867.3 → 2,049.0 ms` (`createPaseoDaemon` `648.1 → 207.0 ms`), and `checkoutDiff` fell
  `144.5 → 48.2 ms` p50 (`3.00×` faster, byte-for-byte identical JSON).
- **Lazy-loaded daemon boot modules (`b2a4ba8d2`)**: defer `@getpaseo/highlight` (`69 → 0`),
  `@getpaseo/client` (`52 → 0`), `@modelcontextprotocol/*` (`97 → 0`), and
  `@agentclientprotocol/sdk` (`12 → 0`) behind cached static-specifier dynamic imports. On
  Node `v24.22.3`, cold `bootstrap.js` import dropped `-328` modules (`2,060 → 1,732`),
  `-1.03 s` wall (`3,165.9 → 2,131.2 ms`), and `-69 MB` RSS (`270.8 → 201.6 MB`; RSS delta
  `227.1 → 158.2 MB`).

Verified quiet-host `v0.22.4-7` vs `v0.22.4-3` and Node `v24.22.3` (alternating p50):

- CLI: `--version` `12.20 ms` (`8.13×` Node), `--help` `15.70 ms` (`6.06×`), `ls --json`
  `26.97 ms` (`6.04×`).
- Daemon: cold start `1,243.7 ms` (`4.71×` Node wall / `6.41×` less CPU), idle RSS
  `162.6 MB` (`2.92×` smaller than Node), post-workload end RSS `191.3 MB` (`3.14×`
  smaller).
- HTTP, WS, and git: 2.52 MB Brotli serial `1.51 ms` (`5.92×` Node, `20.3×` less CPU) and
  `c=8` `260.9 rps` (`627 MB/s`, `2.77×` Node); WS connect `8.19 ms` cold / `4.38 ms` warm
  (`1.85×`/`1.68×` Node); WS `getDaemonStatus` (`c=16`) `1,373 rps`; `checkoutStatus`
  `15.02 ms` (`1.45×` Node); `checkoutDiff` `54.30 ms` (`12.50×` `v0.22.4-3`, `8.89×` Node).
- Isolated release verification passed all checks (8/8 CLI replay, daemon/builtins/web-UI/
  terminal-restart, lazy `/mcp` and `/_internal/mcp/agents` parity, 15/15 `agent logs
  --follow` `EPIPE`, 100/100 `10×10` CLI burst, 600/600 TCP+Unix WS bursts, 6/6
  `GIT_LITERAL_PATHSPECS=1` diff, 3/3 concurrent terminals across restart, interrupted
  terminal-worker copy recovery, 0 launcher/import warnings).

`v0.22.4-8` adds:

- **Porffor patch `22` & patch `21` Zod v4 `-O2` fix (`d7bdb34`)**: defer `uv_default_loop()`,
  non-eager runtime globals, and `Intl` (`I$init()`), and elide hoisted-const lazy module
  stubs (`--version` `9.29 ms` median / `8.15 ms` min, `--help` `12.32 ms`, `-29` syscalls,
  `0` `io_uring_setup` / `epoll_create1`); narrow patch `21`'s Zod `-Oz` glob off hot
  `zod/v4/core` and `zod/v4/classic` to keep inbound WS validation at `-O2`.
- **Round-4 daemon boot & SQLite startup (`maci0/paseo@f148411b0`)**: defer `464` more
  eager boot modules (`1,732 → 1,268`: `undici`, `ajv`, `qrcode`, `markdown-it`, `node-pty`,
  `voice`, `terminal`); fresh `openDaemonDatabase` `-22.4%`, warm `Agent storage
  initialized` `-43.3%`; stay on SQLite's on-thread WAL checkpoint under Porffor (skipping
  the doomed eval-worker spawn and CI-path warning); single-read buffer reuse in
  `preparePorfforTerminalWorkerRuntime`, content-addressed write skip in `opencode/bridge`,
  and earlier background terminal-worker launch overlapped with daemon keypair loading.

Verified quiet-host `v0.22.4-8` vs `v0.22.4-3` and Node `v24.22.3` (alternating p50; full
3-way table, 12-decade sweeps, and physical-floor breakdown in
[performance.md](performance.md#paseo-v0224-8)):

- Binaries: `134.91 MB` total across the 5 native executables vs `145.17 MB` in `v0.22.4-3`
  (`-7.1%`; `paseo` `30.51 MB`, `paseo-daemon` `6.52 MB`, `paseo-worker` `84.81 MB`,
  `paseo-speech-worker` `6.36 MB`, `paseo-terminal-worker` `6.72 MB`), with `.rela.dyn`
  `1,344 B` vs `3.53 MB` (`-99.96%`).
- CLI: `--version` `9.17 ms` (`8.30 ms` `wait4` median, `169` syscalls, `0`
  `io_uring_setup` / `epoll_create1`; `5.72×` `v0.22.4-3`, `10.15×` Node), `--help`
  `12.26 ms` (`8.26×` Node), `ls --json` `24.56 ms` (`6.90×` Node), `daemon status`
  `45.88 ms` stopped / `55.69 ms` running (`6.79×`/`6.36×` Node).
- Daemon: cold start `1,237.0 ms` p50 / `1,133 ms` min (`4.71×` Node wall; `1,060` vs
  `7,320 ms` CPU, `6.91×` less; `28,262` vs `143,942` minor faults), stop `134.27 ms`
  (`3.61×` Node), idle RSS/PSS `144.86 / 137.71 MB` (`3.27×`/`2.32×` smaller than Node),
  end RSS/PSS `166.77 / 159.80 MB` (`3.55×`/`2.69×` smaller).
- HTTP, WS, git, and `fs.watch`: 2.52 MB Brotli serial `1.60 ms` / `90 ms` CPU (`6.99×`
  rps, `31.0×` less CPU than Node) and `c=8` `291.2 rps` (`699.9 MB/s`, `70 ms` CPU;
  `2.43×` Node, `22.0×` less CPU); `/api/health` `c=8` 10K sweep `8,318 rps` (`1.73×`
  `v0.22.4-3`, `1.07×` Node); WS connect `8.40 ms` fresh-daemon 1st / `5.67 ms` warm
  (`1.60×`/`1.72×` Node); WS `c=16` `getDaemonStatus` `2,104.9 rps` (`10.53 ms` p95, `2.67×`
  Node) and `fetchAgents` `4,860.9 rps` (`1.31×` Node); `checkoutStatus` `14.03 ms` (`1.76×`
  Node), `checkoutDiff` `46.23 ms` warm / `249.7 ms` 1st cold (`14.89×` `v0.22.4-3`,
  `10.61×` Node), `checkoutCommit` `75.27 ms` (`1.30×` Node); `fs.watch` 1,000-dir idle CPU
  `70 ms` over 10 s (`0.7%`, `2.14×` less than Node) and `52.61 ms` change latency (50 ms
  debounce floor).
- 12-decade scaling (`scripts/porffor-scale-report.py`, all fits `R²_log ≥ 0.92`) and
  physical floor: Porffor `-O2` reaches `436 MB/s` (`1.50×` Node) on `JSON.stringify` at
  100 MB (Node hits V8's 512 MiB string cap) and beats Node on `fs.readFileSync` at `≤1 MB`
  (Node leads at `≥10 MB`). Every measured axis sits near its physical or contract floor
  (`ld.so` + 12 `.so` init `5.38 ms`, raw `git` exec `~30–35 ms`, 50 ms `fs.watch`
  debounce, loopback copy, and the 21-plugin/terminal-worker readiness gate); no `>5–10%`
  gain remains without architectural rewrites or parity/safety trade-offs.
- Isolated release verification passed all checks: archive + `tp-linux-x64` SHA-256 and
  install, `strace` (`0` `io_uring_setup` / `epoll_create1`), 8/8 CLI replay,
  daemon/builtins/web-UI/terminal-restart, daemon log audit (5 files / 4,288 lines: `0`
  WAL-checkpointer, `/home/runner/work/`, launcher, or lazy-import errors), 15/15 `agent
  logs --follow` `EPIPE`, 100/100 `10×10` CLI burst, 600/600 TCP+Unix WS bursts,
  `GIT_LITERAL_PATHSPECS=1` diff suite, interrupted terminal-worker copy recovery, `/mcp`
  and `/_internal/mcp/agents` checks, and headless Chrome Playwright Web UI (`HTTP 200`,
  `0` page/console/HTTP errors, `/ws` connected, live xterm terminal prompt).

## Single-submodule unification

2026-12-25. `turbopaseo` now tracks a single `paseo` submodule on `maci0/paseo`
(`0.22.4-bun`, pinned at `c0eccaaa281b7118cf1e9e1b74e6c5603a8a390c`), sharing the same
branch as `maci0/paseo-bun`. All Porffor runtime changes live directly in that branch
gated on `process.versions.v8 === "0.0.0"`, removing `work/paseo` and
`patches/porffor-paseo/`. Only `patches/porffor/` and `patches/porffor-node-modules/`
remain in this repository.

## Paseo v0.22.4 rebase

2026-12-24. Earlier dual-submodule layout pinned `c0accf5796c054f3c5a7efb20db2e85ea9af049e`, 647
upstream commits after v0.20.1. The source patch has two layers:

- **Porffor changes** (36 files), merged by hand onto the new code.
- **Shared performance changes**, taken from Paseo Bun `0.22.4-bun.2` at
  `99b3d4dbbea09e858c3a67832aebf849bd9c7e87`. They cover the files the v0.20.1 patch
  already changed, plus the helpers those now import. Newer optimisations in the
  Bun versions of these files grow the patch from 16,000 to about 43,000 added lines.
  Bun AOT, desktop packaging, latency probes, and the newer file explorer and
  session store changes stay out.

Changes the new release needed:

- The native plugin registry gains `mistral-vibe-provider` (21 built-ins).
- Upstream's validator generator now deduplicates and initialises lazily. It runs once
  per batch of 24, giving 13 modules of at most 608 KB with no run-time code
  generation, and exports the type that the index module has to name.
- Upstream installs its `zod-aot` fork from a tarball URL, which npm 12 refuses by
  default. `make porffor-deps` passes `--allow-remote=root`; the lockfile hash still
  applies.
- Seven files changed by the v0.20.1 patch no longer exist upstream, so those edits are
  gone: the old sidebar, agent list and sessions screens, with their tests.

Verified under Node 26: typecheck of every package in the patch, lint and format of all
353 changed source files, and the unit tests beside them, compared with untouched
v0.22.4 on the same host. The client and app tests pass. On the server, 49 of 65 files
passed in the first run and the other 16 were rerun on both trees. No test fails here
that passes upstream. The same four tests fail on both: one in `bootstrap.smoke`, two in
`plugins/builtin` and one in `workspace-directory`. Four files (`plugins/compiler`,
`plugins/runtime`, `checkout-git`, `directory-suggestions`) reached the 15-minute limit
on both trees with every completed test passing or, in one case, passing on a longer
retry. One protocol test that runs `tsc` exceeds its fixed 30 s limit on both trees on
this loaded host.

### Native verification

Porffor moved to alpha 28 (`728a70c`) the same day. Linux x64 binaries built with
`-O2` passed, without Node on the daemon's path:

- the eight recorded CLI cases;
- `porffor-daemon-check.py --builtins --terminal-restart`, twice: start, status, agent
  and provider listing, all built-in plugins, a terminal kept across a daemon restart,
  and shutdown;
- the PTY, bcrypt, terminal wire, SQLite, signal, stream, regular expression and Silero
  VAD checks;
- Paseo's stale-lock, ephemeral-port and Cursor tests driven through the native CLI.

The smoke checks also pass on Ubuntu 24.04 with OpenSSL 3.0.13 and libuv 1.48.

Paseo v0.22 connects the local CLI through a private Unix socket and hands accepted
sockets to its HTTP server with `emit("connection")`. Porffor's HTTP server is built on
uWebSockets and ignores that, so every local command timed out. On Porffor the socket
now has its own HTTP server, which forwards requests and upgrades. The directory and
socket permissions and the readiness check are unchanged.

Known gap: SQLite's checkpoint worker runs from a source string, which Porffor cannot
do. Paseo logs a warning and checkpoints on the daemon thread.

The installed release archive was then checked further on the development host:

| Check | Result |
| --- | --- |
| Full CLI suite | 50 of 52 pass. `44-usage` installs an external plugin and `46-daemon-terminal-worker-upgrade` cannot find `node-pty` in its own npm install. Both also fail on Node here, `44-usage` for a different reason. |
| Browser app, 37 Playwright spec files | 352 tests pass. Most ran before the last two fixes below (validator, Claude command); five files were rerun after them. Four fail because they install an external plugin. One redraw-rate test fails about one run in three, on Node too. Two skip and three did not run after a failure. |
| Claude (Haiku) | Run, follow-up, tool use, permission allow and deny, stop, resume after a daemon restart, `--output-schema`, and a `["node", "cli.js"]` command. |
| OpenCode | Run and follow-up. |
| Codex | Starts and reports provider errors. No completed turn: the account was at its usage limit. |
| Relay | Paseo's end-to-end test against a local relay, 2 of 2. |
| Speech | Piper to Whisper round trip. |

These runs found five native faults, all fixed in the Paseo patch:

- File and folder search returned nothing, because its worker runs from a source string.
  The calls now use the daemon's own thread pool, where each stuck call holds one thread.
- `paseo run --output-schema` failed, because ajv generates code. Porffor builds use an
  interpreting validator, tested against ajv. OpenCode structured output and MCP clients
  use it too, but were not run natively.
- `agent logs --follow` and `agent attach` did not stop when their reader closed stdout.
- A Claude command of `node` or `bun` made the worker launch itself.
- Installing an external plugin started a second daemon in the same home. It now fails
  with an error saying that only built-in plugins are supported.

The [release workflow](https://github.com/maci0/turbopaseo/actions/runs/51597967634)
passes on Ubuntu 24.04. Its first run failed because Porffor's TLS and UDP code needed
OpenSSL 3.3 and libuv 1.49; compiler patch 08 now covers both.

Later testing found three faults in the published v0.22.4 archive, fixed in v0.22.4-1:

- `fs.watch` re-read every watched folder 20 times a second. With a 693-folder
  repository open, the daemon used about a full core. With 1,063 folders, watcher setup
  timed out and Paseo fell back to slower polling. Compiler patch 13 uses libuv instead.
  Recursive watches, which Paseo uses on macOS and Windows, still poll.
- The Paseo patch had dropped the removal of an interrupted terminal-worker copy, which
  could stop new terminals from starting.
- With `GIT_LITERAL_PATHSPECS` set in the daemon's environment, the diffs of committed
  files came back empty.

Side-by-side checks of `v0.22.4-1` against `@getpaseo/cli@0.22.4` confirmed those three
fixes and matched on CLI help (35 top-level, 28 subcommands), replay cases, config,
daemon lifecycle/signals, password auth, owner Unix socket HTTP/WS, built-in plugins
(21/21), external-plugin rejection, `EPIPE`, git status/diff/commit/branch, `fs.watch`
(0.00% idle CPU on 930 dirs), terminals across restart, HTTP/WS/Brotli assets,
`directory_suggestions_request`, SQLite persistence, speech worker shutdown, and `tp`.
Subschema `$id`, `$anchor`, and relative `$ref` resolution in `json-schema-validator.ts`
is fixed for `v0.22.4-2` (79/79 assertions match `ajv`). Deeper parity testing (git
binary/large/rename/delete/empty repo, WS multi-client/ping/128 KB payload, HTTP methods
and path traversal, 20× malformed HTTP FD-leak check, 12-level/unicode/1050-file search,
speech VAD PCM frames, 40× soak, projects, `worktree-include`, schedules, scripts,
file download tokens, MCP endpoints, mock agent lifecycle, concurrent CLI bursts, and
headless Chrome web UI) found two Porffor runtime bugs, fixed for `v0.22.4-3`:

- Concurrent HTTP→WS upgrades could close newly accepted sockets with `1006`/`EPIPE`:
  `porf_uws_detach` called `dup()` and closed `orig_fd` while libuv deferred
  `EPOLL_CTL_DEL`, leaving a zombie epoll entry. Patch 14 deletes `orig_fd` from epoll
  before closing and recycles `conn` after `us_socket_close` (`1800/1800` burst checks
  pass across TCP and Unix sockets).
- `agent logs --follow` hung when stdout closed after prior output: under glibc `_IOLBF`,
  `fwrite` could return `n` after `write(1, ...)` failed with `EPIPE` while `fflush`
  returned `0`. Patch 07 flushes stdio first and writes via `write(2)` so `EPIPE` always
  reaches `'error'` listeners (`20/20` first-write and subsequent-write checks pass).

Remaining minor differences: raw malformed HTTP requests hang under uWebSockets instead
of returning `400 Bad Request` (no FD leak), and Porffor omits JS stack traces and uses
shorter `JSON.parse` error text on CLI errors (the WAL checkpointer warning with the
build host path is resolved in `v0.22.4-8`).

[ugit](https://github.com/maci0/ugit) 0.5.0 cannot replace git under Paseo yet. Commits can
silently leave out edits ([#1](https://github.com/maci0/ugit/issues/1)) or remove submodules
([#15](https://github.com/maci0/ugit/issues/15)). Its issues 1 to 27 cover the
differences found that its docs do not list.

Not checked: Copilot, Pi and Gemini, which are not installed here, and the scheduled
Porffor update workflow.

To run Paseo's browser tests against a native daemon, set `PASEO_TEST_DAEMON` to the
absolute path of `paseo-daemon`.

## Paseo v0.20.1 rebase

Both submodules pin `ccec0727196aa4790a681349656ac01bdd51100e`.
The Porffor and performance patches apply cleanly to that release.

The port includes the shared performance changes from
[Paseo Bun revision 27](https://github.com/maci0/paseo-bun/tree/f256a32) at
`fcf43fb0787ef0f3ff2a0d39d7afc39a280f021f`. The terminal frame decoder uses
incremental buffering with the Porffor V8-compatible codec.

## Paseo v0.20.0 rebase

The v0.20.0 port pinned upstream commit `9859141ab5edeee07ab516303b527d9da64e7d6a`.
The source patch carries the Porffor changes directly against that release,
keeping the new upstream provider, authentication, and daemon APIs without the
scriptc fork's compatibility edits. The native registry covers all 20 upstream
built-ins.

The patch applies to a pristine release checkout. The server and CLI
typechecks and 40 focused protocol, authentication, and terminal runtime
tests passed. The native CLI and supervisor linked, and the CLI matched all
eight recorded Node cases. Porffor generated C for the complete daemon
worker. A full native daemon lifecycle run and full suite verification for
this release remain open.

The terminal worker uses the compatible V8 binary codec on Porffor.
Twelve codec tests passed against Node's serializer. The v0.20.0 Node
client authenticated with the real Porffor terminal worker, created
a shell, captured its output, and shut it down.

Run `make porffor-parity-check` after building the installed binaries.
It checks CLI transcripts against Node, exercises terminal retention and
shutdown without Node on the daemon's runtime path, and runs the
upstream ephemeral-port and Cursor ACP fixtures through the native CLI.
Use `PORFFOR_TEST_CLI` to point at another installed candidate.

Run `make porffor-cli-suite` to invoke the upstream local CLI suite.
The test runner forwards the installed executable to the shared CLI and
daemon helpers. Tests that construct their own installation or process
fixture still use that fixture. Run the same upstream suite without
`PASEO_TEST_CLI` for the Node baseline.

On Linux, the build links a Porffor speech worker and packages the Sherpa C
API and ONNX Runtime beside it. The daemon launches that executable and
reuses Paseo's existing speech worker messages. Run `make
porffor-speech-check` after the worker build to create a real Silero
session, send PCM over IPC, close the session, and check worker shutdown.
Set `PORFFOR_SPEECH_MODELS` to the installed models directory to synthesize
speech with Piper Alba and transcribe the PCM with Whisper Tiny English. The
VAD lifecycle and this round trip passed with both the test process and the
staged Linux speech worker running as native executables. This check also
caught Porffor's `mkdtemp` returning NUL bytes in place of the directory it
created. The compiler patch returns the actual path.

The Linux archive uses the Web UI from the checksum-pinned upstream
v0.20.0 server release. `make porffor-web-ui` extracts those browser assets
beside the daemon. To package a local browser build, run Paseo's
`npm run build:daemon-web-ui` and set `PORFFOR_WEB_UI_DIR` to the resulting
`packages/server/dist/server/web-ui` directory.

Porffor's synchronous `node:sqlite` binding uses the system SQLite library
(`libsqlite3.so.0` on Linux). `make porffor-sqlite-check` verifies bindings,
transactions, iteration, and persistent read-only reopen. The native Paseo
database layer also passed a real migration, write, close, and reopen.

## Record and replay

Use the same Paseo commit and dependency lockfile for the Node baseline and
the Porffor build ([build instructions](../README.md#porffor-port)). Record with the
built Node CLI and replay with the Porffor binary itself.

```sh
set -e
make porffor-deps
make porffor-cli
(cd paseo && npm run build --workspace=@getpaseo/cli)
recording=$(mktemp)
trap 'rm -f "$recording"' EXIT
python3 scripts/porffor-replay.py record "$recording" paseo/packages/cli/bin/paseo
python3 scripts/porffor-replay.py replay "$recording" builds/porffor/paseo
```

Each run starts with an empty temporary home. The replay compares exit
status, stdout and stderr bytes, and the presence and contents of
`config.json` after each case. Only the temporary home path is normalized.
Record again only when the pinned baseline changes, and review baseline
differences before accepting them. Replay returns a failing exit status when
any case differs.

## v0.15.4 evidence and completion

| Behavior | Evidence |
| --- | --- |
| CLI startup and discovery | Native binary passed Paseo's foundation test and matched the recorded version, help, daemon help and unknown-command cases. |
| Local config and daemon absence | Native binary matched the recorded daemon status and config set, get and unset cases, including config writes. |
| Installer | Native `tp` passed an isolated local archive install, status, launch and removal check. |
| Daemon lifecycle | The native CLI and supervisor started the real worker, served status and listing requests, restarted the worker and shut down cleanly. A rebuilt CLI and a worker selectively relinked with the bcrypt fix also passed upstream password-protected status. |
| Terminals and built-in plugins | The terminal retained real shell output across a daemon worker restart. All 13 built-in plugins loaded during the installed daemon check. |
| Provider execution, external plugins, relay and speech | Native parity remains open. |

Extend the recordings as native components become usable. Record the CLI
results, protocol responses and persisted state from isolated daemon sessions.
Use local fixtures for external side effects and capture what they receive.
Cover both successful operations and intentional errors, and link each covered
behavior to its recorded case or upstream test.

The completion gate is a clean replay, the full pinned Paseo suite, and
end-to-end tests that exercise the shipped native CLI and daemon. Run the
original suite with `npm test` in `paseo` for the baseline. Exercise the
same CLI and daemon scenarios with the Porffor artifacts and verify that the
test processes use those artifacts. For a focused native check, run
`python3 scripts/porffor-daemon-check.py /path/to/installed/paseo`. It uses
an isolated home and checks daemon readiness, status, agent and provider
listing, and shutdown. `--terminal-restart` also verifies that a real shell's
output is retained during a daemon worker restart. The native gate also
requires zero runtime fallbacks to Node or scriptc and zero stubs. The
default-built CLI matched the eight initial recordings, and changing one
recorded result made the replay exit with status 1. The full suite has yet to
pass with Porffor.

The initial Node CLI unit run on the pinned tree reported 358 passes, 18
failures and one skip. The command classification and endpoint description
fixes brought their two focused suites to 26/26. The initial run also found
daemon lifecycle timeouts and plugin scaffold failures in the CLI-only
dependency install. Those results still need a full workspace rerun.

## Native build and packaging constraints

The first native worker build was killed at the environment's 16 GiB memory
limit while compiling C. The validator generator now emits batches of 24
validators, retaining the existing export names and dispatch table. In the
CLI C output, the largest validator unit fell from roughly 70 MiB to
16 MiB. This is translation-unit size, not the finished worker's peak memory
or runtime behavior.

The sibling worker launch follows the process and asset layout used by
[paseo-bun](https://github.com/maci0/paseo-bun/blob/main/docs/bun.md).
Porffor's pinned runtime lacks Node-API addon loading and accepts only
compile-time-known code in `node:vm`. Terminal and plugin parity therefore
require explicit coverage of PTY I/O, resize, shutdown, and the installed
plugin lifecycle. A passing supervisor fixture covers IPC and process
launch, with the full server behavior still to verify.

The split validators passed all 879 protocol tests with
`npm test --workspace=@getpaseo/protocol -- --maxWorkers=1 --testTimeout=15000`
under Node. The serial retry accommodated cold imports while the native
compiler was active.

The split worker subsequently linked on Linux x64 in 17 minutes 14 seconds.
The build used `-O0 --compress-data`, with C compiler parallelism adjusted
between one and four processes. A smoke test copied the native CLI,
supervisor, and worker into a fresh directory and launched `paseo daemon
run` from an isolated home. The CLI saved the listen setting, launched the
supervisor, and the supervisor spawned the real worker. The worker exited
with status 1 before readiness because its computed `require("undici")`
targets an unlinked package. The complete suite remains blocked on daemon
startup.

A static Undici probe initialized Porffor's built-in compatibility module,
whose dispatcher stores options without applying them to fetch. Importing
the actual Undici package by its entry path compiled and linked, then
failed at runtime with `ReferenceError: MessagePort is not defined`. The
proxy behavior remains part of the parity gate.

The network patch removes the computed Undici load. On Porffor, the
runtime fetch hook uses Paseo's existing CONNECT proxy agent and bypass
rules; on Node, Paseo still configures the Undici dispatcher. A
native probe passed a real loopback fetch and observed the expected CONNECT
request at a local proxy. All 22 Paseo network tests passed under Node, and
the daemon typecheck passed. A full worker rebuild is needed to verify the
next startup stage.

The native terminal build uses a sibling executable and the existing
`forkpty` shim through Porffor FFI. It polls PTY output on the JavaScript
thread and reuses Paseo's authenticated socket and frame protocol.
The vendored xterm sources replace the browser-oriented npm bundles
after one of those bundles crashed during native initialization.
`make porffor-pty-check` exercises a real shell, input, output, window
resize, and exit. The detached native terminal worker also passed an
authenticated wire probe that created a shell, captured its output, and
shut the worker down. Terminal retention across a full daemon restart
and worker upgrade remains open.

The public [dsh-bun project](https://github.com/evinelias/dsh-bun) replaces
incompatible addons at the FFI boundary and preserves Node-compatible API
contracts around its runtime changes. Paseo Bun applies the same approach
with an executable-relative distribution, worker dispatch, and isolated
archive tests. This port uses separate executables for the same dispatch
boundaries. Its next distribution checks cover assets outside the source
checkout, detached terminal continuity, and the absence of Node or Bun on
the runtime path.

The next worker hit two Porffor runtime faults during initialization. Traces
found the collector reading a closure environment past the allocation bounds,
and `RegExp.source` reading and escaping UTF-16 patterns as bytes before
LinkifyIt recombined them. The port now carries a closure scanner bounds guard
and a Unicode regex source fix. The standalone native LinkifyIt reproducer and a
Unicode regex round trip passed with regenerated builtins. The full worker
with both changes and the native terminal launcher still needs a complete
startup run.

The Porffor launcher now stages a versioned copy of the terminal executable,
PTY library and shell integration under the Paseo home. It reuses the same
atomic copy and pruning logic as the Node worker. The eight runtime copy
tests passed with the standard build umask. The real native terminal wire
check also passed from a staged copy after its original distribution was
moved aside.

`make dist` now builds a Porffor candidate archive with the CLI,
supervisor, daemon worker, terminal worker, PTY library and runtime
assets. The layout follows the executable-relative approach from
Paseo Bun and the public dsh-bun sidecar build. Archive generation,
SHA-256 verification, and the extracted CLI version passed using the
available binaries. A native version probe also resolved the version
from metadata beside its executable. The archive is a candidate until the
real daemon and the full parity suite pass.

The rebuilt native worker passed the earlier initialization faults and
launched the real terminal executable. The installed-daemon smoke test
then exposed an OpenCode bridge lookup under the compiler checkout. The
port now resolves the prebuilt bridge and its v2 files beside the
executable and routes built-in plugins to the existing static registry.
With those paths selected in a selective native relink, bootstrap
initialized agent storage, registered the MCP route, and bound the main
HTTP socket. A TypeError during the post-listen initialization still
prevents the supervisor from reporting readiness.

The post-listen exception arose while Paseo initialized WebSocket runtime
metrics: Porffor's `node:perf_hooks` did not export `monitorEventLoopDelay`.
The compiler patch adds an unreferenced timer and a bounded delay histogram.
The native probe `make porffor-event-loop-delay-check` captured a deliberate
stall and verified that disabling and resetting the monitor work. Full
daemon readiness still needs verification with the rebuilt runtime.

A diagnostic relink with the metrics initialization bypassed loaded all
13 bundled plugins and served CLI status, agent listing, and provider
listing. A later metrics callback surfaced a missing `process.uptime()`.
The port now exposes elapsed time using the monotonic clock. The timed
native smoke check verifies both uptime and the stall histogram.

The installed lifecycle check also showed POSIX `SIGTERM` killing the
supervisor directly, because Porffor did not dispatch process signal events.
The runtime patch queues libuv signal events for JavaScript. A focused
native probe confirmed SIGTERM delivery, removal of a once listener, and
natural exit when only a signal listener remains.

The pinned workspace's Node `npm test` run hit its 15-minute limit in
the server unit suite. Before that limit it reported missing Expo
dependencies, SDK boundary failures, and additional client, protocol,
and server failures. The focused serial protocol run passed all 879
tests. The full native suite remains open.

The signal-aware native supervisor and the diagnostic worker passed the
installed checks for startup, status, agent listing, provider listing,
and clean shutdown. A separate CLI run opened a real PTY, wrote a marker
in the shell, restarted the daemon worker, and captured the marker from
the same terminal afterward. The diagnostic worker bypassed the event-loop delay monitor. The next
full worker build included both metrics APIs and the versioned terminal
launcher. Paired with the signal-aware supervisor, it passed the
extended installed check with Node, Bun, and scriptc absent from
`PATH`. The Linux x64 candidate archive made from that set passed
its checksum and contents checks.

The upstream CLI lifecycle harness now takes
`PASEO_TEST_CLI` as an absolute path to the native CLI. For example,
from `paseo/packages/cli` run:

```sh
PASEO_TEST_CLI=/path/to/paseo ../../node_modules/.bin/vitest run --maxWorkers=1 \
  src/commands/daemon/lifecycle.e2e.test.ts \
  -t 'removed flags|empty explicit selectors|local status uses the credential'
```

The first run passed the removed-flags and empty-selector cases. The
authenticated local status case reached its 60-second test timeout
while the native worker build was running.

The focused bcrypt probe found that Porffor's numeric-salt overload
throws. Paseo now generates the salt explicitly, keeping its
existing cost of 12. All 13 Node authentication tests passed with this
change. The native probe verified a Node-generated low-cost hash, and
the native cost-12 hash exceeded 35 seconds. Password authentication
performance remains a parity blocker.

A standalone `-O2` build hashed and verified an interoperable cost-12
password in roughly eight seconds per operation. Optimizing only the
bcrypt C unit in the complete worker did not bring the upstream
password-protected status test within its original deadline.

The bcrypt hot loop now runs its original Feistel rounds as native
32-bit operations. Salt generation, work factor, password handling, and
hash verification remain with bcryptjs. `make porffor-bcrypt-check`
passed cost-12 Node interoperability vectors for ASCII, Unicode, and
embedded NUL, plus asynchronous verification of a generated hash.

The selective daemon relink successfully authenticated the password
and processed hello just after the CLI's 1.5-second handshake deadline.
The Porffor status command now allows five seconds for a password
handshake and keeps the 1.5-second status RPC deadline. The
rebuilt native CLI passed the upstream password-protected status case
with a worker selectively relinked with the native bcrypt function.
The same worker accepted a correct password and rejected an incorrect
password through a native agent-list request. The pinned TypeScript
compiler passed both server and CLI typechecks.

The final candidate passed all three selected upstream CLI lifecycle
cases in one run. It also passed the extended installed terminal
restart and shutdown check with no Node, Bun, or scriptc on `PATH`.
The Linux x64 archive checksum passed, and its extracted CLI reported
Paseo 0.15.4. The archive uses the selectively relinked bcrypt worker.
