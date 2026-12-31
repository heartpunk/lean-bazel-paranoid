"""Independent consumers of a single Lean 4.36 export."""

load("@ifrl_lean_tools//:tools.bzl", "LEAN")

_BIN = LEAN.rsplit("/", 1)[0]
_KERNELS = {
    "leanchecker": ["--silent", "--from-export"],
    "leanchecker-paranoid": ["--silent", "--from-export"],
    "lean4lean": ["--import"],
    "con-leche": [],
    "con-ron": [],
}

def _replay(ctx):
    export = ctx.file.export
    name = ctx.attr.kernel
    inputs = [export]
    if name == "nanoda":
        config = ctx.actions.declare_file(ctx.attr.output_stem + ".nanoda.json")
        ctx.actions.write(config, json.encode({
            "export_file_path": export.path,
            "use_stdin": False,
            "permitted_axioms": ["propext", "Classical.choice", "Quot.sound"],
            "unpermitted_axiom_hard_error": False,
            "num_threads": 4,
            "nat_extension": True,
            "string_extension": True,
        }))
        inputs.append(config)
        if ctx.file.nanoda:
            # The portable patched checker is a declared executable input of
            # this action, not an untracked dependency on a worker's filesystem.
            inputs.append(ctx.file.nanoda)
            executable = ctx.file.nanoda.path
        else:
            executable = _BIN + "/nanoda_bin"
        argv = [executable, config.path]
    elif name == "axioms":
        inputs.append(ctx.file._audit)
        argv = [LEAN, "--run", ctx.file._audit.path, export.path]
    else:
        argv = [_BIN + "/" + name] + _KERNELS[name] + [export.path]
    result = ctx.actions.declare_file(ctx.attr.output_stem + "." + name + ".ok")
    ctx.actions.run_shell(
        inputs = inputs,
        outputs = [result],
        arguments = [result.path, name, export.path] + argv,
        command = """
set -eu
out=$1
name=$2
shift 2
test -s "$1"
shift
if [ "$name" = axioms ]; then
    "$@" > "$out"
    test -s "$out"
    exit 0
fi
"$@"
printf '%s\\n' "$name" > "$out"
""",
        env = {"LEAN_ABORT_ON_PANIC": "1", "LEAN_NUM_THREADS": "2", "PATH": _BIN + ":/bin:/usr/bin"},
        mnemonic = "LeanReplay",
        progress_message = "Checking " + export.basename + " with " + name,
    )
    return [DefaultInfo(files = depset([result]))]

_lean_replay = rule(
    implementation = _replay,
    attrs = {
        "export": attr.label(mandatory = True, allow_single_file = [".ndjson"]),
        "kernel": attr.string(mandatory = True, values = _KERNELS.keys() + ["nanoda", "axioms"]),
        "output_stem": attr.string(mandatory = True),
        "nanoda": attr.label(allow_single_file = True),
        "_audit": attr.label(default = Label("//bazel/lean:ParanoidAudit.lean"), allow_single_file = True),
    },
)

def lean_paranoid(name, export, nanoda = None, **kwargs):
    """Six kernel targets and one axiom target depend on the same export.

    Args:
        name: Aggregate target name and prefix for individual checks.
        export: The shared portable Lean export.
        nanoda: Optional declared executable for the patched checker.
        **kwargs: Common attributes such as tags, testonly and visibility.
    """
    targets = []
    for kernel in _KERNELS.keys() + ["nanoda", "axioms"]:
        target = name + "_" + kernel.replace("-", "_")
        _lean_replay(
            name = target,
            export = export,
            kernel = kernel,
            output_stem = name,
            nanoda = nanoda if kernel == "nanoda" else None,
            **kwargs
        )
        targets.append(":" + target)
    native.filegroup(name = name, srcs = targets, **kwargs)
