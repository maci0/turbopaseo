# turbopaseo

![turbopaseo](docs/logo.png)

A native [Paseo](https://github.com/getpaseo/paseo) v0.22.4 port using Porffor.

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
tp install dist/paseo-0.22.4-porffor-linux-x64.tar.gz   # a local build
tp remove        # delete the release and the paseo link; ~/.paseo and tp stay
```

`tp` refuses to replace a `bin/paseo` that is not its own symlink, such as an npm-installed Paseo. A running daemon keeps the old binary until `paseo daemon restart`. The native daemon uses `~/.paseo` and port 6767 like Node Paseo, so stop a Node daemon first or pass `--home` to another directory. Tested against a local stand-in for the GitHub releases API (download through a redirect, checksum mismatch, install, update, self-update, remove); a package installed this way runs `daemon config set`, `daemon start`, `status`, `ls`, `provider ls` and `daemon stop` with the repo hidden.

## Porffor port

Builds need a C/C++ toolchain (clang is faster than gcc), `pkg-config`, Node 24 or
newer, and the libuv and OpenSSL development headers.

```
git submodule sync
git submodule update --init work/paseo
make porffor-deps     # npm dependencies of the pinned Paseo
make                  # the CLI
make daemon           # supervisor, daemon, terminal and speech workers
make dist             # everything, packed as a candidate archive
```

The first build fetches Porffor at the commit in `porffor-revision`, applies
`patches/porffor/` and prepares it under `.scratch/porffor/`. Set `PORF` to use
another compiler. `make porffor-latest` moves the pin to Porffor's latest release and
runs the native smoke checks; a [scheduled workflow](.github/workflows/porffor-latest.yml)
does the same daily.

Binaries go to `builds/porffor/`. `PORFFOR_OPT` sets the C optimisation flags and
`PORFFOR_JOBS` the number of parallel C compilers (default 4).

`make dist` packs the binaries with the assets they load from their own directory.
Release CI verifies the installed archive before publishing.
[Release workflow](docs/releases.md)

## Status

The Linux x64 build of v0.22.4 matches Node on the recorded CLI cases, runs the daemon
with its built-in plugins, and keeps terminals across a daemon restart. On one machine it
started the daemon in 0.8 s (Node: 3.2 s) with about half the memory.
[Benchmarks](docs/performance.md)

Claude and OpenCode agents, relay, speech and the browser app work natively. External
plugins are not supported: only the built-in ones run. The release workflow has not run
on this version, and other platforms are not built.

[Porffor verification and methodology](docs/porffor-port.md) ·
[Research](docs/porffor-research.md) ·
[Experiment roadmap](docs/porffor-roadmap.md) ·
[Fixes to send to Porffor](docs/porffor-upstream.md)

## Docs

- [Performance](docs/performance.md): benchmarks
- [Upstream candidates](docs/upstream.md): fixes worth sending to other projects
