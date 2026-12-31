#!/usr/bin/env bash
set -euo pipefail
if [[ "$1" == bazel && "${REQUIRE_UNCACHED_REMOTE_REPLAY:-false}" == true &&
      "${REMOTE_REPLAY:-false}" != true ]]; then
  echo "require-uncached-remote-replay requires remote-replay on a trusted event" >&2
  exit 2
fi
here=$(cd "$(dirname "$0")" && pwd)
scratch=$(mktemp -d "$RUNNER_TEMP/paranoid.XXXXXXXX")
token=$(cat /proc/sys/kernel/random/uuid)
echo "::stop-commands::$token"
cleanup() {
  # Raw diagnostics and auth never become GitHub artifacts.
  rm -f "$scratch/auth.rc" "$scratch/replay-grpc.log" "$scratch/replay-exec.json"
  echo "::$token::"
}
trap cleanup EXIT
if [[ $1 == lake ]]; then
  lake check --paranoid 2>&1 | tee "$scratch/lake.log"
  python3 -I "$here/verdict.py" lake "$scratch/lake.log" >> "$GITHUB_OUTPUT"
else
  prefix=$(lean --print-prefix)
  [[ "$(realpath "$prefix")" == "$ELAN_HOME"/toolchains/* ]]
  test "$("$prefix/bin/lean" --githash)" = 611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9
  bash "$here/install.sh" bazel "$scratch/bazel"

  if [[ "${REMOTE_REPLAY:-false}" == true ]]; then
    # The only current dependency-free remote consumer. Other profiles keep
    # their validated isolated local replay until their worker closure is pinned.
    test "${GITHUB_REPOSITORY#*/}" = formalized-papers
    test -n "${BUILDBUDDY_API_KEY:-}"
    umask 077
    printf 'build:buildbuddy --remote_header=x-buildbuddy-api-key=%s\nbuild:buildbuddy --bes_header=x-buildbuddy-api-key=%s\n' \
      "$BUILDBUDDY_API_KEY" "$BUILDBUDDY_API_KEY" > "$scratch/auth.rc"
    unset BUILDBUDDY_API_KEY
    image=ghcr.io/heartpunk/ifrl-buildbuddy-worker@sha256:5e8c35447874a7736ac3d60631fd9ec8a207df471e734f90d7035112f7c76176
    worker=/nix/store/k1ldwi04jfaj1sn0p580lj0yhhdwngwx-lean
    patched="$RUNNER_TEMP/nanoda/target/x86_64-unknown-linux-musl/release/nanoda_bin"
    test -x "$patched"
    python3 -I "$here/graph.py" "$PWD" formalized-papers "$DECLARATION" "$scratch/ws" "$prefix" worker "$worker" "$patched"
    cd "$scratch/ws"
    flags=( --config=buildbuddy --remote_default_exec_properties="container-image=docker://$image"
      --strategy=RunfilesTree=local --shell_executable=/bin/bash --action_env=PATH=/bin:/usr/bin
      --incompatible_autoload_externally= --remote_upload_local_results=false
      --remote_cache_compression --experimental_remote_cache_chunking
      --noslim_profile --experimental_profile_include_target_label
      --experimental_profile_include_primary_output
      --remote_grpc_log="$scratch/replay-grpc.log" --execution_log_json_file="$scratch/replay-exec.json" )
    if [[ "${REQUIRE_UNCACHED_REMOTE_REPLAY:-false}" == true ]]; then
      flags+=( --noremote_accept_cached )
    fi
    "$scratch/bazel" --batch --nosystem_rc --nohome_rc --noworkspace_rc --output_user_root="$scratch/output" \
      --bazelrc="$here/../../bazel/buildbuddy.bazelrc" --bazelrc="$scratch/auth.rc" \
      build "${flags[@]}" //:portable //:replay
    python3 -I "$here/remote_verdict.py" "$scratch/replay-exec.json" "$patched" "$worker" "${REQUIRE_UNCACHED_REMOTE_REPLAY:-false}"
    rm -f "$scratch/auth.rc"
    if [[ "${REQUIRE_UNCACHED_REMOTE_REPLAY:-false}" == true ]]; then
      bash "$here/native-parity.sh" "$prefix" "$scratch"
    fi
  else
    python3 -I "$here/graph.py" "$PWD" "${GITHUB_REPOSITORY#*/}" "$DECLARATION" "$scratch/ws" "$prefix"
    cd "$scratch/ws"
    # The tools implement the bubblewrap boundary. Do not execute any caller rc,
    # BUILD or repository rules. Limit concurrent memory-heavy replays on hosted VMs.
    targets=(//:replay)
    if [[ "${GITHUB_REPOSITORY#*/}" == lean-bazel-paranoid ]]; then
      targets=(--execution_log_json_file="$scratch/replay-exec.json" //:proofs //:replay)
    fi
    "$scratch/bazel" --batch --ignore_all_rc_files --output_user_root="$scratch/output" \
      build --spawn_strategy=local --jobs=2 --incompatible_autoload_externally= "${targets[@]}"
    if [[ "${GITHUB_REPOSITORY#*/}" == lean-bazel-paranoid ]]; then
      python3 -I "$here/remote_verdict.py" "$scratch/replay-exec.json" fixture
    fi
  fi
  python3 -I "$here/verdict.py" bazel bazel-bin >> "$GITHUB_OUTPUT"
fi
