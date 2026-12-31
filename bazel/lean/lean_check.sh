#!/usr/bin/env bash
set -euo pipefail

runfiles=${RUNFILES_DIR:-${TEST_SRCDIR:-"$0.runfiles"}}
runfiles=$(cd "$runfiles" && pwd)
export LEAN_PATH="$runfiles/%{import_root}/imports"
export LEAN_SRC_PATH="$runfiles/%{import_root}/sources"
export LEAN_ABORT_ON_PANIC=1
lean='%{lean}'
source_cwd='%{source_cwd}'
script='%{script}'
names='%{declarations}'
audit='%{audit}'
export PATH="${lean%/*}:$PATH"
cd "$runfiles/${TEST_WORKSPACE:-_main}"
if [[ "$source_cwd" == 1 ]]; then
  cd "$LEAN_SRC_PATH"
  # PaperLib's module-system accepts a source header as a fallback and its
  # linter can skip missing custom plugins. Require every artifact up front.
  shopt -s globstar nullglob
  sources=(Papers/**/*.lean)
  ((${#sources[@]} > 0))
  for source in "${sources[@]}"; do test -s "$LEAN_PATH/${source%.lean}.olean"; done
  if [[ "$script" == */run-runLinter.lean ]]; then
    test -s "$LEAN_PATH/PaperLib/Meta/Linters.olean"
    test -s "$LEAN_PATH/Batteries/Tactic/Lint.olean"
  fi
fi
lean_command=("$lean")
if [[ -n "$script" ]]; then
  lean_command+=(--run "$runfiles/$script")
fi
# The template expands to zero or more separately shell-quoted words.
# shellcheck disable=SC1083
lean_command+=(%{arguments})
if [[ -n "$names" ]]; then
  readarray -t declarations <"$runfiles/$names"
  ((${#declarations[@]} > 0))
  # Preserve the audit path when the caller supplied a declaration list.
  set -- -- "${declarations[@]}"
fi
if [[ "$audit" != 1 ]]; then
  exec "${lean_command[@]}" "$@"
fi

scratch=$(mktemp -d "${TEST_TMPDIR:-${TMPDIR:-/tmp}}/lean-check.XXXXXXXX")
trap 'rm -rf "$scratch"' EXIT
"${lean_command[@]}" "$@" 2>&1 | tee "$scratch/audit.log"
while IFS= read -r line || [[ -n "$line" ]]; do
  if [[ "$line" =~ (^|[^[:alnum:]_])sorryAx([^[:alnum:]_]|$) ]]; then
    echo 'Proof audit found sorryAx' >&2
    exit 1
  fi
done <"$scratch/audit.log"
