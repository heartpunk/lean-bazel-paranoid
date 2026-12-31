#!/usr/bin/env bash
set -euo pipefail
if ! command -v bwrap; then
  sudo apt-get update
  sudo apt-get install -y bubblewrap
fi
if ! bwrap --ro-bind / / true; then
  # Permit user namespaces for Bubblewrap alone on AppArmor runners.
  sudo apparmor_parser -r <<'PROFILE'
abi <abi/4.0>,
include <tunables/global>
profile bwrap /usr/bin/bwrap flags=(unconfined) {
  userns,
}
PROFILE
fi
bwrap --ro-bind / / true
