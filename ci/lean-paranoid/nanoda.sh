#!/usr/bin/env bash
# Build only the variants in use. Native installation is restricted to a
# fresh Elan prefix. The worker always gets a declared portable input.
set -euo pipefail
case "${1:-}" in native|portable|both) ;; *) exit 2 ;; esac
cd "$RUNNER_TEMP"
# Apache-2.0. Apply only the developer commit, never its branch ancestry.
stock=4c544ed4099c8227f07d5de77ad1e69fb0740a27
fix=9f2b66cfc5adca90231a863a16fc06226bed8f6a
mkdir nanoda
git init -q nanoda
cd nanoda
git fetch --no-tags --depth=2 https://github.com/ammkrn/nanoda_lib.git "$stock" "$fix"
git checkout --detach "$stock"
git diff --full-index "$fix^" "$fix" > ../nanoda.patch
echo "81809fb40a463b1c3499a13656a175031240fe167c64592b8bf143444a3176e7  ../nanoda.patch" | sha256sum -c
git apply --check ../nanoda.patch
git apply ../nanoda.patch
rustup toolchain install 1.89.0 --profile minimal --no-self-update
export CARGO_HOME="$RUNNER_TEMP/nanoda-cargo"
if [[ $1 != portable ]]; then
  cargo +1.89.0 build --release --locked --bin nanoda_bin

  # Lake uses its own sibling executable, regardless of PATH.
  prefix=$(lean --print-prefix)
  [[ "$(realpath "$prefix")" == "$ELAN_HOME"/toolchains/* ]]
  "$prefix/bin/lean" --version | grep -F 'version 4.36.0,'
  test -x "$prefix/bin/nanoda_bin"
  install -m 755 target/release/nanoda_bin "$prefix/bin/nanoda_bin"
  cmp target/release/nanoda_bin "$prefix/bin/nanoda_bin"
  sha256sum "$prefix/bin/nanoda_bin"
fi
if [[ $1 != native ]]; then
  rustup target add --toolchain 1.89.0 x86_64-unknown-linux-musl
  cargo +1.89.0 build --release --locked --target x86_64-unknown-linux-musl --bin nanoda_bin
  binary=target/x86_64-unknown-linux-musl/release/nanoda_bin
  test -x "$binary"
  readelf -l "$binary" > "$RUNNER_TEMP/nanoda-elf-programs"
  readelf -d "$binary" > "$RUNNER_TEMP/nanoda-elf-dynamic"
  if grep -q INTERP "$RUNNER_TEMP/nanoda-elf-programs" ||
     grep -q NEEDED "$RUNNER_TEMP/nanoda-elf-dynamic"; then
    echo "Expected statically linked portable checker" >&2
    exit 1
  fi
  sha256sum "$binary"
fi
