# Native Paseo builds.
.DEFAULT_GOAL := porffor-cli
#
# Two submodules: paseo/ is upstream Paseo, pristine at its release tag;
# work/paseo is the working tree (branch turbopaseo of the fork), that tag plus
# our source edits, where node_modules patches apply, npm installs and Porffor
# compiles. patches/paseo/source.patch holds the same edits as a diff.
# Outputs land in builds/ and dist/. Paseo's own patches stay in paseo/patches.

ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
SRC := $(ROOT)/paseo
WORK_DIR := $(ROOT)/work
PASEO := $(WORK_DIR)/paseo
PATCH_DIR := $(ROOT)/patches
BUILD_DIR := $(ROOT)/builds
DIST_DIR := $(ROOT)/dist
PORF ?= porf
PORFFOR_OPT ?= -O0
PORFFOR_WORKER_OPT ?= $(PORFFOR_OPT) -j=1 --compress-data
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

.PHONY: help host daemon tp dist FORCE work source-patches source-patch patches paseo-build paseo-deps paseo-check clean distclean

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
	@echo "make porffor-deps     install the pinned CLI and daemon dependencies"
	@echo "make porffor-cli      link the Porffor CLI"
	@echo "make porffor-supervisor  link the Porffor daemon supervisor"
	@echo "make porffor-worker    link the Porffor daemon worker"
	@echo "make porffor-worker-c  compile the daemon worker to C"
	@echo "make porffor-cli-c    compile the pinned CLI to C for porting checks"
	@echo "make dist             Porffor archive and checksum in $(DIST_DIR)"
	@echo "make work             export the paseo submodule into $(PASEO)"
	@echo "make source-patches   apply $(PATCH_DIR)/paseo onto $(PASEO)"
	@echo "make patches          apply $(PATCH_DIR) onto $(PASEO)/node_modules"
	@echo "make source-patch     regenerate $(PATCH_DIR)/paseo/source.patch from $(PASEO)"
	@echo "make paseo-deps       npm install the work tree and build its packages"
	@echo "make paseo-build      rebuild the workspace packages and server dist/ (native builds run it)"
	@echo "make paseo-check      Paseo's own typecheck and build on the patched tree, then the JS CLI under node"
	@echo "make clean            delete the executables in $(BUILD_DIR)"
	@echo "make distclean        also delete the work tree's node_modules and build output"
	@echo

# The working tree is the work/paseo submodule. Its branch starts at the commit
# paseo/ is pinned to, so `git -C $(PASEO) diff $$(git -C $(SRC) rev-parse HEAD)`
# shows every source edit, committed or not.
work: $(PASEO)/package.json

$(PASEO)/package.json:
	@test -z "$$(git -C $(SRC) status --porcelain)" || { echo '$(SRC) has local changes; make them in $(PASEO)' >&2; exit 1; }
	git -C $(ROOT) submodule update --init work/paseo

