# Porffor fixes to send upstream

Prepared 2026-12-24 against Porffor `728a70c` (alpha 28). Nothing here has been sent.

Porffor's `AI_POLICY.md` asks for three things: disclose AI use, including the tool and
how much it did; understand the whole change; and write PR descriptions and comments
yourself, because LLM-written ones are closed without review. The notes below are
facts to write from, not text to paste. The code and reproductions were written with
Claude Code, which has to be disclosed.

Each fix is one commit on its own branch, checked out under `.scratch/porf-up/`;
`fs-watch` is stacked on `process-signals`. Each reproduction in
`.scratch/porf-up/repro/` was compiled and run on untouched `728a70c` and on the branch.
Patches `14`–`22` are tracked in `patches/porffor/`.

| Branch | Reproduction | Node | `728a70c` | Branch |
| --- | --- | --- | --- | --- |
| `stream-web-adapters` | `stream.mjs` | `function` | `undefined` | `function` |
| `process-signals` | `signal.js` | `handled` | killed, exit 143 | `handled` |
| `regexp-source-utf16` | `regexp.js` | `true` | `false` | `true` |
| `stdio-write-errors` | `stdio.js`, stdout closed | `EPIPE` | nothing reported | `EPIPE` |
| `async-annotated-thenables` | `async.ts` | `ok` | `undefined` | `ok` |
| `fs-watch` | `watch.js` | 3 ms CPU | 675 ms CPU | 1 ms CPU |
| `uws-detach-close` | `verify.py` (30×10 bursts, 6 modes) | — | up to 41/300 failed (`tcp/rst`) | 1800/1800 passed |
| `lazy-tls-root-certificates` | `node:tls` import (median of 10) | — | 42.96 ms | 6.41 ms |
| `uv-posix-spawn` | 210 MB RSS spawn (50× PATH) | — | 8.52 ms (`clone` 4,689 µs) | 2.72 ms (`clone` 37 µs) |
| `gc-idle-nursery` | 30 MB live, 1.5 s pause | — | 5 `madvise` calls | 2 `madvise` calls |
| `http-fs-readfile-fastpath` | `readFileSync` 5.7 KB; `paseo-worker` `.rela.dyn` | — | 16.41 µs (8 syscalls); 2.19 MB | 10.73 µs (4 syscalls); 288 B + 12 KB `.relr.dyn` |
| `json-stringify-fastpath` | 89 KB diff payload | 444 µs | 2,533 µs | 373 µs |
| `uws-chunked-sendmsg` | 2.56 MB (40×64 KB chunks) | — | 1,745 writes, 3.81 ms/req | 935 writes (-46.4%), 3.55 ms/req |
| `compiler-cold-unit-size-and-lazy-init` | `porf_data_init` (11.06 MB); lazy `#mod_*` stubs | — | 43.4 ms (+5,460 minflt) | 23.3 ms (+2,733 minflt, -50%); -631 CLI / -825 worker |
| `runtime-node-lazy-globals-and-uv` | `paseo --version` / `--help` (n=20 vs `v0.22.4-7`) | — | 12.84 / 15.83 ms (198 syscalls) | 9.29 (min 8.15) / 12.32 ms (169 syscalls, 0 `io_uring_setup` / `epoll_create1`) |

Send `stream-web-adapters` first: it is a regression in the latest release and easy to
check. A search of open and closed issues found no report of the first four.

## `stream-web-adapters`

```js
import { Readable } from 'node:stream';
console.log(typeof Readable.toWeb);
```

- `import stream from 'node:stream'` works; only named imports lose the adapters.
- Cause: named imports of re-exports now load from their source module, so
  `runtime/node/stream.js`, which assigns `Readable.toWeb` and `fromWeb`, never runs.
- Fix: define them in `readable.js`, next to the class.
- The commit also adds `Writable.toWeb`, which is a feature. Consider splitting it out.

## `process-signals`

```js
process.once('SIGTERM', () => { console.log('handled'); process.exit(0); });
setTimeout(() => process.kill(process.pid, 'SIGTERM'), 20);
setTimeout(() => {}, 1000);
```

- Cause: nothing connects `process.on('SIGTERM')` to a signal handler.
- Fix: a `uv_signal_t` per signal name while it has listeners, unreferenced so that it
  does not keep the process alive. The loop waits in libuv instead of sleeping when
  only a JavaScript timer is pending, so a signal can interrupt it.
- Not tested: macOS, and two workers listening for one signal.

## `regexp-source-utf16`

```js
console.log(new RegExp('\u4e2d/').source === '\u4e2d\\/');
```

- Cause: the `source` getter reads and escapes every pattern as one byte per character.
  It only goes wrong when a two-byte pattern needs escaping.
