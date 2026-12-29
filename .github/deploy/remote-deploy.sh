#!/usr/bin/env bash
# Runs ON the server (sent over SSH by .github/workflows/deploy.yml).
# Usage: bash -s -- <bench_path> <site> <branch> <sha> [restart_command]
#
# Puts apps/jalipartners on the exact commit that passed CI, backs up the site, then
# migrates, builds the app's assets, clears the cache and restarts.
set -euo pipefail

BENCH_PATH="$1"
SITE="$2"
BRANCH="$3"
SHA="$4"
RESTART_COMMAND="${5:-bench restart}"

step() { echo; echo "==> $*"; }

# A non-interactive SSH session does not read ~/.profile or ~/.bashrc, so bench (installed with
# pip --user or pipx) is usually not on PATH. Add its usual locations; BENCH_BIN_DIR overrides.
export PATH="${BENCH_BIN_DIR:+$BENCH_BIN_DIR:}$HOME/.local/bin:/usr/local/bin:$PATH"
if ! command -v bench >/dev/null; then
	echo "::error::bench not found on the server (PATH=$PATH). Log in as $(whoami), run 'command -v bench', and add that folder above."
	exit 1
fi

cd "$BENCH_PATH/apps/jalipartners"

step "Checking out $BRANCH at $SHA"
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
	echo "::error::apps/jalipartners has uncommitted changes on the server; refusing to deploy."
	git status --short --untracked-files=no
	exit 1
fi
git fetch --quiet origin "$BRANCH"
git checkout --quiet -B "$BRANCH" "$SHA"
git log -1 --format='Now at %h %s'

cd "$BENCH_PATH"

step "Backing up $SITE"
bench --site "$SITE" backup

step "Migrating $SITE"
bench --site "$SITE" migrate

step "Building jalipartners assets"
bench build --app jalipartners

step "Clearing cache"
bench --site "$SITE" clear-cache

step "Restarting ($RESTART_COMMAND)"
eval "$RESTART_COMMAND"

step "Deployed $BRANCH $SHA to $SITE"
