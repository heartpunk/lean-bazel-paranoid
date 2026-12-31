"""Regression checks for adding papers without repinning the shared workflow."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from graph import PAPERLIB, paper_modules, prepare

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
        subprocess.run(
            [
                sys.executable,
                "-I",
                str(Path(__file__).with_name("graph.py")),
                str(path),
                profile,
                "",
                str(out),
                "/usr",
                "direct",
            ],
            check=True,
            stdout=subprocess.PIPE,
        )
        return {row["module"] for row in json.loads((out / "module-inventory.json").read_text())}

    def test_growth(self):
        expected = set(CORE) | {"Papers.alpha.Result"}
        self.assertEqual(self.inventory(self.repo, "formalized-papers", "one"), expected)
        self.add_papers("alpha", "beta")
        self.assertEqual(
            self.inventory(self.repo, "formalized-papers", "two"), expected | {"Papers.beta.Result"}
        )
        for paper in ("alpha", "beta"):
            self.assertEqual(
                self.inventory(self.repo / "other" / paper, "formalized-paper", paper),
                {f"Papers.{paper}.Result"},
            )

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

    def test_non_package_lakefile_is_not_exempt_from_inventory(self):
        path = self.repo / "other/unregistered"
        path.mkdir()
        (path / "lakefile.lean").touch()
        self.git("add", ".")
        with self.assertRaisesRegex(ValueError, "proof module inventory"):
            paper_modules(self.repo)

    def test_reject_shadowed_lakefile(self):
        child = self.repo / "other/alpha"
        for root in (self.repo, child):
            shadow = root / "lakefile.lean"
            for symlink in (False, True):
                with self.subTest(root=root, symlink=symlink):
                    if symlink:
                        shadow.symlink_to("missing")
                    else:
                        shadow.write_text("import Lake\n")
                    try:
                        with self.assertRaisesRegex(ValueError, "lakefile.lean"):
                            paper_modules(self.repo)
                        if root == child:
                            with self.assertRaisesRegex(ValueError, "lakefile.lean"):
                                paper_modules(child, standalone=True)
                    finally:
                        shadow.unlink()

    def test_missing_package(self):
        self.add_papers("alpha", "beta")
        self.add_papers("alpha")
        with self.assertRaisesRegex(ValueError, "tracked package inventory"):
            paper_modules(self.repo)

    def align(self):
        self.add_papers("alpha", "beta")
        self.manifest = self.repo / "lake-manifest.json"
        self.manifest.write_text(
            json.dumps(
                {
                    "version": "1.3.0",
                    "packagesDir": ".lake/packages",
                    "packages": [],
                    "name": "«formalized-papers»",
                    "lakeDir": ".lake",
                    "fixedToolchain": False,
                }
            )
        )
        self.git("add", "lake-manifest.json")
        for config in self.repo.rglob("lakefile.toml"):
            extra = """
pp.unicode.fun = true
maxSynthPendingDepth = 3
weak.linter.flexible = true
weak.linter.mathlibStandardSet = true
weak.linter.sorryStatement = true
weak.linter.structurePropField = true
weak.linter.style.header = false
weak.linter.style.longFile = 1500
weak.linter.style.longFileDefValue = 1500
"""
            if config.parent == self.repo:
                extra += "warningAsError = true\nwarn.sorry = true\n"
            config.write_text(config.read_text().replace("[leanOptions]", "[leanOptions]" + extra))

    def test_composition(self):
        self.align()
        (self.repo / "Comparison.lean").write_text("import Papers.alpha.Result\n")
        out = self.base / "unified"
        prepare(self.repo, "formalized-papers-ci", "", out, "/usr", "direct")
        build = (out / "BUILD.bazel").read_text()
        self.assertEqual(build.count("lean_module("), 7)
        self.assertIn("target_config=True", build)
        self.assertIn("deps=[':Papers.alpha.Result']", build)
        inventory = json.loads((out / "ci-targets.json").read_text())
        for slug in ("alpha", "beta"):
            name = f"Papers.{slug}.Result"
            [line] = [s for s in build.splitlines() if s.startswith(f"lean_module(name='{name}'")]
            self.assertIn(f"package_name='{slug}'", line)
            self.assertIn("'maxSynthPendingDepth': 3", line)
            self.assertEqual(inventory["papers"]["other/" + slug]["modules"], [name])
            for kind in ("lint", "axioms"):
                self.assertIn(f":{kind}_Papers.{slug}_0", inventory["audits"][kind])

    def test_no_cross_paper_imports(self):
        self.align()
        (self.repo / "other/beta/Papers/beta/Result.lean").write_text(
            "import Papers.alpha.Result\n"
        )
        with self.assertRaisesRegex(ValueError, "escapes package"):
            prepare(self.repo, "formalized-papers-ci", "", self.base / "bad", "/usr", "direct")

    def test_root_lock_matches_dependency_free_workspace(self):
        self.align()
        manifest = json.loads(self.manifest.read_text())
        for key, value in [
            ("name", "other"),
            ("packages", [{"name": "drift"}]),
            ("fixedToolchain", 0),
            ("packagesDir", "elsewhere"),
        ]:
            with self.subTest(key=key):
                self.manifest.write_text(json.dumps({**manifest, key: value}))
                with self.assertRaisesRegex(ValueError, "root manifest"):
                    prepare(
                        self.repo, "formalized-papers-ci", "", self.base / key, "/usr", "direct"
                    )

    def test_compiler_drift(self):
        with self.assertRaisesRegex(ValueError, "unsupported Lake settings"):
            prepare(self.repo, "formalized-papers-ci", "", self.base / "old", "/usr", "direct")
        self.align()
        config = self.repo / "other/alpha/lakefile.toml"
        config.write_text(PAPER.format(name="alpha", pin=PAPERLIB["rev"]))
        with self.assertRaisesRegex(ValueError, "unsupported Lake settings"):
            prepare(self.repo, "formalized-papers-ci", "", self.base / "mixed", "/usr", "direct")


if __name__ == "__main__":
    unittest.main()
