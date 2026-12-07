#!/bin/sh
# Copy the installed OpenCode SDK's generated declarations to ./types/ for
# client.ts. Keep this version-matched SDK output untracked. Copy outside the
# package to avoid scriptc SC9001 when tsconfig paths names the package and
# declarations resolve inside it (see native/claude-sdk/sync-types.sh).
# The Makefile's daemon-prep and test.sh run this.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
sdk=$here/../../work/paseo/packages/server/node_modules/@opencode-ai/sdk/dist/v2/gen
test -f "$sdk/types.gen.d.ts" || { echo "missing $sdk/types.gen.d.ts (run make paseo-deps)" >&2; exit 1; }
mkdir -p "$here/types"
cp "$sdk/types.gen.d.ts" "$here/types/types.gen.d.ts"
