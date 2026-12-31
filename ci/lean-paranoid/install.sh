#!/usr/bin/env bash
# Shared hosted-runner bootstrap for the reusable workflow and pinned integration.
set -euo pipefail
case "$1" in
  lean)
    test "$(cat "$2/lean-toolchain")" = "$ELAN_TOOLCHAIN"
    cd "$RUNNER_TEMP"
    ELAN_HOME=$(mktemp -d "$RUNNER_TEMP/elan.XXXXXXXX")
    export ELAN_HOME
    echo "ELAN_HOME=$ELAN_HOME" >> "$GITHUB_ENV"
    echo "$ELAN_HOME/bin" >> "$GITHUB_PATH"
    curl -fsSL --retry 3 -o elan.tar.gz https://github.com/leanprover/elan/releases/download/v4.5.0/elan-x86_64-unknown-linux-gnu.tar.gz
    echo "797beeb1244d07a6887942f85b32b5c03339c5a69adbb24ffa6ca747eb6bd5e4  elan.tar.gz" | sha256sum -c
    tar xzf elan.tar.gz
    ./elan-init -y --no-modify-path --default-toolchain none
    "$ELAN_HOME/bin/elan" toolchain install "$ELAN_TOOLCHAIN"
    ;;
  bazel)
    curl -fsSL --retry 3 -o "$2" https://releases.bazel.build/9.2.0/release/bazel-9.2.0-linux-x86_64
    echo "7668a95db1250f12c40407251e4e203b4ec8bf39bc495d2f485b2d8c99048694  $2" | sha256sum -c -
    chmod +x "$2"
    ;;
  *)
    echo "Usage: $0 lean PROJECT | bazel OUTPUT" >&2
    exit 2
    ;;
esac
