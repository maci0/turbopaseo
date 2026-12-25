# Porffor releases

The [Porffor release workflow](../.github/workflows/porffor-release.yml) builds
the Linux x64 archive and installer from the pinned Paseo and Porffor sources.
It applies the compiler patches, builds the native programs, verifies the
checksums, installs the archive with `tp`, and checks the installed daemon, browser
assets, and speech worker. Pull requests that touch the native build run the same checks.
Use the manual trigger to verify a candidate. Enable `compare_performance` to
measure the installed archive and npm Paseo on the same runner with the same web
assets. The workflow saves JSON results and a job summary.

Push a tag matching the pinned Paseo version, such as `v0.22.4`, to publish. Add `-N` to
release the same Paseo version again, such as `v0.22.4-1`. The archive name and
`paseo --version` keep the Paseo version.
GitHub creates the release only after verification succeeds and attaches the
archive, installer, and both SHA-256 files. The publishing job alone has write
access. A release with the same tag must be managed explicitly if it already
exists.

The earlier v0.20.0 build failed database startup. The SQLite binding
passes a standalone migration and persistent reopen through Paseo's database
layer. The installed-daemon gate must also pass before publication.
