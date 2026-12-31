"""Create a fresh Bazel workspace from source files only, never caller BUILD code."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from collections import defaultdict
from pathlib import Path

RULES = Path(__file__).resolve().parents[2] / "bazel/lean"
# Fail closed if a package changes its targets, source layout or options.
PROFILES = {
    "lean-bazel-paranoid": (
        "e69b21169858f356586a1445bd9dbe0ef2989268576ec0b5397eb9eb835e195e",
        "Replay",
    ),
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
IMPORT = re.compile(r"^\s*(?:(?:public|private|meta)\s+)*import\s+(all\s+)?([\w.]+)", re.MULTILINE)
MODULE = re.compile(r"^module\s*(?:--.*)?$", re.MULTILINE)


def regular(base, path):
    if path.resolve() != path.absolute() or not path.is_relative_to(base) or not path.is_file():
        raise ValueError(f"expected regular input {path}")
    return path.read_text()


# The compiler settings and dependency contract are reviewed here. Target
# names and the number of papers belong to the consuming repository.
PAPERLIB = {
    "name": "PaperLib",
    "git": "https://github.com/google-deepmind/formal-papers",
    "rev": "6fbdced1be1cb1154052f19f5ca64052e32dc819",
}
ROOT_OPTIONS = {"autoImplicit": False, "relaxedAutoImplicit": False}
PAPER_OPTIONS = {**ROOT_OPTIONS, "warningAsError": True, "warn": {"sorry": True}}
LINTED_OPTIONS = {
    **PAPER_OPTIONS,
    "pp": {"unicode": {"fun": True}},
    "maxSynthPendingDepth": 3,
    "weak": {
        "linter": {
            "flexible": True,
            "mathlibStandardSet": True,
            "sorryStatement": True,
            "structurePropField": True,
            "style": {"header": False, "longFile": 1500, "longFileDefValue": 1500},
        }
    },
}


def check_settings(actual, *allowed, context="Lake settings or dependencies in paper profile"):
    # Python equality alone treats true and 1 as equal. Compare typed TOML
    # values before flattening, so dotted keys cannot shadow nested options.
    if not any(
        json.dumps(actual, sort_keys=True) == json.dumps(want, sort_keys=True) for want in allowed
    ):
        raise ValueError("unsupported " + context)


def require_toml(project):
    # Lake 4.36 resolveConfigFile prefers lakefile.lean when both exist.
    alternative = project / "lakefile.lean"
    if alternative.exists() or alternative.is_symlink():
        raise ValueError(f"unexpected lakefile.lean in TOML profile: {project}")


def paper_library(target, slug):
    return {"name": target, "roots": [], "globs": [f"Papers.{slug}.+"]}


def validate_paper(project, lake, standalone):
    require_toml(project)
    settings = lake.copy()
    targets = settings.pop("defaultTargets")
    libs = settings.pop("lean_lib")
    package = settings.pop("name")
    options = settings.pop("leanOptions")
    if standalone:
        check_settings(
            settings,
            {
                "platformIndependent": True,
                "enableArtifactCache": True,
                "restoreAllArtifacts": True,
                "require": [PAPERLIB],
            },
        )
        check_settings(options, PAPER_OPTIONS, LINTED_OPTIONS)
        if not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", package):
            raise ValueError("invalid paper package name")
        slug = package.replace("-", "_")
        target = "Papers_" + slug
        if targets != [target] or libs != [paper_library(target, slug)]:
            raise ValueError("expected the standalone paper namespace")
        return

    check_settings(
        settings,
        {
            "version": "0.1.0",
            "keywords": ["math", "formalization"],
            "packagesDir": ".lake/packages",
        },
    )
    check_settings(options, ROOT_OPTIONS, LINTED_OPTIONS)
    if package != "formalized-papers":
        raise ValueError("unexpected paper workspace")
    names = [lib["name"] for lib in libs]
    if (
        not isinstance(targets, list)
        or len(set(names)) != len(names)
        or len(targets) != len(names)
        or set(targets) != set(names)
    ):
        raise ValueError("expected every library exactly once in default targets")

    # The four original top-level libraries use Lake's implicit root. Every
    # additional paper must have a matching tracked standalone package.
    core = {"King1976", "ICTAC", "TCS", "Comparison"}
    papers = set()
    for lib in libs:
        name = lib["name"]
        if name in core and lib == {"name": name}:
            core.remove(name)
            continue
        src = lib.get("srcDir", "")
        if (
            not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name)
            or not re.fullmatch(r"(?:arxiv|journals|other)/[a-z0-9][a-z0-9.-]*", src)
            or src in papers
        ):
            raise ValueError(f"invalid or duplicate paper library: {name}")
        papers.add(src)
        root = project / src
        regular(project, root / "formalization.yaml")
        child = tomllib.loads(regular(project, root / "lakefile.toml"))
        validate_paper(root, child, True)
        if options == LINTED_OPTIONS:
            check_settings(child["leanOptions"], options)
        if lib != {"srcDir": src, **paper_library(name, child["name"].replace("-", "_"))}:
            raise ValueError(f"expected the same root and standalone namespace for {src}")
    manifests = subprocess.check_output(
        ["git", "-C", str(project), "ls-files", "-z", "--", "*/formalization.yaml"]
    )
    tracked = {str(Path(os.fsdecode(p)).parent) for p in manifests.split(b"\0") if p}
    if core or not papers or papers != tracked:
        raise ValueError("paper libraries differ from the tracked package inventory")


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
    lake = tomllib.loads(regular(project, project / "lakefile.toml"))
    validate_paper(project, lake, standalone)
    package = lake["name"]
    opts = flatten_options(lake.get("leanOptions", {}))
    if not standalone:
        opts.update(
            {
                "weak.linter.unusedVariables": True,
                "weak.linter.unusedSimpArgs": True,
                "weak.linter.deprecated": True,
                "weak.linter.extra.unreachableTactic": True,
            }
        )
    modules = {}
    roots = []
    libs = {lib["name"]: lib for lib in lake["lean_lib"]}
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
        if not files:
            raise ValueError(f"empty paper library: {target}")
        for path in files:
            module = ".".join(path.relative_to(directory).with_suffix("").parts)
            if module in modules or not re.fullmatch(r"\w+(?:\.\w+)*", module):
                raise ValueError("duplicate or unsupported module: " + module)
            regular(project, path)
            modules[module] = (path, package)
            roots.append(module)
    # All first-party proof sources must be in this inventory, not just a
    # transitive subset imported by a convenient root.
    proof_sources = set()
    for directory, dirs, files in os.walk(project):
        dirs[:] = [
            d
            for d in dirs
            if not d.startswith(".") and not (Path(directory) == project and d == "checks")
        ]
        proof_sources.update(
            Path(directory) / f for f in files if f.endswith(".lean") and f != "lakefile.lean"
        )
    if proof_sources != {path for path, _ in modules.values()}:
        raise ValueError("proof module inventory mismatch")
    tracked = {
        project / os.fsdecode(path)
        for path in subprocess.check_output(
            ["git", "-C", str(project), "ls-files", "-z", "--", "*.lean"]
        ).split(b"\0")
        if path
    }
    tracked_proofs = {
        p
        for p in tracked
        if p.name != "lakefile.lean" and p.relative_to(project).parts[0] != "checks"
    }
    if tracked_proofs != proof_sources:
        raise ValueError("tracked proof inventory differs from source inventory")
    return modules, roots, package, opts


def standalone_inputs(project, modules):
    """Prove that composing the standalone graphs covers the root paper sources exactly."""
    lake = tomllib.loads(regular(project, project / "lakefile.toml"))
    check_settings(lake["leanOptions"], LINTED_OPTIONS)
    # Child locks are checked by the consumer before it stages PaperLib.
    # Only the empty root lock is valid for this combined graph.
    manifest = json.loads(regular(project, project / "lake-manifest.json"))
    check_settings(
        manifest,
        {
            "version": "1.3.0",
            "packagesDir": ".lake/packages",
            "packages": [],
            "name": "«formalized-papers»",
            "lakeDir": ".lake",
            "fixedToolchain": False,
        },
        context="root manifest for formalized-papers-ci",
    )
    owners = {}
    papers = {}
    for lib in lake["lean_lib"]:
        if "srcDir" not in lib:
            continue
        src = lib["srcDir"]
        child, _, package, options = paper_modules(project / src, standalone=True)
        if options != flatten_options(LINTED_OPTIONS):
            raise ValueError("different standalone compiler options: " + src)
        for name, (path, _) in child.items():
            if name in owners or modules[name][0] != path:
                raise ValueError("different standalone source: " + name)
            owners[name] = package
        papers[src] = {"package": package, "modules": sorted(child)}
    if set(owners) != {m for m in modules if m.startswith("Papers.")}:
        raise ValueError("different standalone inventory")
    return owners, papers


def ci_audits(rules, roots):
    # Keep shard boundaries stable when an unrelated paper is added.
    groups = defaultdict(list)
    for name in roots:
        parts = name.split(".")
        groups[".".join(parts[:2]) if parts[0] == "Papers" else parts[0]].append(name)
    audits = {"lint": [], "axioms": []}
    for group, members in groups.items():
        for start in range(0, len(members), 12):
            batch = members[start : start + 12]
            inputs = [":checks.CI", *[":" + name for name in batch]]
            for kind, targets in audits.items():
                name = f"{kind}_{group}_{start // 12}"
                args = ["bazel-" + kind, *batch]
                rules.append(
                    f'lean_check_action(name={name!r}, kind={kind!r}, src="ci-run.lean", '
                    f"deps={inputs!r}, check_args={args!r})"
                )
                targets.append(":" + name)
    for kind, targets in audits.items():
        rules.append(f"filegroup(name={kind!r}, srcs={targets!r})")
    return audits


def paper_tool_modules(directory):
    # The consuming repository stages only the locked dependencies. Never
    # discover tools by searching a caller's LEAN_PATH or .lake directories.
    tools = {}
    for pkg, tree in [("PaperLib", "PaperLib/Meta"), ("batteries", "Batteries")]:
        root = directory / pkg
        for path in (root / tree).rglob("*.lean"):
            name = ".".join(path.relative_to(root).with_suffix("").parts)
            if not re.fullmatch(r"\w+(?:\.\w+)*", name):
                continue
            tools[name] = (path, pkg)
    for name in ("runLinter", "ModuleSystem", "Axioms"):
        tools[name] = (directory / "PaperLib/scripts" / (name + ".lean"), "PaperLib")
    return tools


def paper_audits(workspace, rules, papers):
    groups = {"paper_lint": [], "paper_audit": []}
    for tool, kind, group, flags in [
        ("runLinter", "PaperLint", "paper_lint", ["--no-build", "--in-shard"]),
        ("ModuleSystem", "PaperModules", "paper_audit", ["Papers"]),
        ("Axioms", "PaperAxioms", "paper_audit", ["--root", "Papers"]),
    ]:
        shim = f"run-{tool}.lean"
        (workspace / shim).write_text(f"import {tool}\n")
        for spec in papers.values():
            slug = spec["package"].replace("-", "_")
            label = kind + "_" + slug
            inputs = [":" + m for m in spec["modules"]] + [":" + tool]
            args = flags
            if kind == "PaperLint":
                # One process per paper. Upstream's automatic sharder would
                # try to re-exec itself as a native binary under lean --run.
                inputs += [":PaperLib.Meta.Linters"]
                args = flags + ["Papers." + slug]
            rules.append(
                f"lean_check_action(name={label!r}, kind={kind!r}, src={shim!r}, "
                f"deps={inputs!r}, check_args={args!r}, source_cwd=True)"
            )
            groups[group].append(":" + label)
    for group, targets in groups.items():
        rules.append(f"filegroup(name={group!r}, srcs={targets!r})")


def graph(
    project,
    repo,
    declaration,
    workspace,
    worker=False,
    local_lean="",
    patched_nanoda=False,
    paper_tools=None,
):
    unified = repo == "formalized-papers-ci"
    owners = {}
    if unified:
        repo = "formalized-papers"
    paper_options = None
    if repo in ("formalized-papers", "formalized-paper"):
        modules, roots, package, paper_options = paper_modules(
            project, standalone=repo == "formalized-paper"
        )
        if unified:
            owners, papers = standalone_inputs(project, modules)
        libraries = [(project, package, "")]
    else:
        digest, targets = PROFILES[repo]
        if repo == "ifrl":
            require_toml(project)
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
    if unified:
        rules.append('load("//bazel/lean:lean_checks.bzl", "lean_check_action")')
    seen = set()

    def visit(name):
        if name in seen:
            return
        seen.add(name)
        path, package = modules[name]
        tool = unified and package in ("batteries", "PaperLib")
        source = regular(paper_tools if tool else project, path)
        local = {dep: bool(all_) for all_, dep in IMPORT.findall(source) if dep in modules}
        for dep in sorted(local):
            if name in owners and owners.get(dep) != owners[name]:
                raise ValueError(f"standalone import escapes package: {name} -> {dep}")
            if tool and modules[dep][1] not in ("batteries", "PaperLib"):
                raise ValueError(f"checker must not import a proof: {name} -> {dep}")
            visit(dep)
        stem = name.replace(".", "/")
        dest = workspace / (stem + ".lean")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(source)
        options = {}
        if tool:
            options = (
                {"linter.missingDocs": True}
                if package == "batteries"
                else flatten_options(LINTED_OPTIONS)
            )
        elif paper_options is not None and package == libraries[0][1]:
            options = paper_options
        elif package == "floatlib":
            options = {
                "autoImplicit": False,
                "relaxedAutoImplicit": False,
                "pp.unicode.fun": True,
            }
        elif package in ("ayxg", "utemReborn", "equanimity", "wruh"):
            options = {"weak.linter.concreteInstances": False}
        flags = (
            ["-DwarningAsError=true"]
            if paper_options is not None and package == libraries[0][1]
            else []
        )
        deps = [":" + d for d in sorted(local)]
        private = sorted(d for d in local if local[d])
        report = package == "formalized-papers-checks" and name != "checks.CI"
        report_arg = ", report=True" if report else ""
        rules.append(
            f'lean_module(name={name!r}, module_name={name!r}, src="{stem}.lean", '
            f"package_name={owners.get(name, package)!r}, options={options!r}, legacy={not MODULE.search(source)!r}, "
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
        inventory = [
            {"module": name, "is_module": bool(MODULE.search(regular(project, modules[name][0])))}
            for name in roots
        ]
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
        if unified:
            # --run invokes the imported main without re-elaborating CI.lean
            # separately for every lint and axiom batch.
            (workspace / "ci-run.lean").write_text("import checks.CI\n")
            audits = ci_audits(rules, roots)
            tools = []
            if paper_tools:
                tool_modules = paper_tool_modules(paper_tools)
                if tool_modules.keys() & modules.keys():
                    raise ValueError("ambiguous proof and checker names")
                modules.update(tool_modules)
                for tool in ("runLinter", "ModuleSystem", "Axioms", "PaperLib.Meta.Linters"):
                    visit(tool)
                tools = sorted(seen & tool_modules.keys())
                paper_audits(workspace, rules, papers)
            inventory = {"papers": papers, "checks": checks, "audits": audits, "tools": tools}
            (workspace / "ci-targets.json").write_text(json.dumps(inventory, sort_keys=True))
        else:
            audits = []
            for start in range(0, len(roots), 12):
                batch = roots[start : start + 12]
                inputs = [":" + name for name in batch]
                for kind in ("lint", "axioms"):
                    name = f"{kind}_{start // 12}"
                    args = ["bazel-" + kind, *batch]
                    rules.append(
                        f'lean_check_test(name={name!r}, src="checks/CI.lean", deps={inputs!r}, check_args={args!r}, local_lean={local_lean!r})'
                    )
                    audits.append(":" + name)
            rules.append(f'test_suite(name="audit", tests={audits!r})')
            rules.append(
                f'lean_check_runner(name="paperlib", src="checks/CI.lean", deps=[":checks.CI"], local_lean={local_lean!r})'
            )
    target = ", target_config=True" if unified or repo == "lean-bazel-paranoid" else ""
    rules.append(f'lean_export(name="portable", roots={sources!r}, deps={deps!r}{target})')
    if not worker or patched_nanoda:
        nanoda = ', nanoda="//bazel/lean:nanoda_bin"' if patched_nanoda else ""
        rules.append(f'lean_paranoid(name="replay", export=":portable"{nanoda})')
    (workspace / "BUILD.bazel").write_text("\n".join(rules) + "\n")
    print(f"{len(seen)} Bazel modules, roots: {roots}")


def prepare(
    project,
    repo,
    declaration,
    workspace,
    prefix,
    mode="sandbox",
    worker_prefix="",
    patched_nanoda="",
    paper_tools="",
):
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
        if (
            binary.resolve() != binary.absolute()
            or not binary.is_file()
            or not os.access(binary, os.X_OK)
        ):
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
    graph(
        project,
        repo,
        declaration,
        workspace,
        worker=mode == "worker",
        local_lean=prefix + "/bin/lean" if mode == "worker" else "",
        patched_nanoda=bool(patched_nanoda),
        paper_tools=Path(paper_tools).resolve() if paper_tools else None,
    )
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
        sys.argv[9] if len(sys.argv) > 9 else "",
    )
