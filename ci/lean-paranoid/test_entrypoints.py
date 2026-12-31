"""Exercise failure paths through the shell entry points without a service key."""

import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


HERE = Path(__file__).resolve().parent


class EntryPoints(unittest.TestCase):
    def test_uncached_request_cannot_use_local_replay(self):
        # The workflow resolves a remote request to false for a fork. A caller
        # can also leave remote replay disabled while asking for cold validation.
        with TemporaryDirectory() as tmp:
            # Stop at toolchain setup, before any download or actual build.
            lean = Path(tmp) / "lean"
            lean.write_text("#!/bin/sh\nexit 42\n")
            lean.chmod(0o755)

            def invoke(remote, required):
                env = {
                    "RUNNER_TEMP": tmp,
                    "PATH": tmp + os.pathsep + os.environ["PATH"],
                    "REQUIRE_UNCACHED_REMOTE_REPLAY": required,
                }
                if remote is not None:
                    env["REMOTE_REPLAY"] = remote
                return subprocess.run(
                    ["bash", HERE / "run.sh", "bazel"], env=env, capture_output=True, text=True
                )

            for remote in (None, "false"):
                with self.subTest(remote=remote):
                    result = invoke(remote, "true")
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("requires remote-replay", result.stderr)
            for remote, required in [("true", "true"), ("true", "false"), ("false", "false")]:
                with self.subTest(remote=remote, required=required):
                    result = invoke(remote, required)
                    self.assertEqual(result.returncode, 42, result.stderr)

    def test_declaration_list_does_not_skip_axiom_filter(self):
        template = (HERE.parents[1] / "bazel/lean/lean_check.sh").read_text()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "_main").mkdir()
            (root / "_main/names").write_text("First\nSecond\n")
            for name, value in {
                "lean": "/bin/sh",
                "arguments": """-c 'printf "%s\\n" "$@"' check""",
                "script": "",
                "import_root": "_main",
                "source_cwd": "0",
                "declarations": "_main/names",
                "audit": "1",
            }.items():
                template = template.replace("%{" + name + "}", value)
            self.assertNotIn("%{", template)
            env = {"RUNFILES_DIR": str(root), "PATH": os.environ["PATH"]}

            def run():
                return subprocess.run(
                    ["bash", "-c", template], env=env, capture_output=True, text=True
                )

            allowed = run()
            self.assertEqual(allowed.returncode, 0, allowed.stderr)
            self.assertEqual(allowed.stdout, "--\nFirst\nSecond\n")
            (root / "_main/names").write_text("First\nsorryAx\n")
            rejected = run()
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("Proof audit found sorryAx", rejected.stderr)
