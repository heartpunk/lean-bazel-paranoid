#!/usr/bin/env bash
# Run the actual consumer checkout with this candidate library and its own
# source revision on the receipt. Requires the same tools as the hosted job.
set -euo pipefail
export LEAN_BAZEL_PARANOID_ROOT
LEAN_BAZEL_PARANOID_ROOT=$(cd "$(dirname "$0")/.." && pwd)
project=$(cd "$1" && pwd)
export GITHUB_SHA TARGET=. GITHUB_OUTPUT
GITHUB_SHA=$(git -C "$project" rev-parse HEAD)
scratch=$(mktemp -d "${RUNNER_TEMP:-/tmp}/integration.XXXXXXXX")
GITHUB_OUTPUT="$scratch/receipt"
trap 'rm -f "$scratch/auth.rc" "$GITHUB_OUTPUT"; rmdir "$scratch"' EXIT
case "${LEAN_BAZEL_MODE:?Select sandbox or worker}" in
  worker)
    export IFRL_BUILDBUDDY_IMAGE=ghcr.io/heartpunk/ifrl-buildbuddy-worker@sha256:5e8c35447874a7736ac3d60631fd9ec8a207df471e734f90d7035112f7c76176
    export LEAN_WORKER_PREFIX=/nix/store/k1ldwi04jfaj1sn0p580lj0yhhdwngwx-lean
    export PATCHED_NANODA=${PATCHED_NANODA:-"$RUNNER_TEMP/nanoda/target/x86_64-unknown-linux-musl/release/nanoda_bin"}
    if [[ -n "${BUILDBUDDY_API_KEY:-}" ]]; then
      umask 077
      export BUILDBUDDY_RC="$scratch/auth.rc"
      printf 'build:buildbuddy --remote_header=x-buildbuddy-api-key=%s\nbuild:buildbuddy --bes_header=x-buildbuddy-api-key=%s\n' \
        "$BUILDBUDDY_API_KEY" "$BUILDBUDDY_API_KEY" >"$BUILDBUDDY_RC"
    fi
    test -s "${BUILDBUDDY_RC:?A worker build requires BuildBuddy credentials}"
    ;;
  sandbox) ;;
  *) exit 2 ;;
esac
unset BUILDBUDDY_API_KEY
"$project/checks/bazel.sh" ci
BAZEL=$(sed -n 's/^receipt=//p' "$GITHUB_OUTPUT") \
  python3 -I "$LEAN_BAZEL_PARANOID_ROOT/ci/lean-paranoid/verdict.py" validate
