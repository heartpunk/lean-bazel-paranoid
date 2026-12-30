"""Run checks against the artifacts produced by the ordinary Lean module graph."""

load("@ifrl_lean_tools//:tools.bzl", "LEAN")
load(":defs.bzl", "LeanModuleInfo")

_LeanRunfiles = provider(fields = ["entries"])

_ARTIFACT_SUFFIXES = [".olean", ".olean.private", ".olean.server", ".ir", ".ir.sig"]

def _collect(target, ctx):
    transitive = [
        dep[_LeanRunfiles].entries
        for attr_name in ["deps", "srcs", "transitive_deps"]
        for dep in getattr(ctx.rule.attr, attr_name, [])
        if _LeanRunfiles in dep
    ]
    entries = []
    if LeanModuleInfo in target:
        info = target[LeanModuleInfo]
        stem = info.name.replace(".", "/")
        source = getattr(ctx.rule.file, "src", None)
        priority = 1 if source != None else 0
        files = target[DefaultInfo].files.to_list() + [info.olean, info.server, info.ir, info.ir_sig]
        artifact_stem = info.olean.path[:-len(".olean")]
        for file in files:
            if file != None and file.path.startswith(artifact_stem):
                suffix = file.path[len(artifact_stem):]
                if suffix in _ARTIFACT_SUFFIXES:
                    entries.append(("imports/" + stem + suffix, file, priority))
        if source != None:
            entries.append(("sources/" + stem + ".lean", source, priority))
    return [_LeanRunfiles(entries = depset(entries, transitive = transitive))]

_runtime_aspect = aspect(implementation = _collect, attr_aspects = ["deps", "srcs", "transitive_deps"])

def _runfile_path(ctx, file):
    if file.short_path.startswith("../"):
        return file.short_path[3:]
    return ctx.workspace_name + "/" + file.short_path

def _runtime_files(ctx):
    files = {}
    priorities = {}
    for dep in ctx.attr.deps:
        for path, file, priority in dep[_LeanRunfiles].entries.to_list():
            current = priorities.get(path, -1)
            if priority == current and files[path] != file:
                fail("Multiple Lean artifacts supply {}: {} and {}".format(path, files[path].path, file.path))
            if priority > current:
                files[path] = file
                priorities[path] = priority
    for file in ctx.files._cache:
        relative = file.path.split("/lib/", 1)[1].split("/", 1)[1]
        path = "imports/" + relative
        if path not in files:
            files[path] = file

    return files

def _launcher(ctx):
    files = _runtime_files(ctx)
    import_root = "/".join([ctx.workspace_name, ".lean-checks", ctx.label.name])
    script = ctx.actions.declare_file(ctx.label.name + ".sh")
    ctx.actions.expand_template(
        template = ctx.file._template,
        output = script,
        substitutions = {
            "%{lean}": ctx.attr.local_lean or LEAN,
            "%{import_root}": import_root,
            "%{script}": _runfile_path(ctx, ctx.file.src) if ctx.file.src else "",
            "%{arguments}": " ".join(["'" + arg.replace("'", "'\\''") + "'" for arg in ctx.attr.check_args]),
            "%{audit}": "1" if ctx.attr.forbid_sorry_axiom else "0",
        },
        is_executable = True,
    )
    return [DefaultInfo(
        executable = script,
        runfiles = ctx.runfiles(
            files = ctx.files.data + ctx.files.src,
            root_symlinks = {import_root + "/" + path: file for path, file in files.items()},
        ),
    )]

_attrs = {
    "deps": attr.label_list(aspects = [_runtime_aspect]),
    "src": attr.label(allow_single_file = [".lean"]),
    "data": attr.label_list(allow_files = True),
    "check_args": attr.string_list(),
    "local_lean": attr.string(),
    "forbid_sorry_axiom": attr.bool(),
    "_cache": attr.label(default = Label("@ifrl_lean_artifacts//:artifacts")),
    "_template": attr.label(default = Label("//bazel/lean:lean_check.sh"), allow_single_file = True),
}

lean_check_test = rule(implementation = _launcher, attrs = _attrs, test = True)
lean_check_runner = rule(implementation = _launcher, attrs = _attrs, executable = True)

