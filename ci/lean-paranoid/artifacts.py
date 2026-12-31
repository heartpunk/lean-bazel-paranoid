"""Materialize the exact Bazel-built module tree for existing artifact-only tools."""

import json
import re
import sys
from pathlib import Path

workspace, destination = map(Path, sys.argv[1:])
workspace = workspace.resolve()
inventory = json.loads((workspace / "module-inventory.json").read_text())
if not inventory or destination.exists():
    raise ValueError("need a nonempty inventory and fresh destination")
seen = set()
for row in inventory:
    name = row["module"]
    if name in seen or not re.fullmatch(r"\w+(?:\.\w+)*", name):
        raise ValueError("invalid duplicate module: " + name)
    seen.add(name)
    suffixes = [".olean"]
    if row["is_module"]:
        suffixes += [".olean.private", ".olean.server", ".ir.sig", ".ir"]
    for suffix in suffixes:
        artifact = workspace / "bazel-bin" / (name + suffix)
        if not artifact.is_file():
            raise ValueError("missing built artifact " + str(artifact))
        path = destination / (name.replace(".", "/") + suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(artifact.resolve())
print(f"Materialized {len(seen)} Bazel-built modules")