- Fix: read and append with the pattern's own width.

## `stdio-write-errors`

```js
process.stdout.on('error', e => console.error(e.code));
process.stdout.write('x\n');
```

- Cause: `writeFd` ignored errors, and under glibc `_IOLBF`, `fwrite` can return `n` when
  `write(1)` fails with `EPIPE` while `fflush` returns `0` (dropping errors on writes after
  prior output).
- Fix (patch `07`): flush `stdout`/`stderr` first to preserve ordering, write via `write(2)`,
  return `errno` from `writeFd`, pass the error to the callback, and emit `'error'`.

## `async-annotated-thenables`

```ts
async function forward(p: Promise<string[]>): Promise<string[]> { return p; }
console.log((await forward(Promise.resolve(['ok'])))[0]);
```

- The array type triggers it: it works without the return annotation and with
  `Promise<string>`.
- Cause: the annotation, unwrapped from `Promise<T>`, is applied to the returned value,
  which may itself be a promise.
- Fix: ignore the annotation on async functions.
- A similar change, [#377](https://github.com/CanadaHonk/porffor/pull/377), was closed
  on 2026-09-07 because the maintainer thought `6398dff6` had already fixed it, and
  asked to be told if not. This array case still fails, so refer to that comment.

## `fs-watch`

- Cause: `fs.watch` runs a 50 ms timer that lists the folder and stats every entry, on the
  main thread. The reproduction watches 300 folders of 10 files for 2 s.
- Paseo's source has 1,063 folders. Watching them for 10 s took 9.98 s of CPU, against
  0.01 s with the fix and 0.02 s on Node.
- Fix: a `uv_fs_event_t` per non-recursive watcher. Recursive watches still poll.
- Not tested: macOS.

## `uws-detach-close`

- Cause: in `compiler/uwebsockets/porf_uws.cpp`, `porf_uws_detach` calls `dup(orig_fd)`
  and then `us_socket_close`, pushing `conn` to `free_conns` immediately. On Linux,
  `dup()` keeps the open file description alive so `close(orig_fd)` leaves the zombie
  entry in epoll while libuv defers `EPOLL_CTL_DEL`. When `accept4()` reuses `orig_fd`,
  the old socket's event closes the new connection (`1006`/`EPIPE`/`EOF_HANDSHAKE`).
- Fix: on `__linux__`, call `epoll_ctl(uv_backend_fd(loop), EPOLL_CTL_DEL, orig_fd, nullptr)`
  before `us_socket_close`, and push `conn` to `free_conns` after `us_socket_close`.
- Verified: 30×10 concurrent WS Upgrade+Ping+Close bursts across 6 TCP/Unix modes went
  from up to 41/300 failures (`tcp/rst`) to 1800/1800 passing.
- Not tested: macOS (`kqueue`).

## `lazy-tls-root-certificates`

- Patch `15` (`runtime/node/tls.js`).
- Cause: importing `node:tls` eagerly reads and parses `/etc/ssl/certs/ca-certificates.crt`.
- Fix: back `rootCertificates` with a `Proxy` over a lazily populated frozen array
  (`loadRootCertificates`), preserving `tls.rootCertificates === namedRootCertificates`,
  `Array.isArray`, `Object.isFrozen`, immutability, and `getCACertificates(...)` parity.
- Measured: `node:tls` import startup `42.96 → 6.41 ms` (median of 10, 6.7× faster; 0 cert
  files opened on import).

## `uv-posix-spawn`

- Patch `16` (`runtime/node/internal/uv.js`, `runtime/node/process.js`).
- Cause: libuv `< 1.53` on Linux spawns children with `fork()` (scaling with parent RSS),
  and `process.versions.uv` was hardcoded instead of reporting `uv_version_string()`.
- Fix: report `uv_version_string()` in `process.versions.uv`; on Linux glibc with
  `SYS_pidfd_open`, spawn via `posix_spawn`/`posix_spawnp` (`POSIX_SPAWN_USEVFORK`,
  `POSIX_SPAWN_SETSID`, `posix_spawn_file_actions_addchdir_np`, custom `env.PATH`,
  `socketpair` pipes) with `pidfd_open` + `uv_poll_t` reaping, falling back to `uv_spawn`
  for `uid`/`gid`, inherited stream handles, or `ENOEXEC`.
- Measured at 210 MB RSS (50× PATH / 50× abs): PATH spawn `8.52 → 2.72 ms` (3.1× faster),
  abs `8.79 → 2.70 ms`, parent `clone`/`clone3` `4,689 → 37 µs/spawn` (126× faster).
- Not tested: macOS, musl.

## `gc-idle-nursery`

- Patch `17` (`compiler/render.js`).
- Cause: idle GC ran after 1 s, nurseries shrank below 8 MB on `>16 MB` live heaps, and
  `porf_gc_discard_free_runs` called `madvise` on every 1-page free run (`min_run = 1u`).
- Fix: raise `porf_gc_idle_due` delay from `1000 ms` to `5000 ms`, enforce
  `min_nursery >= 8 MB` when `porf_gc_last_live_bytes > 16 MB` in `porf_gc_cycle` and
  `porf_gc_idle`, and raise `porf_gc_discard_free_runs` `min_run` to `128u` (`>16 MB` live)
  or `32u` otherwise.
- Measured (30 MB live, 1.5 s pause): `madvise` calls `5 → 2`.

## `http-fs-readfile-fastpath`

- Patch `18` (`runtime/node/http.js`, `runtime/node/internal/uws.js`,
  `runtime/node/internal/fs/binding.js`, `compiler/index.js`).
- HTTP: move `REQ_STATE`/`RES_STATE` defaults onto `I`/`R` prototypes (skipping per-request
  50-property `Object.assign`), gate `host` extraction in `uws.js` to `bufferBodies` apps,
  and skip `nextTick` in `U.end` when no `prefinish`/`finish`/`close` listeners or unread
  body exist (`c=8, n=4000` median `5,727 → 5,965 rps`, peak `6,215 rps`).
- `fs.readFileSync`: replace `fdopen`+`fread` slurp in `PORF_FS_READFILE` with `fstat` +
  `malloc` + `read()` loop (growing-buffer fallback for `st_size == 0` / non-regular fds):
  5,747 B file `16.41 → 10.73 µs` (1.53× faster), `8 → 4` syscalls/file (`-49.6%`, `0 fcntl`).
- Relocations: add `-fvisibility=hidden` and Linux `-Wl,-z,pack-relative-relocs` (`DT_RELR`,
  non-musl); `paseo-worker` `.rela.dyn` fell `2.19 MB → 288 B` + `12 KB` `.relr.dyn` (178×
  smaller).

## `json-stringify-fastpath`

- Patch `19` (`compiler/builtins/_internal_object.ts`, `compiler/builtins/json.ts`,
  `compiler/render.js`).
- Cause: two-pass `JSON.stringify` traversed `>4 KB` inputs twice, allocated `Object.keys`
  and number strings per node, and escaped strings char-by-char.
- Fix: single-pass growable C buffer (`porf_json_buf`, 4 KB inline stack pool, in-place
  Latin-1→UTF-16 widening, dynamic cycle stack, exception-safe `porf_json_pop`), zero-alloc
  `porf_num_to_buf`, LUT+`memcpy` escaping, and direct shaped-object/array C traversal with
  JS fallback (`__Porffor_json_serializeSlow`) for `toJSON`, getters, custom prototypes,
  index keys, `Proxy`, `JSON.rawJSON`, boxed primitives, and replacers.
- Parity fixes vs Node 24: single `toJSON` invocation on `>4 KB` outputs, wide Unicode
  `space` strings, and boxed `new String(...)` `space` (100% byte-for-byte identical across
  60+ differential cases).
- Measured (89.2 KB diff payload): `2,533 → 373 µs` (6.8× faster; 1.19× faster than Node 24
  at `444 µs`).

## `uws-chunked-sendmsg`

- Patch `20` (`compiler/uwebsockets/porf_uws.cpp`).
- Cause: chunked HTTP writes emitted `<hex>\r\n`, payload, and `\r\n` separately (2 write
  syscalls per 64 KB chunk).
- Fix: coalesce `>= 16 KB` plain-TCP chunked writes into one `sendmsg(..., MSG_NOSIGNAL)`
  scatter-gather call (`write_chunk_vec`), handing partial/backpressure tails to
  `AsyncSocket::write`, and mirror `HTTP_HEAD_ENDED` in `Slot`.
- Measured (2.56 MB = 40×64 KB chunks): `-46.4%` write syscalls (`1,745 sendto → 821 sendmsg`
  + `114 sendto = 935`), median wall `3.81 → 3.55 ms/req` (`-6.7%`).

## `compiler-cold-unit-size-and-lazy-init`

- Patch `21` (`compiler/index.js`, `compiler/render.js`, `compiler/modules.js`,
  `compiler/codegen.js`).
- Cold-unit `-Oz`: when `Prefs.O !== '0'`, compile large cold third-party/AOT units
  (`ws-outbound`, `claude-agent-sdk`, `packages_highlight_dist_*`, `lezer`, `codemirror`,
  `modelcontextprotocol`, `agentclientprotocol`, `node_modules_zod_v3_*`,
  `node_modules_zod_v4_locales_*`, `node_modules_zod_v4_mini_*`,
  `node_modules_zod_v4-mini_*`, `node_modules_zod_*json-schema*`, `node_modules_ajv*`,
  `node_modules_openai_*`, `node_modules_parse5*`) with `-Oz`, keeping hot `zod/v4/core`
  and `zod/v4/classic` at `-O2` (Paseo-specific glob list; upstream would need a generic
  heuristic or CLI flag).
- Direct LZ4 decode: when `--compress-data` emits one run (`runs.length === 1`), decode
  straight into `MEM + off` (skipping scratch `mmap`/`memcpy`/`munmap`) and use `memcpy`
  for non-overlapping matches (`off >= len`) in `porf_lz4_decode`. On `paseo-worker`'s
  11.06 MB blob, `porf_data_init()` fell `43.4 → 23.3 ms` (1.86× faster) and minor faults
  `+5,460 → +2,733` (`-50%`).
- Lazy `#mod_*` elision: leave lazy `#state#m<id>` uninitialized (`undefined` in `.bss`)
  and elide declaration-only `var` `#mod_<unit>` stubs (`isNoopModuleInit`) from
  `p_main__main()` (`-631` CLI / `-825` worker stubs; `-2.17 ms` and `-161` minor faults
  on uncompressed `-Oz` CLI `--version`).

## `runtime-node-lazy-globals-and-uv`

- Patch `22` (`compiler/{codegen,modules,semantic}.js`,
  `runtime/node/{fs,perf_hooks,process,sources}.js`,
  `runtime/node/internal/{host,stdin,uv,uws,web}.js`).
- Lazy `uv_default_loop()`: defer libuv loop creation, idle timer init, and 64 KB buffer
  allocation to `porf_uv_ensure()` on first libuv/uWS handle or work call; `poll()` and
  `alive()` handle `porf_uv_loop == NULL` (timer-only waits sleep via `porf_idle_sleep`).
- Lazy runtime globals: defer non-eager `runtimeGlobals` (`fetch`/Web APIs, `crypto`,
  `URL*`, `TextEncoder`/`Decoder`, `Abort*`, `Event*`, `Blob`/`File`, Web Streams,
  `CompressionStream*`, `MessageChannel`, `structuredClone`, `queueMicrotask`, timers,
  `Error.captureStackTrace`, `process.stdin`, `navigator.hardwareConcurrency`) behind
  self-replacing `Object.defineProperty` getters/setters evaluating `#eval#m<id>()` on
  first access; add already-ordered eager-imported global modules to `globalsMod.deps`
  and re-run `visitPost(entryMod)` so eager imports initialize before binding; defer
  `readline`/`blob` in `fs.js` and `internal/web.js` in `perf_hooks.js`.
- Lazy `Intl` & hoisted-const stub elision: defer `intl.js` setup behind `I$init()` on
  `globalThis.Intl` or locale prototype calls (when Temporal is unused and `Intl` is not
  user-declared, without leaking `I$*` to `globalThis`); mark hoisted pure `const`
  functions in lazy modules `_noTdz` and extend `isNoopModuleInit` to elide empty lazy
  `__mod_*` stubs from `p_main__main()` (CLI `__mod_` calls `170 → 53`).
- Measured (`n=20` alternating vs `v0.22.4-7`): `paseo --version` `12.84 → 9.29 ms`
  (min `8.15 ms`, `1.38×` faster), `--help` `15.83 → 12.32 ms` (`1.28×`), `-29` syscalls
  (`198 → 169`), `0` `io_uring_setup`, `0` `epoll_create1`.

## `render`: large dispatch switch

Patch 12 is a compile-time improvement, not a bug fix, and it reverses a choice the source
explains: a switch avoids one relocation per entry. Open an issue with the numbers first.
For Paseo's daemon (55,893 thunks), clang 23 at `-O2`:

| `porf_thk` | CPU to compile `porf_main.c` | `.text` | `.data` |
| --- | ---: | ---: | ---: |
| switch (current) | over 11 min | 11.1 MB | 0.09 MB |
| switch, thunks not inlined | 4 min 46 s | 12.5 MB | 0.09 MB |
| table of function pointers | under 2 min | 9.1 MB | 0.73 MB |

The time goes to `LiveRange::isLiveAtIndexes` in the register allocator. The start-up cost
of the relocations was not measured separately.

## Ask before sending

`process.memoryUsage().rss` returns the peak instead of the current size, because it reads
`ru_maxrss`. We have no patch for it.

`node:sqlite` and `perf_hooks.monitorEventLoopDelay` are new features. Open an issue
first. The remaining patches (`fetch` agent, GC scan bound, member-expression walk,
OpenSSL 3.0 support) have no small reproduction yet.