# $(call apply_patches,<dir>) applies each <dir>/*.patch onto $(PASEO) with -p1.
# A patch whose reverse applies cleanly is already in the tree and is skipped.
# Any other failure stops make. The check uses --force: --batch assumes a
# reversed-looking patch is reversed, so it passes on an unpatched tree too.
define apply_patches
@set -e; \
for patch in $(1)/*.patch; do \
  test -e "$$patch" || continue; \
  if (cd $(PASEO) && patch --force --reverse --dry-run --silent -p1 -i "$$patch" >/dev/null 2>&1); then \
    echo "already applied $$patch"; \
  else \
    echo "patch $$patch"; \
    (cd $(PASEO) && patch --batch --forward --silent -p1 -i "$$patch"); \
  fi; \
done
endef

# Our edits to Paseo source, applied before npm install because they change
# package.json dependencies.
source-patches: work
	$(call apply_patches,$(PATCH_DIR)/paseo)

# Regenerates the source patch: the work tree against the commit paseo/ is
# pinned to. New files are marked intent-to-add so the diff includes them. The
# native entry directories make writes are ignored by the branch's .gitignore.
source-patch:
	cd $(PASEO) && git add -N -- .
	cd $(PASEO) && git diff $$(git -C $(SRC) rev-parse HEAD) -- . ':!package-lock.json' > $(PATCH_DIR)/paseo/source.patch
	@echo "wrote $(PATCH_DIR)/paseo/source.patch"

# Our node_modules patches. paseo/patches is applied by paseo's own postinstall
# script, which paseo-deps runs by name because the install skips lifecycle scripts.
patches:
	@test -d $(PASEO)/node_modules || { echo 'run make paseo-deps first' >&2; exit 1; }
	$(call apply_patches,$(PATCH_DIR))

paseo-deps: source-patches
	cd $(PASEO) && $(NPM) install --ignore-scripts --no-audit --no-fund
	cd $(PASEO) && $(NPM) run postinstall
	$(MAKE) patches
	$(MAKE) paseo-build

# Build the workspace packages and the daemon runtime assets from patched source.
paseo-build:
	cd $(PASEO) && $(NPM) run build --workspace=@getpaseo/protocol
	cd $(PASEO) && $(NPM) run build --workspace=@getpaseo/relay
	cd $(PASEO) && $(NPM) run build --workspace=@getpaseo/client
	cd $(PASEO) && $(NPM) run build --workspace=@getpaseo/highlight
	cd $(PASEO) && $(NPM) run build --workspace=@getpaseo/plugin
	cd $(PASEO) && $(NPM) run build --workspace=@getpaseo/server

# The patched tree must still build and run as normal Paseo under Node.
paseo-check: source-patches patches
	cd $(PASEO) && $(NPM) run typecheck:server
	cd $(PASEO) && $(NPM) run build:server
	cd $(PASEO) && $(NODE) packages/cli/bin/paseo --help | grep -q '^Usage: paseo '
	cd $(PASEO) && test "$$($(NODE) packages/cli/bin/paseo --version)" = "$$($(NODE) -p 'require("./packages/cli/package.json").version')"
	@echo 'paseo-check: typecheck, build, node CLI --help and --version passed'

FORCE:

.PHONY: porffor-deps porffor-patches porffor-build porffor-cli porffor-cli-c porffor-supervisor porffor-worker porffor-worker-c

# tp is compiled directly by Porffor from its TypeScript entry point.
tp: $(BUILD_DIR)/tp-$(HOST_NAME)

$(BUILD_DIR)/tp-$(HOST_NAME): $(ROOT)/tp/index.ts FORCE
	mkdir -p "$(BUILD_DIR)"
	$(PORF) native $(PORFFOR_OPT) "$<" -o "$@"

porffor-deps:
	cd "$(PASEO)" && $(NPM) ci --ignore-scripts --no-audit --no-fund \
	  --workspace=@getpaseo/cli --workspace=@getpaseo/client \
	  --workspace=@getpaseo/highlight --workspace=@getpaseo/plugin \
	  --workspace=@getpaseo/protocol --workspace=@getpaseo/relay \
	  --workspace=@getpaseo/server

porffor-patches:
	@set -e; for patch in "$(PATCH_DIR)"/porffor-paseo/*.patch "$(PATCH_DIR)"/porffor-node-modules/*.patch; do \
	  if ! git -C "$(PASEO)" apply --reverse --check "$$patch" 2>/dev/null; then \
	    git -C "$(PASEO)" apply "$$patch"; \
	  fi; \
	done

porffor-build: porffor-patches
	$(MAKE) paseo-build

porffor-cli: porffor-build
	mkdir -p "$(BUILD_DIR)/porffor"
	cd "$(PASEO)" && $(PORF) native $(PORFFOR_OPT) packages/cli/src/index.ts -o "$(BUILD_DIR)/porffor/paseo"

porffor-supervisor: porffor-build
	mkdir -p "$(BUILD_DIR)/porffor"
	cd "$(PASEO)" && $(PORF) native $(PORFFOR_OPT) packages/server/scripts/supervisor-entrypoint.ts -o "$(BUILD_DIR)/porffor/paseo-daemon"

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
porffor-pty-check: $(BUILD_DIR)/porffor/$(PORFFOR_PTY_LIB)
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/native/porffor/pty-smoke.mjs" -o "$(BUILD_DIR)/porffor/pty-smoke"
	"$(BUILD_DIR)/porffor/pty-smoke"

.PHONY: porffor-regexp-check
porffor-regexp-check:
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/native/porffor/regexp-smoke.mjs" -o "$(BUILD_DIR)/porffor/regexp-smoke"
	"$(BUILD_DIR)/porffor/regexp-smoke"

.PHONY: porffor-bcrypt-check
porffor-bcrypt-check: porffor-patches
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "--alias:bcryptjs=$(PASEO)/node_modules/bcryptjs/index.js" "$(ROOT)/native/porffor/bcrypt-smoke.mjs" -o "$(BUILD_DIR)/porffor/bcrypt-smoke"
	"$(BUILD_DIR)/porffor/bcrypt-smoke"

.PHONY: porffor-event-loop-delay-check
porffor-event-loop-delay-check:
	mkdir -p "$(BUILD_DIR)/porffor"
	$(PORF) native $(PORFFOR_OPT) "$(ROOT)/native/porffor/event-loop-delay-smoke.mjs" -o "$(BUILD_DIR)/porffor/event-loop-delay-smoke"
	"$(BUILD_DIR)/porffor/event-loop-delay-smoke"

porffor-terminal-worker: porffor-build porffor-xterm $(BUILD_DIR)/porffor/$(PORFFOR_PTY_LIB)
	cd "$(PASEO)" && $(PORF) native $(PORFFOR_WORKER_OPT) $(PORFFOR_TERMINAL_ALIASES) packages/server/src/terminal/terminal-worker-process.ts -o "$(BUILD_DIR)/porffor/paseo-terminal-worker"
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

porffor-worker: porffor-build porffor-terminal-worker
	cd "$(PASEO)" && $(PORF) native $(PORFFOR_WORKER_OPT) $(PORFFOR_TERMINAL_ALIASES) packages/server/src/server/daemon-worker.ts -o "$(BUILD_DIR)/porffor/paseo-worker"
	@set -eu; $(call copy_porffor_assets,$(BUILD_DIR)/porffor)

porffor-worker-c: porffor-build porffor-xterm
	mkdir -p "$(BUILD_DIR)/porffor"
	cd "$(PASEO)" && $(PORF) c $(PORFFOR_OPT) $(PORFFOR_TERMINAL_ALIASES) packages/server/src/server/daemon-worker.ts -o "$(BUILD_DIR)/porffor/paseo-worker.c"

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
porffor-package:
	@mkdir -p "$(DIST_DIR)"
	@set -eu; \
	  stage=$$(mktemp -d "$(DIST_DIR)/.porffor-package.XXXXXX"); \
	  trap 'rm -rf "$$stage"' EXIT; \
	  dest="$$stage/$(PORFFOR_PACKAGE_NAME)"; \
	  $(call copy_porffor_assets,$$dest) \
	  cp $(addprefix "$(BUILD_DIR)/porffor/",paseo paseo-daemon paseo-worker paseo-terminal-worker $(PORFFOR_PTY_LIB)) "$$dest/"; \
	  cd "$$stage"; \
	  tar -czf "$(PORFFOR_PACKAGE_NAME).tar.gz" "$(PORFFOR_PACKAGE_NAME)"; \
	  sha256sum "$(PORFFOR_PACKAGE_NAME).tar.gz" > "$(PORFFOR_PACKAGE_NAME).tar.gz.sha256"; \
	  mv "$(PORFFOR_PACKAGE_NAME).tar.gz" "$(PORFFOR_PACKAGE_NAME).tar.gz.sha256" "$(DIST_DIR)/"

SERVER_DIST := $(PASEO)/packages/server/dist/server
OPENCODE_DIST := $(SERVER_DIST)/server/agent/providers/opencode

clean:
	rm -f "$(BUILD_DIR)/tp-$(HOST_NAME)"
	rm -rf "$(BUILD_DIR)/porffor" "$(DIST_DIR)"

# Removes the work tree's ignored build state (node_modules, dist/) only; the
# submodule's tracked and untracked source stays.
distclean: clean
	git -C $(PASEO) clean -fdqX
