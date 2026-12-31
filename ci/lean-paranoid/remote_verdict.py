"""Verify the actual runner and inputs of each worker replay action."""

import hashlib
import json
import sys
from collections import Counter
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
    offset = 0
    while offset < len(text):
        if text[offset].isspace():
            offset += 1
            continue
        record, offset = decoder.raw_decode(text, offset)
        yield record


def execution_log(path):
    # Keep only the checker inputs. Import runfiles dominate the full log.
    for record in records(path.read_text()):
        if record.get("mnemonic") != "LeanReplay":
            record.pop("inputs", None)
            record.pop("commandArgs", None)
        yield record


def label(record):
    target = record.get("targetLabel", "")
    for prefix in ("//:", "@@//:", "@@_main//:"):
        if target.startswith(prefix):
            return target.removeprefix(prefix)
    return ""


def accepted(record, force):
    runner = record.get("runner")
    return (
        (runner == "remote" or (not force and runner == "remote cache hit"))
        and (not force or not record.get("cacheHit", False))
        and not record.get("status")
        and not record.get("exitCode", 0)
    )


def require_actions(spawns, mnemonic, targets, force, remote=True):
    rows = [r for r in spawns if r.get("mnemonic") == mnemonic]
    actual = Counter(label(r) for r in rows)
    expected = Counter(t.removeprefix(":") for t in targets)
    if not expected or actual != expected or any(n != 1 for n in actual.values()):
        raise ValueError(f"{mnemonic} missing {expected - actual}, extra {actual - expected}")
    for row in rows:
        if remote and not accepted(row, force):
            raise ValueError(f"Unexpected {mnemonic} runner or status: {label(row)}")
        if not remote and (
            row.get("runner") != "local" or row.get("status") or row.get("exitCode", 0)
        ):
            raise ValueError(f"Unexpected local {mnemonic} runner or status: {label(row)}")
    print(
        f"{mnemonic}: {len(actual)} distinct actions, no duplicates, "
        f"runners {dict(Counter(r['runner'] for r in rows))}"
    )


def verify_fixture(spawns, audit):
    """Test the observed execution against the independent tests/replay inventory."""
    for kind, targets in [
        ("LeanModule", ["Replay", "Replay.Input", "Replay.Left", "Replay.Right"]),
        ("LeanExport", ["portable"]),
        ("LeanReplay", ["replay_" + name for name in KERNELS]),
    ]:
        require_actions(spawns, kind, targets, False, remote=False)
    if "propext" not in audit.strip().removeprefix("axioms=").split(","):
        raise ValueError("Expected the replay fixture to use propext")


def verify_ci(spawns, modules, inventory, force, remote):
    require_actions(
        spawns,
        "LeanModule",
        modules + inventory["checks"] + inventory["tools"] + ["Export", "Main"],
        force,
        remote,
    )
    require_actions(spawns, "LeanExport", ["portable"], force, remote)
    for kind, mnemonic in [("lint", "LeanLint"), ("axioms", "LeanAxioms")]:
        require_actions(spawns, mnemonic, inventory["audits"][kind], force, remote)
    slugs = [item["package"].replace("-", "_") for item in inventory["papers"].values()]
    for mnemonic in ("PaperLint", "PaperModules", "PaperAxioms"):
        require_actions(spawns, mnemonic, [mnemonic + "_" + slug for slug in slugs], force, remote)
    require_actions(spawns, "PaperMetadata", ["metadata_" + slug for slug in slugs], False, False)
    for kind, suffix in [
        ("LeanSelectedExport", "_selected_export"),
        ("RocqComparison", "_comparison"),
    ]:
        require_actions(
            spawns,
            kind,
            ["ICTAC" + suffix, "TCS" + suffix],
            force,
            remote and kind == "LeanSelectedExport",
        )


def verify(spawns, patched_digest, worker, modules, force, export_kind="Genrule"):
    require_actions(spawns, "LeanModule", modules, force)
    export = [r for r in spawns if label(r) == "portable" and r.get("mnemonic") == export_kind]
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
        paths = {item["path"]: item.get("digest", {}).get("hash") for item in r.get("inputs", [])}
        shared = [
            digest for path, digest in paths.items() if path.endswith("/portable.ndjson") and digest
        ]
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
        print(
            f"Replay {name}: {r['runner']}; "
            f"client spawn start={metrics.get('startTime', 'unavailable')}; "
            f"remote process duration={metrics.get('executionWallTime', 'unavailable')}"
        )
    if len(export_digests) != 1:
        raise ValueError("Replay targets did not consume the same export digest")
    print(f"Shared portable export SHA-256: {next(iter(export_digests))}")
    print(f"Declared patched Nanoda SHA-256: {patched_digest}")
    print(f"Remote proof modules: {len(modules)}; portable export: {export[0]['runner']}")


if __name__ == "__main__":
    spawns = list(execution_log(Path(sys.argv[1])))
    if sys.argv[2:] == ["fixture"]:
        verify_fixture(spawns, Path("bazel-bin/replay.axioms.ok").read_text())
        sys.exit(0)
    modules = [m["module"] for m in json.loads(Path("module-inventory.json").read_text())]
    force = sys.argv[4] == "true"
    if len(sys.argv) == 6 and sys.argv[5] == "ci":
        inventory = json.loads(Path("ci-targets.json").read_text())
        verify_ci(spawns, modules, inventory, force, bool(sys.argv[3]))
    elif sys.argv[3]:
        with Path(sys.argv[2]).open("rb") as binary:
            patched = hashlib.file_digest(binary, "sha256").hexdigest()
        if len(sys.argv) == 6 and sys.argv[5] == "replay":
            # Lint, report and comparison failures must not mask an independent
            # replay verdict. Only the proof imports feed the portable export.
            roots = set(modules)
            spawns = [s for s in spawns if s.get("mnemonic") != "LeanModule" or label(s) in roots]
            verify(spawns, patched, sys.argv[3], modules, force, "LeanExport")
        else:
            verify(spawns, patched, sys.argv[3], modules, force)
    else:
        raise ValueError("missing replay worker prefix")
