import contextlib
import copy
import io
import unittest
from pathlib import Path

from remote_verdict import KERNELS, records, require_actions, verify, verify_fixture

WORKER = "/nix/store/worker-lean"
PATCHED = "patched-digest"
EXPORT = "export-digest"
PORTABLE = "out/portable.ndjson"


def fixture():
    rows = [
        {"mnemonic": "LeanModule", "runner": "remote", "targetLabel": "//:Proof"},
        {
            "mnemonic": "Genrule",
            "targetLabel": "//:portable",
            "runner": "remote",
            "actualOutputs": [{"path": PORTABLE, "digest": {"hash": EXPORT}}],
        },
    ]
    for name, binary in KERNELS.items():
        inputs = [{"path": PORTABLE, "digest": {"hash": EXPORT}}]
        kernel = name.replace("_", "-")
        command = [f"out/replay.{kernel}.ok", kernel, PORTABLE]
        if name == "nanoda":
            command.extend(["bazel/lean/nanoda_bin", "out/replay.nanoda.json"])
            inputs.append({"path": "bazel/lean/nanoda_bin", "digest": {"hash": PATCHED}})
            inputs.append({"path": "out/replay.nanoda.json", "digest": {"hash": "config"}})
        else:
            command.append(WORKER + "/bin/" + binary)
            if name == "axioms":
                command.extend(["--run", "bazel/lean/ParanoidAudit.lean"])
            elif name.startswith("leanchecker"):
                command.extend(["--silent", "--from-export"])
            elif name == "lean4lean":
                command.append("--import")
            command.append(PORTABLE)
        rows.append(
            {
                "mnemonic": "LeanReplay",
                "targetLabel": "//:replay_" + name,
                "runner": "remote",
                "inputs": inputs,
                "commandArgs": command,
            }
        )
    return rows


class RemoteVerdict(unittest.TestCase):
    def check(self, rows, force=True):
        with contextlib.redirect_stdout(io.StringIO()):
            verify(rows, PATCHED, WORKER, ["Proof"], force)

    def test_complete(self):
        self.check(fixture())

    def test_same_count_different_compilation_is_not_a_replay(self):
        for label in ("//:Other", "//another:Proof", "@other//:Proof", "Proof", ""):
            with self.subTest(label=label):
                rows = fixture()
                rows[0]["targetLabel"] = label
                with self.assertRaises(ValueError):
                    self.check(rows)

    def test_local_action_runner(self):
        row = {"mnemonic": "PaperMetadata", "targetLabel": "//:audit", "runner": "local"}
        with contextlib.redirect_stdout(io.StringIO()):
            require_actions([row], "PaperMetadata", ["audit"], False, remote=False)
            for runner in ("", "remote", "remote cache hit"):
                with self.subTest(runner=runner), self.assertRaises(ValueError):
                    require_actions(
                        [dict(row, runner=runner)], "PaperMetadata", ["audit"], False, remote=False
                    )

    def test_local_or_cache_cannot_satisfy_uncached(self):
        for runner in ("local", "remote cache hit"):
            rows = fixture()
            rows[2]["runner"] = runner
            with self.assertRaises(ValueError):
                self.check(rows)
            if runner == "remote cache hit":
                self.check(rows, False)

    def test_independent_checker_and_same_export_required(self):
        rows = fixture()
        duplicate = copy.deepcopy(rows)
        duplicate[-1]["targetLabel"] = duplicate[-2]["targetLabel"]
        with self.assertRaises(ValueError):
            self.check(duplicate)
        rows[-1]["inputs"][0]["digest"]["hash"] = "other"
        with self.assertRaises(ValueError):
            self.check(rows)

    def test_patched_executable_required(self):
        rows = fixture()
        nanoda = next(r for r in rows if r.get("targetLabel") == "//:replay_nanoda")
        nanoda["inputs"][1]["digest"]["hash"] = "stock"
        with self.assertRaises(ValueError):
            self.check(rows)

    def test_checker_command_and_export_output(self):
        rows = fixture()
        rows[1]["actualOutputs"][0]["digest"]["hash"] = "other"
        with self.assertRaises(ValueError):
            self.check(rows)
        for row in fixture()[2:]:
            rows = fixture()
            target = row["targetLabel"]
            args = next(r["commandArgs"] for r in rows if r["targetLabel"] == target)
            # The expected checker name elsewhere in argv cannot satisfy this check.
            args.insert(3, "/wrong/executable")
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.check(rows)

    def test_smoke_requires_distinct_executables_and_export(self):
        rows = fixture()
        rows[1]["mnemonic"] = "LeanExport"
        rows[0]["targetLabel"] = "//:Replay"
        for suffix in ("Input", "Left", "Right"):
            rows.append(dict(rows[0], targetLabel="//:Replay." + suffix))
        for row in rows:
            row["runner"] = "local"
            if row["mnemonic"] == "LeanReplay":
                cmd = row["commandArgs"]
                tool = KERNELS[row["targetLabel"].removeprefix("//:replay_")]
                cmd[3] = str(Path.cwd() / "ifrl_lean_tools" / tool)
        audit = "axioms=propext,Quot.sound,Classical.choice\n"
        with contextlib.redirect_stdout(io.StringIO()):
            verify_fixture(rows, audit)
            wrong_tool = copy.deepcopy(rows)
            wrong_tool[3]["commandArgs"][3] = wrong_tool[2]["commandArgs"][3]
            wrong_export = copy.deepcopy(rows)
            wrong_export[2]["inputs"][0]["digest"]["hash"] = "other"
            for bad in (wrong_tool, wrong_export, rows[:-1]):
                with self.assertRaises(ValueError):
                    verify_fixture(bad, audit)
            for audit in ("axioms=\n", "axioms=propext\n"):
                with self.assertRaises(ValueError):
                    verify_fixture(rows, audit)

    def test_duplicated_or_substituted_action(self):
        def check(rows):
            with contextlib.redirect_stdout(io.StringIO()):
                require_actions(rows, "LeanModule", ["A", "B"], False)

        first, second = [
            {"mnemonic": "LeanModule", "targetLabel": "//:" + t, "runner": "remote"}
            for t in ["A", "B"]
        ]
        check([first, second])
        for bad in (
            [first, first],
            [first, second, first],
            [first],
            [first, dict(second, runner="local")],
            [first, dict(second, exitCode=1)],
        ):
            with self.subTest(rows=bad), self.assertRaises(ValueError):
                check(bad)

    def test_successive_log_records(self):
        self.assertEqual(list(records(' {"a":1}\n {"b":2} ')), [{"a": 1}, {"b": 2}])
        with self.assertRaises(ValueError):
            list(records('{"a":1} {"b"'))


if __name__ == "__main__":
    unittest.main()