def _export_runner(ctx):
    files = _runtime_files(ctx)
    roots = []
    for src in ctx.files.roots:
        stem = src.short_path[:-len(".lean")]
        if files.get("sources/" + stem + ".lean") != src or "imports/" + stem + ".olean" not in files:
            fail("No matching compiled module for " + src.short_path)
        roots.append(stem.replace("/", "."))
    if not roots:
        fail("No Lean export roots")
    script = ctx.actions.declare_file(ctx.label.name + ".sh")
    ctx.actions.write(script, """#!/usr/bin/env bash
set -euo pipefail
runfiles=$(cd "$0.runfiles/imports" && pwd)
export LEAN_PATH="$runfiles"
export LEAN_NUM_THREADS=2 LEAN_ABORT_ON_PANIC=1
export PATH="%s:$PATH"
exec "%s/leanexport" %s
""" % (LEAN.rsplit("/", 1)[0], LEAN.rsplit("/", 1)[0], " ".join(["'" + r.replace("'", "'\\''") + "'" for r in sorted(roots)])), is_executable = True)
    return [DefaultInfo(
        executable = script,
        runfiles = ctx.runfiles(root_symlinks = {p: f for p, f in files.items() if p.startswith("imports/")}),
    )]

_lean_export_runner = rule(
    implementation = _export_runner,
    executable = True,
    attrs = {
        "roots": attr.label_list(allow_files = [".lean"]),
        "deps": _attrs["deps"],
        "_cache": _attrs["_cache"],
    },
)

def lean_export(name, roots, deps):
    """Export the full environment for the supplied library sources."""
    runner = name + "_runner"
    _lean_export_runner(name = runner, roots = roots, deps = deps, tags = ["manual"])
    native.genrule(
        name = name,
        tools = [":" + runner],
        outs = [name + ".ndjson"],
        cmd = "$(execpath :%s) > $@ && test -s $@" % runner,
        tags = ["manual"],
    )

def _selected_export_runner(ctx):
    files = _runtime_files(ctx)
    module = ctx.attr.module
    if "imports/" + module.replace(".", "/") + ".olean" not in files:
        fail("No matching compiled module for " + module)
    script = ctx.actions.declare_file(ctx.label.name + ".sh")
    ctx.actions.write(script, """#!/usr/bin/env bash
set -euo pipefail
runfiles=$(cd "$0.runfiles" && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
cp "$runfiles/%s" "$scratch/Main.lean"
cp "$runfiles/%s" "$scratch/Export.lean"
readarray -t declarations < "$runfiles/%s"
cd "$scratch"
export LEAN_PATH="$runfiles/imports:$PWD"
export LEAN_NUM_THREADS=2 LEAN_ABORT_ON_PANIC=1 LC_ALL=C
lean='%s'
export PATH="${lean%%/*}:$PATH"
"$lean" -o Export.olean Export.lean
"$lean" --run Main.lean '%s' -- "${declarations[@]}"
""" % (
        _runfile_path(ctx, ctx.file.main),
        _runfile_path(ctx, ctx.file.support),
        _runfile_path(ctx, ctx.file.declarations),
        ctx.attr.local_lean or LEAN,
        module,
    ), is_executable = True)
    return [DefaultInfo(
        executable = script,
        runfiles = ctx.runfiles(
            files = [ctx.file.main, ctx.file.support, ctx.file.declarations],
            root_symlinks = {p: f for p, f in files.items() if p.startswith("imports/")},
        ),
    )]

_lean_selected_export_runner = rule(
    implementation = _selected_export_runner,
    executable = True,
    attrs = {
        "module": attr.string(mandatory = True),
        "main": attr.label(mandatory = True, allow_single_file = [".lean"]),
        "support": attr.label(mandatory = True, allow_single_file = [".lean"]),
        "declarations": attr.label(mandatory = True, allow_single_file = True),
        "deps": _attrs["deps"],
        "local_lean": _attrs["local_lean"],
        "_cache": _attrs["_cache"],
    },
)

def lean_selected_export(name, module, main, support, declarations, deps, local_lean):
    """Export explicitly requested declarations from Bazel-built Lean artifacts."""
    runner = name + "_runner"
    _lean_selected_export_runner(
        name = runner,
        module = module,
        main = main,
        support = support,
        declarations = declarations,
        deps = deps,
        local_lean = local_lean,
        tags = ["manual"],
    )
    native.genrule(
        name = name,
        tools = [":" + runner],
        outs = [name + ".out"],
        cmd = "$(execpath :%s) > $@ && test -s $@" % runner,
        # The exporter uses a verified host Lean prefix, not a worker path.
        tags = ["manual", "no-remote"],
    )
