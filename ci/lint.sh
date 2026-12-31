#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

ruff check --no-cache .
ruff format --no-cache --check .
ty check ci/lean-paranoid

scripts=(ci/*.sh ci/lean-paranoid/*.sh bazel/lean/*.sh)
for script in "${scripts[@]}"; do bash -n "$script"; done
shellcheck "${scripts[@]}"
shfmt -ln bash -i 2 -ci -d "${scripts[@]}"
buildifier -lint=warn -mode=check bazel/lean/*.bzl
actionlint -config-file .github/actionlint.yaml .github/workflows/*.yml
nixfmt --check flake.nix
