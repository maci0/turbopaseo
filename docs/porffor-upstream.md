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

| Branch | Reproduction | Node | `728a70c` | Branch |
| --- | --- | --- | --- | --- |
| `stream-web-adapters` | `stream.mjs` | `function` | `undefined` | `function` |
| `process-signals` | `signal.js` | `handled` | killed, exit 143 | `handled` |
| `regexp-source-utf16` | `regexp.js` | `true` | `false` | `true` |
| `stdio-write-errors` | `stdio.js`, stdout closed | `EPIPE` | nothing reported | `EPIPE` |
| `async-annotated-thenables` | `async.ts` | `ok` | `undefined` | `ok` |
| `fs-watch` | `watch.js` | 3 ms CPU | 675 ms CPU | 1 ms CPU |
| `uws-detach-close` | `verify.py` (30×10 bursts, 6 modes) | — | up to 41/300 failed (`tcp/rst`) | 1800/1800 passed |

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

- Cause: the result of `fflush` and of `writeFd` is ignored.
- Fix: return the error, pass it to the callback, and emit `error`.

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
