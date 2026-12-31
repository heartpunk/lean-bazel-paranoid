#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
prefix=$1
scratch=$2
# Check the exact same downloaded export with the independently built
# native patched binary, changing only its input path. Preserve the
# existing native Bubblewrap boundary even in this extra parity check.
native="$scratch/native-parity"
mkdir -p "$native/tools"
cp bazel-bin/portable.ndjson "$native/portable.ndjson"
cmp bazel-bin/portable.ndjson "$native/portable.ndjson"
cp "$here/sandbox.py" "$native/tools/nanoda_bin"
chmod 755 "$native/tools/nanoda_bin"
python3 -I - "$prefix" "$native" bazel-bin/replay.nanoda.json <<'PYTHON'
import json
import pathlib
import sys
prefix, directory, config = sys.argv[1:]
root = pathlib.Path(directory)
(root / "tools/settings.json").write_text(json.dumps([prefix, []]))
contents = json.loads(pathlib.Path(config).read_text())
contents["export_file_path"] = "portable.ndjson"
(root / "config.json").write_text(json.dumps(contents))
PYTHON
(
  cd "$native"
  "$native/tools/nanoda_bin" config.json
)
echo 'Native patched Nanoda accepts the same export as remote portable patched Nanoda'
