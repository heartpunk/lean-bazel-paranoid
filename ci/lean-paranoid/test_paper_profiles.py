"""Regression checks for adding papers without repinning the shared workflow."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from graph import PAPERLIB, paper_modules

CORE = ["ICTAC", "TCS", "Comparison", "King1976"]
ROOT = """
name = "formalized-papers"
version = "0.1.0"
keywords = ["math", "formalization"]
packagesDir = ".lake/packages"
defaultTargets = {targets}
[leanOptions]
autoImplicit = false
relaxedAutoImplicit = false
"""
PAPER = """
name = "{name}"
defaultTargets = ["Papers_{name}"]
platformIndependent = true
enableArtifactCache = true
restoreAllArtifacts = true
[leanOptions]
warningAsError = true
warn.sorry = true
autoImplicit = false
relaxedAutoImplicit = false
[[require]]
name = "PaperLib"
git = "https://github.com/google-deepmind/formal-papers"
rev = "{pin}"
[[lean_lib]]
name = "Papers_{name}"
roots = []
globs = ["Papers.{name}.+"]
"""


class PaperProfiles(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo = self.base / "project"
        self.repo.mkdir()
        self.git("init", "-q")
        for name in CORE:
            (self.repo / (name + ".lean")).touch()
        (self.repo / "checks").mkdir()
        (self.repo / "checks/CI.lean").touch()
        self.add_papers("alpha")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, check=True)

    def add_papers(self, *papers):
        config = ROOT.format(targets=json.dumps(CORE + list(papers)))
        for name in CORE:
            config += f'[[lean_lib]]\nname = "{name}"\n'
        for name in papers:
            config += f'''[[lean_lib]]
name = "{name}"
srcDir = "other/{name}"
roots = []
globs = ["Papers.{name}.+"]
'''
            path = self.repo / "other" / name
            source = path / "Papers" / name
            source.mkdir(parents=True, exist_ok=True)
            (source / "Result.lean").touch()
            (path / "formalization.yaml").touch()
            (path / "lakefile.toml").write_text(PAPER.format(name=name, pin=PAPERLIB["rev"]))
        (self.repo / "lakefile.toml").write_text(config)
        self.git("add", ".")

    def inventory(self, path, profile, name):
        out = self.base / name
        subprocess.run([
            sys.executable, "-I", str(Path(__file__).with_name("graph.py")),
            str(path), profile, "", str(out), "/usr", "direct",
        ], check=True, stdout=subprocess.PIPE)
        return {row["module"] for row in json.loads((out / "module-inventory.json").read_text())}

    def test_growth(self):
        expected = set(CORE) | {"Papers.alpha.Result"}
        self.assertEqual(self.inventory(self.repo, "formalized-papers", "one"), expected)
        self.add_papers("alpha", "beta")
        self.assertEqual(self.inventory(self.repo, "formalized-papers", "two"),
                         expected | {"Papers.beta.Result"})
        for paper in ("alpha", "beta"):
            self.assertEqual(self.inventory(self.repo / "other" / paper, "formalized-paper", paper),
                             {f"Papers.{paper}.Result"})

    def test_reject_changes(self):
        for file, before, after in [
            ("lakefile.toml", "autoImplicit = false", "autoImplicit = 0"),
            ("lakefile.toml", "[leanOptions]", "[leanOptions]\nunknown = true"),
            ("lakefile.toml", '"alpha"]', '"alpha", "alpha"]'),
            ("lakefile.toml", "other/alpha", "other/../alpha"),
            ("lakefile.toml", "Papers.alpha.+", "Papers.other.+"),
            ("other/alpha/lakefile.toml", PAPERLIB["rev"], "main"),
            ("other/alpha/lakefile.toml", "warningAsError = true", "warningAsError = false"),
            ("other/alpha/lakefile.toml", "roots = []", 'roots = ["Extra"]'),
        ]:
            with self.subTest(file=file, change=after):
                path = self.repo / file
                original = path.read_text()
                self.assertIn(before, original)
                path.write_text(original.replace(before, after))
                try:
                    with self.assertRaises(ValueError):
                        paper_modules(self.repo)
                finally:
                    path.write_text(original)

    def test_omitted_module(self):
        (self.repo / "Forgotten.lean").touch()
        self.git("add", ".")
        with self.assertRaisesRegex(ValueError, "proof module inventory"):
            paper_modules(self.repo)

    def test_missing_package(self):
        self.add_papers("alpha", "beta")
        self.add_papers("alpha")
        with self.assertRaisesRegex(ValueError, "tracked package inventory"):
            paper_modules(self.repo)


if __name__ == "__main__":
    unittest.main()
