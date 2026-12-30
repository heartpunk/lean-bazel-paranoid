"""Verify the actual runner and inputs of each worker replay action."""
import hashlib
import json
import sys
from pathlib import Path

KERNELS = {
    "leanchecker": "leanchecker",
    "leanchecker_paranoid": "leanchecker-paranoid",
    "lean4lean": "lean4lean",
    "con_leche": "con-leche",
    "con_ron": "con-ron",
    "nanoda": "nanoda_bin",
    "axioms": "lean",
}


def records(text):
    decoder = json.JSONDecoder()
    while text.strip():
        text = text.lstrip()
        record, length = decoder.raw_decode(text)
        yield record
        text = text[length:]


def label(record):
    return record.get("targetLabel", "").split("//:")[-1]


def accepted(record, force):
    runner = record.get("runner")
    return (
        (runner == "remote" or
         (not force and runner == "remote cache hit"))
        and (not force or not record.get("cacheHit", False))
        and not record.get("status")
        and not record.get("exitCode", 0)
    )


def verify(spawns, patched_digest, worker, count, force):
    compiled = [r for r in spawns if r.get("mnemonic") == "LeanModule"]
    if len(compiled) != count or not all(accepted(r, force) for r in compiled):
        raise ValueError("Missing or nonremote proof compilation")
    export = [r for r in spawns if label(r) == "portable" and r.get("mnemonic") == "Genrule"]
    if len(export) != 1 or not accepted(export[0], force):
        raise ValueError("Missing or nonremote portable export")
    checks = [r for r in spawns if r.get("mnemonic") == "LeanReplay"]
    if len(checks) != len(KERNELS):
        raise ValueError("Expected seven replay actions")
    by_name = {label(r): r for r in checks}
    if set(by_name) != {"replay_" + name for name in KERNELS}:
        raise ValueError("Unexpected replay target inventory")
    export_digests = set()
    for name, executable in KERNELS.items():
        r = by_name["replay_" + name]
        if not accepted(r, force):
            raise ValueError("Nonremote or rejected replay target: " + name)
        paths = {item["path"]: item.get("digest", {}).get("hash")
                 for item in r.get("inputs", [])}
        shared = [digest for path, digest in paths.items()
                  if path.endswith("/portable.ndjson") and digest]
        if len(shared) != 1:
            raise ValueError("Missing export digest for " + name)
        export_digests.update(shared)
        commands = r.get("commandArgs", [])
        if name == "nanoda":
            path = "bazel/lean/nanoda_bin"
            if path not in commands or paths.get(path) != patched_digest:
                raise ValueError("Remote Nanoda did not consume the exact supplied patched binary")
        elif worker + "/bin/" + executable not in commands:
            raise ValueError("Unexpected checker executable for " + name)
        metrics = r.get("metrics", {})
        print(f"Replay {name}: {r['runner']}; "
              f"client spawn start={metrics.get('startTime', 'unavailable')}; "
              f"remote process duration={metrics.get('executionWallTime', 'unavailable')}")
    if len(export_digests) != 1:
        raise ValueError("Replay targets did not consume the same export digest")
    print(f"Shared portable export SHA-256: {next(iter(export_digests))}")
    print(f"Declared patched Nanoda SHA-256: {patched_digest}")
    print(f"Remote proof modules: {len(compiled)}; portable export: {export[0]['runner']}")


if __name__ == "__main__":
    spawns = list(records(Path(sys.argv[1]).read_text()))
    with Path(sys.argv[2]).open("rb") as binary:
        patched = hashlib.file_digest(binary, "sha256").hexdigest()
    count = len(json.loads(Path("module-inventory.json").read_text()))
    verify(spawns, patched, sys.argv[3], count, sys.argv[4] == "true")
