# turbopaseo

![turbopaseo](docs/logo.png)

A native [Paseo](https://github.com/getpaseo/paseo) v0.20.0 port using Porffor.

Both submodules pin the same upstream release. Builds apply
`patches/porffor-paseo/` to `work/paseo/` and use the compiler fixes in
`patches/porffor/`. Native binaries go to `builds/`, candidate archives to
`dist/`. Daemon and suite verification remain open.

## Install

The download requires a published release. None is available yet.

```
mkdir -p ~/.local/bin
curl -fLo ~/.local/bin/tp https://github.com/maci0/turbopaseo/releases/latest/download/tp-linux-x64
chmod +x ~/.local/bin/tp
tp install
paseo --version
```

`tp` downloads the latest release and verifies each file against its `.sha256` asset. It installs under
`~/.local` (override with `TP_PREFIX`), placing the release in
`opt/turbopaseo/paseo-<version>-porffor-<host>/` and linking `bin/paseo`.
[Releases](https://github.com/maci0/turbopaseo/releases)

```
tp status        # installed release and link target
tp update        # install the latest release if it is not the installed one
tp self-update   # replace tp with the latest release's tp-<host>
tp install dist/paseo-0.20.0-porffor-linux-x64.tar.gz   # a local build
tp remove        # delete the release and the paseo link; ~/.paseo and tp stay
```

`tp` refuses to replace a `bin/paseo` that is not its own symlink, such as an npm-installed Paseo. A running daemon keeps the old binary until `paseo daemon restart`. The native daemon uses `~/.paseo` and port 6767 like Node Paseo, so stop a Node daemon first or pass `--home` to another directory. Tested against a local stand-in for the GitHub releases API (download through a redirect, checksum mismatch, install, update, self-update, remove); a package installed this way runs `daemon config set`, `daemon start`, `status`, `ls`, `provider ls` and `daemon stop` with the repo hidden.

## Porffor port

`make tp` builds the installer with Porffor. It needs a C/C++ toolchain,
`pkg-config`, and libuv and OpenSSL development headers. Use `PORF` to specify
the compiler command and `PORFFOR_OPT` to select the optimization level
(default `-O0`).

Run `git submodule sync`, `git submodule update --init work/paseo`, and
`make porffor-deps` before
building the CLI or supervisor. Use Porffor revision `09fd45a0898e845950c883cbe124c1d7b883f96e`
with the patches in `patches/porffor/` applied in its checkout. The
member-expression patch avoids repeated walks on deeply nested expressions.
The fetch patch allows Paseo to supply the proxy agent for each request and
redirect. After applying the compiler patches, regenerate the builtins
from the Porffor checkout with
`node --experimental-import-text compiler/precompile.js`.

`make` builds the Porffor CLI. `make porffor-cli` and
`make porffor-supervisor` link binaries in `builds/porffor`. The supervisor
needs a working daemon worker. `make porffor-cli-c` and
`make porffor-worker-c` generate C for the pinned CLI and daemon worker.
`make porffor-worker` attempts the native link with one C compiler process
and compressed static data. C generation passed on Linux x64 with
Node-hosted Porffor and an 8 GiB V8 heap limit.

The native CLI passed Paseo's foundation test and matched eight recorded Node
CLI cases. The supervisor launches a sibling `paseo-worker` over IPC and
passed a readiness check with a worker fixture. `make dist` stages the current
Porffor binaries and executable-relative assets as a candidate archive. Release CI verifies the installed archive before publishing.
[Release workflow](docs/releases.md)

## Status

The v0.20.0 CLI matches eight recorded Node cases. The native terminal
worker interoperates with the Node client, and the Linux speech worker
passed VAD and a Piper-to-Whisper round trip. Paseo's database layer
passed migration and persistent reopen on native SQLite. The complete
daemon and full suite still need verification.

[Porffor verification and methodology](docs/porffor-port.md) ·
[Historical Scriptc build results](docs/scriptc-history.md)

## Docs

- [Build](docs/build.md)
- [Patches](docs/patches.md)
- [Targets](docs/targets.md)
- [Performance](docs/performance.md): benchmarks and the start-up profile
- [Upstream candidates](docs/upstream.md): fixes worth sending upstream regardless of scriptc
