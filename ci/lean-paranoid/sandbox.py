#!/usr/bin/python3
"""Run one Lean action without network, runner credentials or writable job state."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

tool = Path(__file__)
workspace = tool.parent.parent
prefix, libraries = json.loads(tool.with_name("settings.json").read_text())
args = sys.argv[1:]
compiler = tool.name == "lean" and "-o" in args
search = []
source_search = ""
mounts = [prefix, str(workspace), os.getcwd()]
if compiler or tool.name == "leanexport":
    mounts.extend(libraries)
    search.extend(filter(None, [os.getenv("LEAN_PATH"), *libraries]))
elif tool.name == "lean" and args[:1] == ["--run"] and os.getenv("LEAN_SRC_PATH"):
    # The generated audit launchers chdir into their runfiles. Their source
    # and import links point back into the same execroot as a compiler action.
    # Expose only that root read-only, never the enclosing job or credentials.
    root = next(p for p in Path.cwd().parents if p.name == "_main" and p.parent.name == "execroot")
    imports, sources = (Path(os.environ[key]) for key in ("LEAN_PATH", "LEAN_SRC_PATH"))
    if any(not p.resolve().is_relative_to(root) for p in (imports, sources)):
        raise ValueError("audit runfiles outside Bazel execroot")
    mounts[-1] = str(root)
    source_search = str(sources)
    search.append(str(imports))
cmd = [
    "/usr/bin/bwrap",
    "--unshare-all",
    "--new-session",
    "--die-with-parent",
    "--ro-bind",
    "/usr",
    "/usr",
    "--ro-bind",
    "/etc",
    "/etc",
    "--symlink",
    "usr/bin",
    "/bin",
    "--symlink",
    "usr/lib",
    "/lib",
    "--symlink",
    "usr/lib64",
    "/lib64",
    "--proc",
    "/proc",
    "--dev",
    "/dev",
    "--tmpfs",
    "/tmp",
    "--clearenv",
    "--setenv",
    "LANG",
    "C.UTF-8",
    "--setenv",
    "PATH",
    prefix + "/bin:/usr/bin:/bin",
    "--setenv",
    "LEAN_NUM_THREADS",
    "2",
    "--setenv",
    "LEAN_ABORT_ON_PANIC",
    "1",
    "--setenv",
    "LEAN_PATH",
    ":".join(search),
    "--chdir",
    os.getcwd(),
]
if source_search:
    cmd.extend(["--setenv", "LEAN_SRC_PATH", source_search])
for mount in mounts:
    cmd.extend(["--ro-bind", mount, mount])
with tempfile.TemporaryDirectory() as tmp:
    if compiler:
        pos = args.index("-o") + 1
        output = Path(args[pos])
        args[pos] = "/out/" + output.name
        cmd.extend(["--bind", tmp, "/out"])
    subprocess.run([*cmd, "--", prefix + "/bin/" + tool.name, *args], check=True)
    if compiler:
        for suffix in (".olean", ".olean.private", ".olean.server", ".ir", ".ir.sig"):
            dest = output.with_suffix(suffix)
            src = Path(tmp) / dest.name
            if src.is_file() and not src.is_symlink():
                shutil.copyfile(src, dest)
