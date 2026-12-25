# Porffor research

Checked on 2026-12-24. "Source" means read in the compiler's code at the named
commit; "measured" means run on this machine; the rest links to the page it came
from. The experiments that follow from this are in the
[roadmap](porffor-roadmap.md).

## Project status

| Fact | Value | Basis |
| --- | --- | --- |
| Our pin | The latest release, in `porffor-revision`. Until 2026-12-24 it was alpha 27, `09fd45a0` | [releases](https://github.com/CanadaHonk/porffor/releases) |
| Latest | `728a70c`, alpha 28, released 2026-12-16, 85 commits after the pin | [alpha 28](https://github.com/CanadaHonk/porffor/releases/tag/alpha-28), source |
| License | MIT | [repository](https://github.com/CanadaHonk/porffor) |
| Maintainers | The last 100 commits on `main` are all by CanadaHonk | GitHub API |
| Self-description | "alpha and still has a lot to do" | [porffor.dev](https://porffor.dev/) (undated) |
| Contributions | AI use must be disclosed, and PR descriptions and comments must not be LLM generated | `AI_POLICY.md` in the repository |

With a single maintainer and an alpha label, we still need an exact pin and our patches.
Search results that describe Porffor as a Wasm-first compiler without closures or GC
predate the July 2026 rewrite.

## How it compiles

JavaScript or TypeScript goes to Porffor's own IR, then to C, then through clang
(or `cc`). Nothing is interpreted or compiled at run time
([README](https://github.com/CanadaHonk/porffor),
[alpha post, 2026-07-16](https://honk.foo/porffor-alpha/)).

- Large programs are split into one C unit per module. Units are cached by content
  under `~/.cache/porffor/build/`, keyed by the entry path, and all of them
  recompile when a flag or the shared header changes (source, `compiler/index.js`).
  Two simultaneous builds of the same entry corrupt each other
  ([#507](https://github.com/CanadaHonk/porffor/issues/507)), and one new string
  can change every later unit
  ([#502](https://github.com/CanadaHonk/porffor/issues/502)).
- Porffor defaults to `-O3`. Split builds skip LTO, which the source says costs
  seconds per link for about 1% throughput.
- TypeScript is parsed directly and not type-checked. The January 2024 post on
  using annotations as optimisation hints
  ([types](https://honk.foo/porffor-types/)) predates the rewrite, and the current
  docs do not list its flags.

Build flags that matter here ([docs](https://porffor.dev/docs), undated, and
source): `-O0` to `-O3`, `-s` (strip), `-d` (debug), `--march=native`,
`--no-flto`, `-j=N`, `--compiler=`, `--musl` (static x64 Linux through Zig),
`--compress-data`, `--safe`, `--pgo`. `--pgo`, which the docs call experimental, builds,
trains by sending HTTP requests to the program, then rebuilds; `--pgo-gen` and
`--pgo-use` run those two builds separately.

Cross-compiling means emitting C with `porf c` and building it with `zig cc`.
Windows is supported only through WSL.

## Runtime

- **GC.** On by default since the July 2026 alpha. The May 2026 description of a
  400-line collector used only by HTTP servers
  ([GC post](https://honk.foo/porffor-gc/)) is out of date: the source has a
  nursery and a conservative scan.
- **Heap.** The arena reserves 4 GiB. Alpha 28 adds a hard limit of 2 GiB
  (`PORF_HEAP_LIMIT` in `compiler/render.js`); the pin has no such constant.
- **Closures.** A closure copies the variables it captures into an environment
  passed on each call ([closures](https://honk.foo/porffor-closures/), 2026-05-08).
- **Limits.** `eval`, `new Function` and `node:vm` run only strings known at build
  time. `Error.stack` holds only the message. Infinite recursion exits the process
  instead of throwing ([docs](https://porffor.dev/docs)).
- **Native addons.** Loading a `.node` file throws `ERR_DLOPEN_FAILED` (source,
  `runtime/node/module.js`). `node:ffi` works, and this port uses it for the PTY,
  Sherpa and SQLite.

Node API coverage claimed by the [docs](https://porffor.dev/docs) (undated):

| State | Modules |
| --- | --- |
| Works | `fs` 98%, `stream` 100%, `child_process` 100%, `https` 100%, `net` 88%, `http` 75%, `ffi` 100% |
| Partial | `events` 76%, `buffer` 86%, `process` 74%, `crypto` 61%, `zlib` 51%, `vm` 50%, `worker_threads` 38% |
| Missing | `sqlite`, `cluster`, `http2`, `inspector` (stub), the global `WebSocket` |

The project publishes per-feature Test262 figures (classes 99.1%, async functions
91.5%, Proxy 85.2%) but we found no current overall figure. It also claims that
76.8% of 1,295 popular npm packages match Node's output, without listing them.

## Published benchmarks

The author's numbers are for small programs: a 12.9 KB hello world starting in
0.63 ms ([Lambda post](https://honk.foo/lambda/), 2025-08-14), and a hello-world
server using a tenth of the memory of Node, Bun and Deno, which the post itself
calls "unrealistic" ([alpha post](https://honk.foo/porffor-alpha/)). None covers a
program of Paseo's size, so the measurements below matter more.

## Measured here

### Paseo v0.20.1 in CI

[Run 47966734234](https://github.com/maci0/turbopaseo/actions/runs/47966734234),
2026-12-08, one GitHub Linux x64 runner, installed archive against npm Paseo, same
web assets. The Porffor binaries were built with `-O0`.

| Workload | Node | Porffor | Porffor / Node |
| --- | ---: | ---: | ---: |
| `--version`, CPU | 52 ms | 32 ms | 0.62× |
| `ls`, CPU | 114 ms | 42 ms | 0.37× |
| `daemon status`, stopped, CPU | 901 ms | 3,505 ms | 3.9× |
| `daemon status`, running, CPU | 916 ms | 3,524 ms | 3.8× |
| Daemon start, CPU | 5.72 s | 9.54 s | 1.7× |
| Daemon stop, wall | 0.68 s | 3.60 s | 5.3× |
| Idle daemon, CPU over 10 s | 40 ms | 70 ms | 1.8× |
| Daemon process-tree RSS | 758 MB | 506 MB | 0.67× |
| HTML, CPU per 100 requests | 40 ms | 350 ms | 8.8× |
| Brotli asset, CPU per 100 requests | 2,410 ms | 1,460 ms | 0.61× |

| Binary (`-O0`) | C units | Build | Size |
| --- | ---: | ---: | ---: |
| CLI | 756 | 2 min 52 s | 121.6 MB |
| Supervisor | 185 | 25 s | 14.3 MB |
| Terminal worker | 234 | 1 min 1 s | 17.3 MB |
| Speech worker | 226 | 1 min 2 s | 16.1 MB |
| Daemon worker | 2,229 | 15 min 15 s | 313.6 MB |

Native wins where little JavaScript runs (short commands, memory, Brotli in C) and
loses where much of it runs.

### Optimisation level

Porffor's own `bench/` programs, compiled with the patched pin and clang; median
CPU of three runs. The host was shared, at a load average near 170, so use the
ratios, not the absolute times.

| Program | `-O0` | `-O2` | `-O3` | Node 26 | Size `-O0` / `-O2` |
| --- | ---: | ---: | ---: | ---: | ---: |
| `richards` | 674 ms | 103 ms | 105 ms | 75 ms | 650 / 332 KB |
| `object_get` | 2,851 ms | 292 ms | 294 ms | 97 ms | 372 / 194 KB |
| `json_stringify` | 26 ms | 5 ms | 5 ms | 48 ms | 511 / 280 KB |
| `string_methods` | 7 ms | 2 ms | 2 ms | 41 ms | 825 / 498 KB |

`-O2` used 3.5 to 10 times less CPU than `-O0` and halved the binary; `-O3` added
nothing. Node's time includes about 40 ms of start-up. The Makefile used `-O0` until this
measurement; [performance](performance.md) has the same comparison for Paseo itself.

### Paseo v0.22.4 to C

Alpha 27 with our patches, `-O0`, Node-hosted compiler with an 8 GiB heap limit.

| Entry | Result | Time | C output |
| --- | --- | ---: | ---: |
| CLI | compiled, 2.7 GB peak | 50 s | 122.9 MB |
| Supervisor | compiled | 9 s | 20.5 MB |
| Terminal worker | compiled | 10 s | 24.4 MB |
| Speech worker | compiled | 14 s | 22.2 MB |
| Daemon worker | compiled, 6.4 GB peak | 3 min 29 s | 311.9 MB |

### Moving to alpha 28

Alpha 28 fixed `mkdtemp` and `os.uptime`, so two patches are gone. It also changed inline
C to refer to variables as `${name}`; a patch in the old style still applies but no longer
compiles correctly. Each remaining patch was checked with a smoke program that fails on
unpatched alpha 28, except these, which have none: the GC scan bound, the `fetch` agent,
the member-expression walk and OpenSSL 3.0 support.

New in alpha 28: `import { Readable } from 'node:stream'` loses `Readable.toWeb`
([details](porffor-upstream.md#stream-web-adapters)).

`http.Server` ignores an emitted `connection` event on both alpha 27 and 28, so it cannot
serve a socket that another listener accepted.

## Open questions

- Whether the collector keeps a long-running daemon under alpha 28's 2 GiB limit.
- Why the idle daemon uses more than twice Node's CPU.
- Agent provider execution, external plugins and relay have never been checked
  natively ([port log](porffor-port.md)).
