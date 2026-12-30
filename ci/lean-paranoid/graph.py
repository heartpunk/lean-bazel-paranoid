"""Create a fresh Bazel workspace from source files only, never caller BUILD code."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

RULES = Path(__file__).resolve().parents[2] / "bazel/lean"
# Fail closed if a package changes its targets, source layout or options.
PROFILES = {
    "ifrl": (
        "03964c06a911260d2a38dfb96509c35ab7c7271ac3891b9feab52cd3082c3691",
        "LeanChecks",
    ),
    "ayxg": (
        "b7345069f3b25c1102384b91d2168fb35a8493882641a9d65f91edd3f014fa83",
        "Ayxg",
    ),
    "wruh": (
        "9bf02323492d3d07df06b6fcfdd4427b82a6c0148676b2e9992ada1ca3ea2549",
        "Wruh",
    ),
    "utem": (
        "5a6aa7e67f59ea2c72ce6e3b6027a629f798c1959635d31a89dff66b18730477",
        "UtemReborn FutamuraCore FirstFutamura Reference",
    ),
    "equanimity": (
        "3054e3ca68e731ed69ae65eb464bb25c351db84df4f4d24fbeb1506a53f39642",
        "Equanimity Domains Ports StageExecution FetchDecodeStep LayerOneSketch",
    ),
    "ixyk": (
        "7e7afa532073c1a61cf7075963e68c9a032a235c12ddffc7fff1fb0abda4e0e7",
        "Ixyk",
    ),
}
IXYK = {
    "lean_lib Ixyk": "Ixyk",
    "lean_exe «ixyk-golden-check» where": "Ixyk.GoldenCheck",
    "lean_exe «ixyk-differential-eval» where": "Ixyk.DifferentialEval",
}
IMPORT = re.compile(
    r"^\s*(?:(?:public|private|meta)\s+)*import\s+(all\s+)?([\w.]+)", re.MULTILINE
)
MODULE = re.compile(r"^module\s*(?:--.*)?$", re.MULTILINE)


def regular(base, path):
    if (
        path.resolve() != path.absolute()
        or not path.is_relative_to(base)
        or not path.is_file()
    ):
        raise ValueError(f"expected regular input {path}")
    return path.read_text()


PAPER_STANDALONE_PROFILES = {
    "2646cdbcc767200f6c853f744ffe439a372b0cfd670e6752ee3f89ae6f91dd43",
    "967332ad2b91850b371646216e5bf9874d580bcc58923734b77c14b01d0bed99",
    "8d665efa84c10872aac8c79f606c361b06133201ce17602e3b6b4b745f92252b",
    "abe791c780fc809c876f70c9364edca3a334f768ae3fbb2cebd81a5b61bd40c5",
    "505d81800eca6780016a6e5bc1eaeb9d06b6b608504a5800eed0587408a24004",
    "da1f386063a00d5ea57657787eb78d54ea39a2641d3ae2614a252ba345b50f28",
    "c59af4b8c39784abf1bf52f18ea2160072662aa2035c275d1a197f36a2381bfb",
    "7c3349228c0d0a259004b66f5d207556f6123c387bcb832aba5f4d6b0c76e1e3",
    "6a651176b4decc2c33674f2cab73ef9573e043fdc34f1e0ecf1521c0609e8f84",
}


def flatten_options(options, prefix=""):
    out = {}
    for key, value in options.items():
        name = prefix + key
        if isinstance(value, dict):
            out.update(flatten_options(value, name + "."))
        else:
            out[name] = value
    return out


def paper_modules(project, standalone=False):
    # Only this reviewed Lake configuration is admitted; additions or changed
    # options require review of this profile, as with the original IFRL profiles.
    config = regular(project, project / "lakefile.toml")
    digest = hashlib.sha256(config.encode()).hexdigest()
    admitted = PAPER_STANDALONE_PROFILES if standalone else {"260eda9dba63c1f711127a0ebfecec3e78834bfdfd6e0c80b06ce236c75423e6"}
    if digest not in admitted:
        raise ValueError("review the changed formalized-papers default module profile")
    lake = tomllib.loads(config)
    package = lake["name"]
    opts = flatten_options(lake.get("leanOptions", {}))
    if not standalone:
        opts.update({
            "weak.linter.unusedVariables": True,
            "weak.linter.unusedSimpArgs": True,
            "weak.linter.deprecated": True,
            "weak.linter.extra.unreachableTactic": True,
        })
    modules = {}
    roots = []
    default = set(lake["defaultTargets"])
    libs = {lib["name"]: lib for lib in lake["lean_lib"]}
    if default != set(libs):
        raise ValueError("expected all declared paper libraries in default targets")
    for target in lake["defaultTargets"]:
        lib = libs[target]
        directory = project / lib.get("srcDir", ".")
        names = lib.get("roots", [target])
        files = []
        for name in names:
            stem = directory / name.replace(".", "/")
            files.extend([stem.with_suffix(".lean"), *sorted(stem.rglob("*.lean"))])
        for glob in lib.get("globs", []):
            if not glob.endswith(".+"):
                raise ValueError("unsupported Lake glob: " + glob)
            stem = directory / glob[:-2].replace(".", "/")
            files.extend(sorted(stem.rglob("*.lean")))
        for path in files:
            module = ".".join(path.relative_to(directory).with_suffix("").parts)
            if module in modules or not re.fullmatch(r"[\w.]+", module):
                raise ValueError("duplicate or unsupported module: " + module)
            regular(project, path)
            modules[module] = (path, package)
            roots.append(module)
    # All first-party proof sources must be in this inventory, not just a
    # transitive subset imported by a convenient root.
    proof_sources = set()
    for directory, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if not d.startswith(".") and
                   not (Path(directory) == project and d == "checks")]
        proof_sources.update(Path(directory) / f for f in files if
                             f.endswith(".lean") and f != "lakefile.lean")
    if proof_sources != {path for path, _ in modules.values()}:
        raise ValueError("proof module inventory mismatch")
    tracked = {
        project / os.fsdecode(path)
        for path in subprocess.check_output(
            ["git", "-C", str(project), "ls-files", "-z", "--", "*.lean"]
        ).split(b"\0")
        if path
    }
    tracked_proofs = {p for p in tracked if p.name != "lakefile.lean"
                      and p.relative_to(project).parts[0] != "checks"}
    if tracked_proofs != proof_sources:
        raise ValueError("tracked proof inventory differs from source inventory")
    return modules, roots, package, opts


def graph(project, repo, declaration, workspace, worker=False, local_lean="", patched_nanoda=False):
    paper_options = None
    if repo in ("formalized-papers", "formalized-paper"):
        modules, roots, package, paper_options = paper_modules(project, standalone=repo == "formalized-paper")
        libraries = [(project, package, "")]
    else:
        digest, targets = PROFILES[repo]
        config = regular(
            project, project / ("lakefile.toml" if repo == "ifrl" else "lakefile.lean")
        )
        if repo == "ixyk":
            targets = IXYK[declaration]
            marker = "@[default_target]\n" + declaration
            if config.count(marker) != 1:
                raise ValueError("wrong default")
            config = config.replace(marker, declaration)
        if hashlib.sha256(config.encode()).hexdigest() != digest:
            raise ValueError("review the changed default module profile")
        base = project / "design" if repo == "equanimity" else project
        packages = project / ".lake/packages"
        modules = {}
        roots = []
        libraries = [
            (
                base,
                {"utem": "utemReborn", "ifrl": "ifrlLeanArtifacts"}.get(repo, repo),
                targets,
            )
        ]
        if repo in ("ayxg", "wruh", "utem", "equanimity"):
            manifest = json.loads(regular(project, project / "lake-manifest.json"))
            pins = {p["name"]: p["rev"] for p in manifest["packages"]}
            for p in json.loads((RULES / "lake-manifest.json").read_text())["packages"]:
                if pins.get(p["name"]) != p["rev"]:
                    raise ValueError("dependency drift: " + p["name"])
            for pkg, names in [
                ("floatlib", "FloatLib"),
                ("ayxg", "Ayxg"),
                ("wruh", "Wruh"),
                ("utemReborn", "UtemReborn FutamuraCore FirstFutamura Reference"),
            ]:
                if pkg in pins:
                    libraries.append((packages / pkg, pkg, names))
        for directory, package, names in libraries:
            for name in names.split():
                stem = directory / name.replace(".", "/")
                files = [stem.with_suffix(".lean"), *sorted(stem.rglob("*.lean"))]
                for path in files:
                    module = ".".join(path.relative_to(directory).with_suffix("").parts)
                    if module in modules or not re.fullmatch(r"[\w.]+", module):
                        raise ValueError(module)
                    modules[module] = (path, package)
                    if directory == base and (repo in ("ayxg", "wruh") or module == name):
                        roots.append(module)
        if repo == "ixyk" and targets != "Ixyk":
            for path in (base / "Ixyk").rglob("*.lean"):
                modules[".".join(path.relative_to(base).with_suffix("").parts)] = (
                    path,
                    "ixyk",
                )
    rules = [
        'load("//bazel/lean:defs.bzl", "lean_module")',
        'load("//bazel/lean:lean_checks.bzl", "lean_export", "lean_check_test", "lean_check_runner")',
        'load("//bazel/lean:replay.bzl", "lean_paranoid")',
    ]
    seen = set()

    def visit(name):
        if name in seen:
            return
        seen.add(name)
        path, package = modules[name]
        source = regular(project, path)
        local = {
            dep: bool(all_) for all_, dep in IMPORT.findall(source) if dep in modules
        }
        for dep in sorted(local):
            visit(dep)
        stem = name.replace(".", "/")
        dest = workspace / (stem + ".lean")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(source)
        options = {}
        if paper_options is not None and package == libraries[0][1]:
            options = paper_options
        elif package == "floatlib":
            options = {
                "autoImplicit": False,
                "relaxedAutoImplicit": False,
                "pp.unicode.fun": True,
            }
        elif package in ("ayxg", "utemReborn", "equanimity", "wruh"):
            options = {"weak.linter.concreteInstances": False}
        flags = ["-DwarningAsError=true"] if paper_options is not None and package == libraries[0][1] else []
        deps = [":" + d for d in sorted(local)]
        private = sorted(d for d in local if local[d])
        report = package == "formalized-papers-checks" and name != "checks.CI"
        report_arg = ", report=True" if report else ""
        rules.append(
            f'lean_module(name={name!r}, module_name={name!r}, src="{stem}.lean", '
            f"package_name={package!r}, options={options!r}, legacy={not MODULE.search(source)!r}, "
            f"transitive_imports=True, deps={deps!r}, private_imports={private!r}, worker={worker!r}, flags={flags!r}{report_arg})"
        )

    for name in roots:
        visit(name)
    # LeanLib.recCollectLocalModules also visits local imports of each
    # default. A Glob.one does not include unrelated sibling executables.
    roots = sorted(name for name in seen if modules[name][1] == libraries[0][1])
    sources = [name.replace(".", "/") + ".lean" for name in roots]
    deps = [":" + name for name in roots]
    rules.append(f'filegroup(name="proofs", srcs={deps!r})')
    if repo in ("formalized-papers", "formalized-paper"):
        inventory = [{"module": name, "is_module": bool(MODULE.search(regular(project, modules[name][0])))}
                     for name in roots]
        (workspace / "module-inventory.json").write_text(json.dumps(inventory, sort_keys=True))
    if repo == "formalized-papers":
        checks = []
        for path in sorted((project / "checks").rglob("*.lean")):
            regular(project, path)
            module = ".".join(path.relative_to(project).with_suffix("").parts)
            modules[module] = (path, "formalized-papers-checks")
            visit(module)
            checks.append(":" + module)
        if not checks or ":checks.CI" not in checks:
            raise ValueError("missing paper checks")
        rules.append(f'filegroup(name="checks", srcs={checks!r})')
        reports = [name for name in checks if name != ":checks.CI"]
        rules.append(f'filegroup(name="reports", srcs={reports!r}, output_group="report")')
        audits = []
        for start in range(0, len(roots), 12):
            batch = roots[start:start + 12]
            inputs = [":" + name for name in batch]
            for kind in ("lint", "axioms"):
                name = f"{kind}_{start // 12}"
                args = ["bazel-" + kind, *batch]
                rules.append(f'lean_check_test(name={name!r}, src="checks/CI.lean", deps={inputs!r}, check_args={args!r}, local_lean={local_lean!r})')
                audits.append(":" + name)
        rules.append(f'test_suite(name="audit", tests={audits!r})')
        rules.append(f'lean_check_runner(name="paperlib", src="checks/CI.lean", deps=[":checks.CI"], local_lean={local_lean!r})')
    rules.append(f'lean_export(name="portable", roots={sources!r}, deps={deps!r})')
    if not worker or patched_nanoda:
        nanoda = ', nanoda="//bazel/lean:nanoda_bin"' if patched_nanoda else ""
        rules.append(f'lean_paranoid(name="replay", export=":portable"{nanoda})')
    (workspace / "BUILD.bazel").write_text("\n".join(rules) + "\n")
    print(f"{len(seen)} Bazel modules, roots: {roots}")


def prepare(project, repo, declaration, workspace, prefix, mode="sandbox", worker_prefix="", patched_nanoda=""):
    (workspace / "bazel/lean").mkdir(parents=True)
    for name in [
        "defs.bzl",
        "lean_checks.bzl",
        "replay.bzl",
        "ParanoidAudit.lean",
        "lean_check.sh",
    ]:
        shutil.copyfile(RULES / name, workspace / "bazel/lean" / name)
    exported = ["ParanoidAudit.lean", "lean_check.sh"]
    if patched_nanoda:
        if mode != "worker":
            raise ValueError("a declared patched Nanoda tool is only for worker replay")
        binary = Path(patched_nanoda)
        if binary.resolve() != binary.absolute() or not binary.is_file() or not os.access(binary, os.X_OK):
            raise ValueError("expected regular executable patched Nanoda binary")
        shutil.copy2(binary, workspace / "bazel/lean/nanoda_bin")
        exported.append("nanoda_bin")
    (workspace / "bazel/lean/BUILD.bazel").write_text(f"exports_files({exported!r})")
    if mode not in ("sandbox", "direct", "worker"):
        raise ValueError(mode)
    if mode == "worker" and not re.fullmatch(r"/nix/store/[a-z0-9]{32}-lean", worker_prefix):
        raise ValueError("worker mode requires the immutable image's exact Nix Lean prefix")
    if mode != "worker" and worker_prefix:
        raise ValueError("worker prefix supplied for non-worker mode")
    graph(project, repo, declaration, workspace, worker=mode == "worker",
          local_lean=prefix + "/bin/lean" if mode == "worker" else "",
          patched_nanoda=bool(patched_nanoda))
    with (workspace / "MODULE.bazel").open("w") as module:
        module.write('module(name="ifrl")\n')
        for name in ("ifrl_lean_tools", "ifrl_lean_artifacts"):
            directory = workspace / name
            directory.mkdir()
            (directory / "MODULE.bazel").write_text(f'module(name="{name}")')
            (directory / "BUILD.bazel").write_text(
                'filegroup(name="artifacts", srcs=[], visibility=["//visibility:public"])'
            )
            module.write(f'bazel_dep(name="{name}", version="1.0")\n')
            module.write(f'local_path_override(module_name="{name}", path="{name}")\n')
    tools = workspace / "ifrl_lean_tools"
    if mode != "sandbox":
        # Ordinary trusted local or pinned worker Bazel actions. The reusable
        # workflow still defaults to the isolated Bubblewrap mode.
        executable = (worker_prefix if mode == "worker" else prefix) + "/bin/lean"
        (tools / "tools.bzl").write_text("LEAN = " + json.dumps(executable) + "\n")
        return
    (tools / "tools.bzl").write_text(f'LEAN = "{tools}/lean"\n')
    # This workspace and its Bazel output base are unique to a single job. Only
    # third-party Mathlib cache directories are mounted into compiler actions.
    libraries = []
    for pkg in json.loads((RULES / "lake-manifest.json").read_text())["packages"]:
        if pkg["name"] == "floatlib":
            continue
        library = project / ".lake/packages" / pkg["name"] / ".lake/build/lib/lean"
        if library.is_dir() and library.resolve() == library:
            libraries.append(str(library))
    (tools / "settings.json").write_text(json.dumps([prefix, libraries]))
    for tool in (
        "lean",
        "leanexport",
        "leanchecker",
        "leanchecker-paranoid",
        "lean4lean",
        "nanoda_bin",
        "con-ron",
        "con-leche",
    ):
        shutil.copyfile(Path(__file__).with_name("sandbox.py"), tools / tool)
        (tools / tool).chmod(0o755)


if __name__ == "__main__":
    prepare(
        Path(sys.argv[1]).resolve(),
        sys.argv[2],
        sys.argv[3],
        Path(sys.argv[4]),
        sys.argv[5],
        sys.argv[6] if len(sys.argv) > 6 else "sandbox",
        sys.argv[7] if len(sys.argv) > 7 else "",
        sys.argv[8] if len(sys.argv) > 8 else "",
    )
