# Porffor experiment roadmap

Written 2026-12-24 for Paseo v0.22.4. Porffor always tracks its latest release
(`make porffor-latest`), so no experiment may depend on staying on an old one.

Rules for every experiment:

- Change one variable at a time, with the same Paseo commit, compiler, host, web
  assets and `scripts/porffor-bench.py` arguments on both sides.
- Compare CPU time and medians. Take release numbers from the CI runner, because
  the development host is shared.
- A result counts only if the binaries under test pass `make porffor-parity-check`.
- Record the outcome in [performance](performance.md) or the
  [port log](porffor-port.md), including negative results.
- Use a separate `HOME` or run builds one at a time: concurrent builds of one entry
  share a cache directory.

## Done on 2026-12-24

| Experiment | Outcome |
| --- | --- |
| Native baseline | v0.22.4 links and passes the native checks, the CLI suite and 37 browser spec files locally, apart from external plugins. CI has not run it. |
| Optimisation level | `-O2 -s` is the default. `-O3` gained nothing measurable on Paseo. |
| Slow paths | `daemon status` fell from 3.5 s to 40 ms of CPU, start and stop now beat Node. Most of it came with v0.22.4, not `-O2`: `-O0` status already took 42 to 47 ms. |
| Latest Porffor | On alpha 28 with 12 patches. |
| Binary size | 144 MB for the five executables, from 483 MB. |
| Build time | One quadratic compile removed. |

Details are in [performance](performance.md).

## Order

| # | Experiment | Why now |
| --- | --- | --- |
| E1 | Release workflow on this branch | Confirms the local results on a clean machine |
| E4 | GC and heap soak | Alpha 28 has a 2 GiB limit |
| E7 | External plugins | The only feature known not to work |
| E8 | Send compiler patches upstream | Each merged patch is one less to rebase |
| E2 | Idle CPU and small HTTP responses | The two rows where Node is still ahead |
| E5 | Profile-guided build | Likely gain after `-O2`, experimental |
| E6 | More binary size | The daemon worker is 87 MB |
| E9 | Linux arm64 and macOS | Only Linux x64 is built |

## E1: release workflow

Run *Porffor release* on the rebased branch with `compare_performance` enabled. It builds,
installs, runs the parity and speech checks, and benchmarks against npm Paseo.

**Done when** it is green and its numbers are in [performance](performance.md).

## E2: idle CPU and small responses

**Question.** Why does the idle daemon use 75 ms of CPU in 8 s (Node: 30 ms), and 100 small
HTML responses 60 ms (Node: 40 ms)?

**Steps.** `perf record` the idle worker for a minute and separate timers from idle garbage
collection. For HTTP, compare Express with a bare `http.createServer`.

**Done when** each has a named cause and a fix or an upstream report.

## E4: GC and heap soak

**Question.** Does the daemon stay correct and bounded over hours?

**Steps.** In an isolated home, load a large catalog (10,000 agents and a long
timeline), then loop over listing, timeline reads, terminal output and web UI
requests. Sample RSS and CPU each minute. Compare with Node. Run one case that approaches 2 GiB and record how it fails.

**Pass if** RSS levels off, no request fails, and idle CPU stays under twice Node's.
A crash, or a heap that keeps growing, blocks a release.

## E5: profile-guided build

**Hypothesis.** A profile of real daemon work improves on plain `-O2`.

**Steps.** `--pgo` trains by sending HTTP requests to the program it built, and our
worker starts under a supervisor over IPC, so use `--pgo-gen` and `--pgo-use`
separately. Build an instrumented worker, train it with the benchmark's CLI and HTTP
workloads, rebuild, and measure workloads that were *not* in the training set. Needs
clang and `llvm-profdata`. Try the CLI first; it is smaller.

**Adopt if** it beats `-O2` by at least 10% on untrained workloads. It doubles the
build, so a smaller gain is not worth it.

## E6: more binary size

`-O2 -s` already took the five executables from 483 to 144 MB. Next, try `-Oz` for units
that never run hot, such as the protocol validators, and find out why the largest units are
linked; [#506](https://github.com/CanadaHonk/porffor/issues/506) reports unused runtime
modules being kept.

**Adopt** any step that costs under 3% CPU.

## E7: external plugins

Agents and relay passed on 2026-12-24 ([port log](porffor-port.md#native-verification)).
External plugins are compiled and evaluated at run time, which Porffor cannot do, so
installing one reports that it is unsupported.

**Question.** Is a sidecar JavaScript runtime for plugin processes worth its size?

**Done when** external plugins pass the four browser tests that install one, or the
README keeps listing them as unsupported.

## E8: send patches upstream

Five fixes are ready as branches with reproductions; see the
[drafts](porffor-upstream.md). A person has to write the pull requests and disclose the AI
use.

## E9: other platforms

Try Linux arm64 first, on a native arm64 runner: cross-compiling with `porf c` and
`zig cc` would also need libuv, OpenSSL and SQLite for the target. macOS follows,
starting with the PTY library and signal handling. Windows needs WSL today, so it is
out of scope.

## Not planned

- `--march=native`: the binary may not run on older CPUs.
- LTO: about 1% throughput, by Porffor's own comment, for a slower link.
- A Wasm build: Paseo needs processes, PTYs and sockets.
