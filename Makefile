# Native Paseo builds.
.DEFAULT_GOAL := porffor-cli
#
# The paseo submodule tracks maci0/paseo (0.22.4-bun). Dependency patches live in
# patches/porffor-node-modules/. Outputs land in builds/ and dist/.

ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
PASEO := $(ROOT)/paseo
PATCH_DIR := $(ROOT)/patches
BUILD_DIR := $(ROOT)/builds
DIST_DIR := $(ROOT)/dist
# porffor-revision pins upstream's latest release; `make porffor-latest` moves it.
# Each revision and patch set gets its own checkout, so a change never reuses a stale one.
PORFFOR_REPO ?= https://github.com/CanadaHonk/porffor.git
PORFFOR_REVISION := $(shell cat "$(ROOT)/porffor-revision")
PORFFOR_KEY := $(shell cat "$(ROOT)/porffor-revision" "$(PATCH_DIR)"/porffor/*.patch | git hash-object --stdin | cut -c1-12)
PORFFOR_DIR ?= $(ROOT)/.scratch/porffor/$(PORFFOR_KEY)
PORF ?= $(NODE) --max-old-space-size=8192 --experimental-import-text $(PORFFOR_DIR)/runtime/index.js
PORFFOR_JOBS ?= 4
# CLI and helper workers use uncompressed -Oz for small binaries and demand-paged startup.
PORFFOR_OPT ?= -Oz -s -j=$(PORFFOR_JOBS)
# Supervisor uses uncompressed -Os to keep startup runtime init fast without LZ4 overhead.
PORFFOR_SUPERVISOR_OPT ?= -Os -s -j=$(PORFFOR_JOBS)
# Main worker keeps -O2 on hot units and compressed static data (direct-MEM LZ4 + cold-unit -Oz in patch 21).
PORFFOR_WORKER_OPT ?= -O2 -s -j=$(PORFFOR_JOBS) --compress-data
NPM ?= npm
NODE ?= node

# Host platform for archive and installer names.
UNAME_S := $(shell uname -s)
UNAME_M := $(shell uname -m)
ifeq ($(UNAME_S),Linux)
  ifeq ($(UNAME_M),x86_64)
    HOST_TARGET := x86_64-linux-gnu
    HOST_NAME := linux-x64
  else ifeq ($(UNAME_M),aarch64)
    HOST_TARGET := aarch64-linux-gnu
    HOST_NAME := linux-arm64
  else ifeq ($(UNAME_M),arm64)
    HOST_TARGET := aarch64-linux-gnu
    HOST_NAME := linux-arm64
  endif
else ifeq ($(UNAME_S),Darwin)
  ifeq ($(UNAME_M),arm64)
    HOST_TARGET := aarch64-apple-darwin
    HOST_NAME := darwin-arm64
  else ifeq ($(UNAME_M),x86_64)
    HOST_TARGET := x86_64-apple-darwin
    HOST_NAME := darwin-x64
  endif
else ifneq ($(filter Windows_NT MINGW%,$(UNAME_S)),)
  HOST_TARGET := x86_64-windows-gnu
  HOST_NAME := windows-x64
endif

ifndef HOST_TARGET
  $(error unsupported host $(UNAME_S)/$(UNAME_M); set HOST_TARGET and HOST_NAME)
endif

.PHONY: help host daemon tp dist FORCE patches paseo-build paseo-deps paseo-check clean distclean

.PHONY: porffor-compiler porffor-latest porffor-smoke
porffor-compiler: $(PORFFOR_DIR)/.ready
$(PORFFOR_DIR)/.ready:
	git init -q "$(PORFFOR_DIR)"
	git -C "$(PORFFOR_DIR)" fetch -q --depth=1 $(PORFFOR_REPO) $(PORFFOR_REVISION)
	git -C "$(PORFFOR_DIR)" checkout -q --force --detach $(PORFFOR_REVISION)
	@set -e; for patch in "$(PATCH_DIR)"/porffor/*.patch; do git -C "$(PORFFOR_DIR)" apply "$$patch"; done
	cd "$(PORFFOR_DIR)" && $(NODE) --experimental-import-text compiler/precompile.js
	touch "$@"

# Pins the latest release and checks our patches on it. If a patch no longer applies,
# this fails and leaves the new revision in place for porting.
porffor-latest:
	@set -eu; line=$$(git ls-remote --tags $(PORFFOR_REPO) 'alpha-*' | sed 's|refs/tags/||' | sort -k2 -V | tail -1); \
	  test -n "$$line"; echo "latest Porffor release: $$line"; \
	  printf '%s\n' "$$line" | cut -f1 > "$(ROOT)/porffor-revision"
	$(MAKE) porffor-smoke

porffor-smoke: porffor-regexp-check porffor-event-loop-delay-check porffor-signal-check \
  porffor-async-return-check porffor-sqlite-check porffor-web-stream-check porffor-stdio-check \
  porffor-fs-watch-check

host: porffor-cli

daemon: porffor-supervisor porffor-worker

help:
	@echo "host binary:  $(HOST_NAME)  ($(HOST_TARGET))"
	@echo "output dir:   $(BUILD_DIR)"
	@echo
	@echo "make                  Porffor CLI ($(BUILD_DIR)/porffor/paseo)"
	@echo "make host             link the Porffor CLI"
	@echo "make daemon           link the Porffor supervisor, daemon and terminal worker"
	@echo "make tp               Porffor install manager ($(BUILD_DIR)/tp-$(HOST_NAME))"
	@echo "make porffor-compiler fetch, patch and prepare the pinned Porffor compiler"
	@echo "make porffor-latest   pin Porffor's latest release and run the smoke checks on it"
	@echo "make porffor-smoke    run the small native checks"
	@echo "make porffor-deps     install the pinned CLI and daemon dependencies"
	@echo "make porffor-cli      link the Porffor CLI"
	@echo "make porffor-supervisor  link the Porffor daemon supervisor"
	@echo "make porffor-worker    link the Porffor daemon worker"
	@echo "make porffor-parity-check  check CLI replay, daemon lifecycle and local ACP using installed binaries"
	@echo "make porffor-worker-c  compile the daemon worker to C"
	@echo "make porffor-cli-c    compile the pinned CLI to C for porting checks"
	@echo "make dist             Porffor archive and checksum in $(DIST_DIR)"
	@echo "make patches          apply the Porffor dependency patches"
	@echo "make paseo-deps       npm install $(PASEO) and build its packages"
	@echo "make paseo-build      rebuild the workspace packages and server dist/ (native builds run it)"
	@echo "make paseo-check      Paseo's own typecheck and build, then the JS CLI under node"
	@echo "make clean            delete the executables in $(BUILD_DIR)"
	@echo "make distclean        also delete $(PASEO)'s node_modules and build output"
	@echo

$(PASEO)/package.json:
	git -C $(ROOT) submodule update --init paseo

patches:
	$(call apply_porffor_patches,$(PATCH_DIR)/porffor-node-modules)

paseo-deps: porffor-deps
	$(MAKE) porffor-build

# Build the workspace packages and the daemon runtime assets from source.
paseo-build:
	cd $(PASEO) && { $(NPM) run build --workspace=@getpaseo/protocol & protocol=$$!; \
	  $(NPM) run build --workspace=@getpaseo/relay & relay=$$!; \
	  $(NPM) run build --workspace=@getpaseo/highlight & highlight=$$!; \
	  wait $$protocol && wait $$relay && wait $$highlight; }
	cd $(PASEO) && $(NPM) run build:only --workspace=@getpaseo/client
	cd $(PASEO) && $(NPM) run build --workspace=@getpaseo/plugin
	cd $(PASEO) && $(NPM) run build --workspace=@getpaseo/server
	cd "$(PASEO)" && $(NPM) run postinstall

# The submodule tree must still build and run as normal Paseo under Node.
paseo-check: $(PASEO)/package.json patches
	cd $(PASEO) && $(NPM) run build:server
	cd $(PASEO) && $(NPM) run typecheck:server
	cd $(PASEO) && $(NODE) packages/cli/bin/paseo --help | grep -q '^Usage: paseo '
	cd $(PASEO) && test "$$($(NODE) packages/cli/bin/paseo --version)" = "$$($(NODE) -p 'require("./packages/cli/package.json").version')"
	@echo 'paseo-check: typecheck, build, node CLI --help and --version passed'

FORCE:

.PHONY: porffor-deps porffor-patches porffor-build porffor-cli porffor-cli-c porffor-supervisor porffor-worker porffor-worker-c

# tp is compiled directly by Porffor from its TypeScript entry point.
tp: $(BUILD_DIR)/tp-$(HOST_NAME)

$(BUILD_DIR)/tp-$(HOST_NAME): $(ROOT)/tp/index.ts porffor-compiler FORCE
	mkdir -p "$(BUILD_DIR)"
	$(PORF) native $(PORFFOR_OPT) "$<" -o "$@"

# npm 12 refuses tarball URLs by default. Upstream pins its zod-aot fork by URL and hash.
porffor-deps: $(PASEO)/package.json
	cd "$(PASEO)" && $(NPM) ci --allow-remote=root --include-workspace-root --ignore-scripts --no-audit --no-fund \
	  --workspace=@getpaseo/app --workspace=@getpaseo/builtin-plugins --workspace=@getpaseo/cli --workspace=@getpaseo/client \
	  --workspace=@getpaseo/highlight --workspace=@getpaseo/plugin \
	  --workspace=@getpaseo/protocol --workspace=@getpaseo/relay \
	  --workspace=@getpaseo/server

define apply_porffor_patches
	@set -e; for patch in "$(1)"/*.patch; do \
	  if ! git -C "$(PASEO)" apply --reverse --check "$$patch" 2>/dev/null; then \
	    git -C "$(PASEO)" apply "$$patch"; \
	  fi; \
	done
endef

porffor-patches: $(PASEO)/package.json patches

porffor-build: porffor-compiler porffor-patches
	$(MAKE) paseo-build

porffor-cli: porffor-build
	mkdir -p "$(BUILD_DIR)/porffor"
	cd "$(PASEO)" && $(PORF) native $(PORFFOR_OPT) packages/cli/src/index.ts -o "$(BUILD_DIR)/porffor/paseo"
	cp "$(PASEO)/packages/server/package.json" "$(BUILD_DIR)/porffor/"

porffor-supervisor: porffor-build
	mkdir -p "$(BUILD_DIR)/porffor"
	cd "$(PASEO)" && $(PORF) native $(PORFFOR_SUPERVISOR_OPT) packages/server/scripts/supervisor-entrypoint.ts -o "$(BUILD_DIR)/porffor/paseo-daemon"

# Exercise the real CLI entry point through Porffor's module resolver and
# code generator. The Paseo workspace dependencies must already be installed.
porffor-cli-c: porffor-build
	mkdir -p "$(BUILD_DIR)/porffor"
	cd "$(PASEO)" && $(PORF) c $(PORFFOR_OPT) packages/cli/src/index.ts -o "$(BUILD_DIR)/porffor/paseo-cli.c"

PORFFOR_TERMINAL_ALIASES := "--alias:node-pty=$(ROOT)/native/porffor/pty.mjs" \
  "--alias:@xterm/headless=$(BUILD_DIR)/porffor/xterm/headless.js" \
  "--alias:@xterm/addon-serialize=$(BUILD_DIR)/porffor/xterm/addon-serialize.js" \
  "--alias:@xterm/addon-unicode-graphemes=$(BUILD_DIR)/porffor/xterm/addon-unicode-graphemes.js"
ifeq ($(UNAME_S),Darwin)
  PORFFOR_PTY_LIB := libpaseo-pty.dylib
  PORFFOR_PTY_LINK := -dynamiclib
else
  PORFFOR_PTY_LIB := libpaseo-pty.so
  PORFFOR_PTY_LINK := -shared
  PORFFOR_PTY_LIBS := -lutil
endif

$(BUILD_DIR)/porffor/$(PORFFOR_PTY_LIB): $(ROOT)/native/pty/pty.c
	mkdir -p "$(BUILD_DIR)/porffor"
	$(CC) -std=c11 -O2 -Wall -Wextra -pthread -fPIC $(PORFFOR_PTY_LINK) "$<" $(PORFFOR_PTY_LIBS) -o "$@"

.PHONY: porffor-terminal-worker porffor-terminal-check porffor-pty-check porffor-xterm
porffor-xterm:
	$(NODE) "$(PASEO)/node_modules/typescript/bin/tsc" -p "$(ROOT)/native/xterm/tsconfig.json" --noEmit false --outDir "$(BUILD_DIR)/porffor/xterm"
porffor-pty-check: porffor-compiler $(BUILD_DIR)/porffor/$(PORFFOR_PTY_LIB)
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/native/porffor/pty-smoke.mjs" -o "$(BUILD_DIR)/porffor/pty-smoke"
	"$(BUILD_DIR)/porffor/pty-smoke"

.PHONY: porffor-regexp-check
porffor-regexp-check: porffor-compiler
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/native/porffor/regexp-smoke.mjs" -o "$(BUILD_DIR)/porffor/regexp-smoke"
	"$(BUILD_DIR)/porffor/regexp-smoke"

.PHONY: porffor-bcrypt-check
porffor-bcrypt-check: porffor-compiler porffor-patches
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "--alias:bcryptjs=$(PASEO)/node_modules/bcryptjs/index.js" "$(ROOT)/native/porffor/bcrypt-smoke.mjs" -o "$(BUILD_DIR)/porffor/bcrypt-smoke"
	"$(BUILD_DIR)/porffor/bcrypt-smoke"

.PHONY: porffor-event-loop-delay-check
porffor-event-loop-delay-check: porffor-compiler
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/native/porffor/event-loop-delay-smoke.mjs" -o "$(BUILD_DIR)/porffor/event-loop-delay-smoke"
	"$(BUILD_DIR)/porffor/event-loop-delay-smoke"

porffor-terminal-worker: porffor-build porffor-xterm $(BUILD_DIR)/porffor/$(PORFFOR_PTY_LIB)
	cd "$(PASEO)" && $(PORF) native $(PORFFOR_OPT) $(PORFFOR_TERMINAL_ALIASES) packages/server/src/terminal/terminal-worker-process.ts -o "$(BUILD_DIR)/porffor/paseo-terminal-worker"
	cp -R "$(PASEO)/packages/server/src/terminal/shell-integration" "$(BUILD_DIR)/porffor/"

porffor-terminal-check: porffor-terminal-worker
	cd "$(PASEO)" && $(NODE) --import tsx "$(ROOT)/scripts/porffor-terminal-check.mjs" "$(BUILD_DIR)/porffor/paseo-terminal-worker"

define copy_porffor_assets
mkdir -p "$(1)/assets" "$(1)/opencode/v2"; \
cp -R "$(SERVER_DIST)/builtin-plugins" "$(SERVER_DIST)/skills" "$(SERVER_DIST)/terminal/shell-integration" "$(1)/"; \
cp "$(SERVER_DIST)/server/speech/providers/local/sherpa/assets/silero_vad.onnx" "$(1)/assets/"; \
cp "$(OPENCODE_DIST)/bridge-plugin.bundle.mjs" "$(1)/opencode/"; \
cp "$(OPENCODE_DIST)/v2/bridge-plugin.bundle.mjs" "$(OPENCODE_DIST)/v2/state.mjs" "$(1)/opencode/v2/"; \
cp "$(PASEO)/LICENSE" "$(PASEO)/packages/server/package.json" "$(1)/";
endef

ifeq ($(UNAME_S),Linux)
  PORFFOR_SPEECH_FILES := paseo-speech-worker libpaseo-sherpa.so libsherpa-onnx-c-api.so libonnxruntime.so
  PORFFOR_SPEECH_TARGET := porffor-speech-worker
  SHERPA_PLATFORM_PKG := $(PASEO)/node_modules/sherpa-onnx-$(HOST_NAME)
  SHERPA_INCLUDE := $(BUILD_DIR)/porffor/sherpa-include
  SHERPA_HEADER := $(SHERPA_INCLUDE)/sherpa-onnx/c-api/c-api.h
  SHERPA_HEADER_SHA256 := 47c30e8f60e8cd78ca34acac2623f33aec3a3dc93b1994d36ec789db06e1d9de

$(SHERPA_HEADER):
	mkdir -p "$(@D)"
	@set -eu; tmp=$$(mktemp "$(@D)/c-api.h.XXXXXX"); trap 'rm -f "$$tmp"' EXIT; \
	  curl -fsSL https://raw.githubusercontent.com/k2-fsa/sherpa-onnx/v1.12.28/sherpa-onnx/c-api/c-api.h -o "$$tmp"; \
	  printf '%s  %s\n' "$(SHERPA_HEADER_SHA256)" "$$tmp" | sha256sum --check; \
	  mv "$$tmp" "$@"

.PHONY: porffor-speech-worker porffor-speech-check
porffor-speech-worker: porffor-build $(SHERPA_HEADER)
	$(CXX) -std=c++17 -O2 -fPIC -shared -pthread -I"$(SHERPA_INCLUDE)" "$(ROOT)/native/sherpa/sherpa_shim.cc" \
	  -L"$(SHERPA_PLATFORM_PKG)" -Wl,-rpath,'$$ORIGIN' -lsherpa-onnx-c-api -o "$(BUILD_DIR)/porffor/libpaseo-sherpa.so"
	cp "$(SHERPA_PLATFORM_PKG)/libsherpa-onnx-c-api.so" "$(SHERPA_PLATFORM_PKG)/libonnxruntime.so" "$(BUILD_DIR)/porffor/"
	cd "$(PASEO)" && $(PORF) native $(PORFFOR_OPT) \
	  "--alias:./sherpa-onnx-node-loader.js=$(ROOT)/native/sherpa/porffor.ts" \
	  packages/server/src/server/speech/providers/local/worker-process.ts -o "$(BUILD_DIR)/porffor/paseo-speech-worker"
	mkdir -p "$(BUILD_DIR)/porffor/assets"
	cp "$(PASEO)/packages/server/src/server/speech/providers/local/sherpa/assets/silero_vad.onnx" "$(BUILD_DIR)/porffor/assets/"

porffor-speech-check: porffor-compiler
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/scripts/porffor-speech-check.mjs" -o "$(BUILD_DIR)/porffor/speech-check"
	PATH="$(PORFFOR_TEST_RUNTIME_PATH)" "$(BUILD_DIR)/porffor/speech-check" "$(PORFFOR_TEST_SPEECH_WORKER)" $(if $(PORFFOR_SPEECH_MODELS),"$(abspath $(PORFFOR_SPEECH_MODELS))")
endif

porffor-worker: porffor-build porffor-terminal-worker $(PORFFOR_SPEECH_TARGET)
	cd "$(PASEO)" && $(PORF) native $(PORFFOR_WORKER_OPT) $(PORFFOR_TERMINAL_ALIASES) packages/server/src/server/daemon-worker.ts -o "$(BUILD_DIR)/porffor/paseo-worker"
	@set -eu; $(call copy_porffor_assets,$(BUILD_DIR)/porffor)

porffor-worker-c: porffor-build porffor-xterm
	mkdir -p "$(BUILD_DIR)/porffor"
	cd "$(PASEO)" && $(PORF) c $(PORFFOR_WORKER_OPT) $(PORFFOR_TERMINAL_ALIASES) packages/server/src/server/daemon-worker.ts -o "$(BUILD_DIR)/porffor/paseo-worker.c"

# The Node test harness can drive the candidate without standing in for its daemon.
PORFFOR_TEST_CLI ?= $(BUILD_DIR)/porffor/paseo
PORFFOR_TEST_RUNTIME_PATH ?= /usr/bin:/bin
PORFFOR_DAEMON_TEST_FLAGS ?= --terminal-restart
PORFFOR_TEST_SPEECH_WORKER ?= $(BUILD_DIR)/porffor/paseo-speech-worker
PYTHON ?= python3

.PHONY: porffor-parity-check porffor-cli-suite porffor-sqlite-check porffor-async-return-check porffor-web-stream-check porffor-stdio-check porffor-signal-check porffor-fs-watch-check
porffor-web-stream-check: porffor-compiler
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/scripts/porffor-web-stream-check.mjs" -o "$(BUILD_DIR)/porffor/web-stream-check"
	PATH="$(PORFFOR_TEST_RUNTIME_PATH)" "$(BUILD_DIR)/porffor/web-stream-check"

porffor-stdio-check: porffor-compiler
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/scripts/porffor-stdio-check.mjs" -o "$(BUILD_DIR)/porffor/stdio-check"
	$(PYTHON) -c 'import os, subprocess, sys; reader, writer = os.pipe(); os.close(reader); subprocess.run([sys.argv[1]], stdout=writer, check=True); os.close(writer)' "$(BUILD_DIR)/porffor/stdio-check"

porffor-signal-check: porffor-compiler
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/native/porffor/signal-smoke.mjs" -o "$(BUILD_DIR)/porffor/signal-smoke"
	"$(BUILD_DIR)/porffor/signal-smoke"

porffor-fs-watch-check: porffor-compiler
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/native/porffor/fs-watch-smoke.mjs" -o "$(BUILD_DIR)/porffor/fs-watch-smoke"
	"$(BUILD_DIR)/porffor/fs-watch-smoke"

porffor-async-return-check: porffor-compiler
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/scripts/porffor-async-return-check.ts" -o "$(BUILD_DIR)/porffor/async-return-check"
	"$(BUILD_DIR)/porffor/async-return-check"

porffor-sqlite-check: porffor-compiler
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/scripts/porffor-sqlite-check.mjs" -o "$(BUILD_DIR)/porffor/sqlite-check"
	@set -eu; dir=$$(mktemp -d); trap 'rm -rf "$$dir"' EXIT; \
	  PATH="$(PORFFOR_TEST_RUNTIME_PATH)" "$(BUILD_DIR)/porffor/sqlite-check" "$$dir/database.db"

porffor-parity-check:
	@test -x "$(PORFFOR_TEST_CLI)"
	cd "$(PASEO)" && $(NPM) run build --workspace=@getpaseo/cli
	@set -eu; recording=$$(mktemp); trap 'rm -f "$$recording"' EXIT; \
	  $(PYTHON) scripts/porffor-replay.py record "$$recording" "$(PASEO)/packages/cli/bin/paseo"; \
	  $(PYTHON) scripts/porffor-replay.py replay "$$recording" "$(PORFFOR_TEST_CLI)"
	@python=$$(command -v "$(PYTHON)"); \
	  PATH="$(PORFFOR_TEST_RUNTIME_PATH)" "$$python" scripts/porffor-daemon-check.py "$(PORFFOR_TEST_CLI)" $(PORFFOR_DAEMON_TEST_FLAGS)
	cd "$(PASEO)" && PASEO_TEST_CLI="$(PORFFOR_TEST_CLI)" $(NODE) --import tsx packages/cli/tests/40-daemon-stale-boot-lock.test.ts
	cd "$(PASEO)" && PASEO_TEST_CLI="$(PORFFOR_TEST_CLI)" $(NODE) --import tsx packages/cli/tests/42-test-daemon-ephemeral-port.test.ts
	cd "$(PASEO)" && PASEO_TEST_CLI="$(PORFFOR_TEST_CLI)" $(NODE) --import tsx packages/cli/tests/48-cursor-inspect.test.ts

porffor-cli-suite:
	@test -x "$(PORFFOR_TEST_CLI)"
	cd "$(PASEO)" && PASEO_TEST_CLI="$(abspath $(PORFFOR_TEST_CLI))" $(NPM) run test:local --workspace=@getpaseo/cli

# Stage Porffor artifacts and assets together, as the supervisor and native
# extensions resolve siblings from their executable directory.
.PHONY: porffor-dist porffor-package
.NOTPARALLEL: porffor-dist
dist: porffor-dist
porffor-dist: porffor-cli porffor-supervisor porffor-worker tp
	$(MAKE) porffor-package
	cp "$(BUILD_DIR)/tp-$(HOST_NAME)" "$(DIST_DIR)/"
	cd "$(DIST_DIR)" && sha256sum "tp-$(HOST_NAME)" > "tp-$(HOST_NAME).sha256"

PASEO_VERSION = $(shell $(NODE) -p 'require(process.argv[1]).version' "$(PASEO)/packages/server/package.json")
PORFFOR_PACKAGE_NAME = paseo-$(PASEO_VERSION)-porffor-$(HOST_NAME)
PORFFOR_WEB_UI_DIR ?= $(PASEO)/packages/server/dist/server/web-ui

.PHONY: porffor-web-ui
porffor-web-ui: $(PASEO)/package.json
	cd "$(PASEO)" && $(NPM) run postinstall
	cd "$(PASEO)" && $(NPM) run build:daemon-web-ui
	test -f "$(PORFFOR_WEB_UI_DIR)/index.html"

porffor-package: porffor-web-ui
	@mkdir -p "$(DIST_DIR)"
	@set -eu; \
	  stage=$$(mktemp -d "$(DIST_DIR)/.porffor-package.XXXXXX"); \
	  trap 'rm -rf "$$stage"' EXIT; \
	  dest="$$stage/$(PORFFOR_PACKAGE_NAME)"; \
	  $(call copy_porffor_assets,$$dest) \
	  cp -R "$(PORFFOR_WEB_UI_DIR)" "$$dest/web-ui"; \
	  cp $(addprefix "$(BUILD_DIR)/porffor/",paseo paseo-daemon paseo-worker paseo-terminal-worker $(PORFFOR_PTY_LIB) $(PORFFOR_SPEECH_FILES)) "$$dest/"; \
	  cd "$$stage"; \
	  tar -czf "$(PORFFOR_PACKAGE_NAME).tar.gz" "$(PORFFOR_PACKAGE_NAME)"; \
	  sha256sum "$(PORFFOR_PACKAGE_NAME).tar.gz" > "$(PORFFOR_PACKAGE_NAME).tar.gz.sha256"; \
	  mv "$(PORFFOR_PACKAGE_NAME).tar.gz" "$(PORFFOR_PACKAGE_NAME).tar.gz.sha256" "$(DIST_DIR)/"

SERVER_DIST := $(PASEO)/packages/server/dist/server
OPENCODE_DIST := $(SERVER_DIST)/server/agent/providers/opencode

clean:
	rm -f "$(BUILD_DIR)/tp-$(HOST_NAME)"
	rm -rf "$(BUILD_DIR)/porffor" "$(DIST_DIR)"

# Removes ignored build state (node_modules, dist/) in $(PASEO) only; tracked
# and untracked source stays.
distclean: clean
	git -C $(PASEO) clean -fdqX
