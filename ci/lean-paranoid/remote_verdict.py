"""Verify the actual runner, command and export input of each replay action."""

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


def verify_replay(spawns, export, tools, patched_digest=None):
    """Match each replay.bzl action to the producer and the intended checker."""
    outputs = [
        item
        for item in export.get("actualOutputs", [])
        if item["path"].endswith("/portable.ndjson")
    ]
    if len(outputs) != 1 or not outputs[0].get("digest", {}).get("hash"):
        raise ValueError("Missing portable export output digest")
    portable = outputs[0]["path"]
    digest = outputs[0]["digest"]["hash"]
    directory = Path(portable).parent
    for row in spawns:
        if row.get("mnemonic") != "LeanReplay":
            continue
        # require_actions has already checked the complete target inventory.
        name = label(row).removeprefix("replay_")
        kernel = name.replace("_", "-")
        inputs = {
            item["path"]: item.get("digest", {}).get("hash") for item in row.get("inputs", [])
        }
        exports = {p: h for p, h in inputs.items() if p.endswith("/portable.ndjson")}
        if exports != {portable: digest}:
            raise ValueError("Checker input differs from portable export: " + name)
        executable = str(tools / KERNELS[name])
        args = [portable]
        if name == "nanoda":
            if patched_digest is not None:
                executable = "bazel/lean/nanoda_bin"
                if inputs.get(executable) != patched_digest:
                    raise ValueError("Different portable Nanoda binary")
            config = str(directory / "replay.nanoda.json")
            if not inputs.get(config):
                raise ValueError("Missing Nanoda config input")
            args = [config]
        elif name == "axioms":
            args = ["--run", "bazel/lean/ParanoidAudit.lean", portable]
        elif name.startswith("leanchecker"):
            args = ["--silent", "--from-export", portable]
        elif name == "lean4lean":
            args = ["--import", portable]
        # The shell path and script precede these positional arguments.
        marker = str(directory / f"replay.{kernel}.ok")
        expected = [marker, kernel, portable, executable, *args]
        if row.get("commandArgs", [])[-len(expected) :] != expected:
            raise ValueError("Unexpected replay command: " + name)
        if patched_digest is not None:
            metrics = row.get("metrics", {})
            print(
                f"Replay {name}: {row['runner']}; "
                f"client spawn start={metrics.get('startTime', 'unavailable')}; "
                f"remote process duration={metrics.get('executionWallTime', 'unavailable')}"
            )
    print(f"Shared portable export SHA-256: {digest}")


def verify_fixture(spawns, audit):
    """Test the observed execution against the independent tests/replay inventory."""
    for kind, targets in [
        ("LeanModule", ["Replay", "Replay.Input", "Replay.Left", "Replay.Right"]),
        ("LeanExport", ["portable"]),
        ("LeanReplay", ["replay_" + name for name in KERNELS]),
    ]:
        require_actions(spawns, kind, targets, False, remote=False)
    [export] = [r for r in spawns if r.get("mnemonic") == "LeanExport"]
    verify_replay(spawns, export, Path.cwd() / "ifrl_lean_tools")
    if set(audit.strip().removeprefix("axioms=").split(",")) != {
        "propext",
        "Quot.sound",
        "Classical.choice",
    }:
        raise ValueError("Unexpected axiom footprint in pinned replay fixture")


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
    require_actions(spawns, "LeanReplay", ["replay_" + name for name in KERNELS], force)
    verify_replay(spawns, export[0], Path(worker) / "bin", patched_digest)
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
