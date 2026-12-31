# Lean Bazel paranoid

Build Lean 4.36.0 modules individually with Bazel 9.2.0, export their combined
environment once and check that export with six kernels in parallel. A seventh
action audits used axioms. The [reusable workflow](.github/workflows/lean-paranoid.yml)
also runs `lake check --paranoid` independently and compares the results.

This library was extracted from IFRL. See [source provenance](PROVENANCE.md)
and the original [GPL-3.0 license](LICENSE).

## Check a change to this library

On Linux, run these commands from the repository root with Nix flakes enabled.

```sh
nix flake check --no-write-lock-file -L
nix develop -c python3 -B -m unittest discover -s ci/lean-paranoid -v
```

The flake pins Ruff, ty, ShellCheck, shfmt, Buildifier, actionlint and nixfmt.
`nix develop -c bash ci/lint.sh` runs the same lint commands in the checkout.
The unit tests exercise graph generation, rejected configuration changes,
the shell entry points and replay evidence without a worker key.

[Library CI](.github/workflows/ci.yml) runs those two checks independently
of the real [replay fixture](tests/replay). Its four modules form a diamond.
The Bazel job requests both the compiled modules and the replay, then checks
the execution log for exactly four module compilations, one export and
seven separate consumers. Each checker must receive the exporter's output
digest and invoke the expected executable. The Linux jobs build the pinned
[Nanoda backport](ci/lean-paranoid/nanoda.sh) in disposable toolchains.
No pull request job needs a BuildBuddy key.

The comparison requires two successful jobs for the same source revision
and target, acceptance by Lean default, Lean paranoid, lean4lean, Nanoda,
con-leche and con-ron, and identical used-axiom sets. The fixture exercises
all three allowed axioms. These receipts do not compare the two exports
byte for byte or establish that a source theorem expresses the intended claim.

### Full integration on demand

In **Actions → Library CI → Run workflow**, choose a library revision and
an integration mode. The default `skip` runs only the checks above.
`sandbox` runs the pinned formalized-papers graph on the hosted Linux
runner. `worker` requests the pinned BuildBuddy worker and requires
`BUILDBUDDY_API_KEY`. It fails if credentials are unavailable.

The [integration driver](ci/integration.sh) calls the consumer's own
[`checks/bazel.sh ci`](https://github.com/heartpunk/formalized-papers/blob/8e83561cdafc31bc3a4213dae46872b6ba5ff128/checks/bazel.sh)
with this library checkout. The receipt identifies the consumer revision.
Worker logs distinguish remote cache hits, executed remote actions and
the local metadata and Rocq jobs. To update the consumer baseline, review
the new checkout, change the full SHA in the workflow and update this link.

## Use a reviewed package profile

The generator prepares a fresh workspace from the package sources. It does
not load the caller's BUILD files or repository rules. It supports the
reviewed profiles in [graph.py](ci/lean-paranoid/graph.py), including IFRL,
AYXG, WRUH, UTEM, Equanimity and IXYK. Arbitrary Lake programs need an
explicit profile. Check the default targets, import closure, dependencies
and compiler settings before adding one or updating a configuration hash.

For the sandbox path, use Linux with Bubblewrap, a private Lean prefix
containing patched Nanoda and a fresh absolute workspace path. Supply the
profile name in lowercase and an empty declaration except for IXYK, which
requires one of its reviewed defaults.

```sh
python3 -I ci/lean-paranoid/graph.py "$PROJECT" "$PROFILE" \
  "${DECLARATION:-}" "$WORKSPACE" "$LEAN_PREFIX"
cd "$WORKSPACE"
bazel --batch --ignore_all_rc_files build --spawn_strategy=local \
  --jobs=2 --incompatible_autoload_externally= //:replay
```

IFRL and its existing consumer profiles retain their exact Lake file pins.
For `formalized-papers`, the root profile checks the four original libraries
and one default library for every tracked paper. Each new library supplies
a source directory under `arxiv`, `journals` or `other` and the same
`Papers.<slug>.+` glob as its standalone `formalized-paper` package.
The slug replaces hyphens in the package name with underscores. The root
and standalone inventories must each cover all tracked proof sources.

Adding papers within this layout requires no shared workflow revision.
The supported compiler settings and PaperLib dependency are explicit in
`ci/lean-paranoid/graph.py`. A competing `lakefile.lean` in a TOML
package is rejected because Lake would select it before the checked file.

## One graph for formalized-papers

The consumer's `checks/bazel.sh ci` selects `formalized-papers-ci`. It
stages the pinned PaperLib and Batteries tool sources and attaches its
metadata and Rocq targets. The consumer verifies the standalone lockfiles.
The generator checks the dependency-free root manifest, compares each
standalone package with the root module inventory and requires
`LINTED_OPTIONS` in both Lake configurations. Every paper module keeps its
standalone package name. Its local imports must stay within its own package.
Root libraries such as Comparison may depend on those papers.

Each source compiles in the target configuration. The export and check
actions take their launchers in that same configuration so Bazel can reuse
the compiled imports. The graph exposes independent `//:lint`, `//:axioms`,
`//:reports`, `//:paper_lint`, `//:paper_audit` and `//:replay` targets.
The consumer uses `--keep_going` and checks the action log against the
expected labels, rejecting missing, duplicate or failed actions. The
checker receipt is independent of the lint result. Serial Lake comparison
is a separate manual diagnostic for this consumer.

The original `formalized-papers` and `formalized-paper` profiles remain
available to older callers, including the root `//:audit` tests and
standalone inventory support in `artifacts.py`.

Default mode is the original Ubuntu Bubblewrap sandbox. Optional explicit
`direct` mode uses a trusted installed Lean toolchain; `worker` mode uses the
existing worker artifact rules and requires the exact toolchain prefix installed
in an immutable worker image. Neither overrides the default sandbox. The
BuildBuddy profile needs caller-supplied credentials and a validated worker
image; the profile alone does not establish successful remote execution.
The inherited reusable workflow and verdict comparison retain the independent
Lake and Bazel replay paths.

## Extraction validation status

The original IFRL profile generated the same module/export/replay declarations
modulo default-equivalent worker/flag options and an additive proof filegroup.
The formalized-papers root profile built all 369 proof sources and 14 check
sources in Bazel 9.2. An independent IFM standalone build produced 18 modules;
PaperLib's pinned module-system and axiom scripts accepted these artifacts.
The unified profile was also exercised on BuildBuddy with nine standalone
packages. This extraction does not change IFRL itself.

### Worker compilation

For an immutable BuildBuddy worker image, pass both the verified host prefix
and the image's exact Lean prefix:

```sh
python3 -I ci/lean-paranoid/graph.py PROJECT PROFILE DECLARATION WORKSPACE HOST_LEAN_PREFIX worker WORKER_LEAN_PREFIX
```

Worker compilation actions use the image-provided executable and explicit
source, setup, and import-artifact inputs. The consumer must pin the image
digest and use remote execution without local fallback. The original
paper profile runs its audit tests with the matching host Lean. The
unified profile runs the Lean audits on the worker. Worker replay is
available only when the caller supplies the patched Nanoda binary.

### Independent remote checker targets

The Bazel DAG exposes seven separate `replay_*` targets with one shared
`portable` export dependency; `replay` aggregates their receipts. The
trusted formalized-papers reusable workflow may opt into `remote-replay`
using the existing immutable IFRL Linux/amd64 worker image. It defaults to
the original local sandbox and keeps the independent Lake comparison.

The worker's stock Nanoda is **not** eligible for replay. The workflow builds
a static musl executable from the existing verified Lean 4.36 Nanoda stock
commit, exact PR45 developer patch, locked Cargo dependencies and Rust 1.89.0.
It checks that the executable has no ELF interpreter or needed shared
libraries, then supplies the executable as a declared Bazel action input.
The other pinned Lean kernels are provided by the immutable worker image.

Worker replay checks every proof compilation, exporter and kernel runner
against the actual Bazel execution log. It matches the seven checker
commands to the recorded export output and its digest. The Nanoda input must
match the SHA-256 of the portable binary built for the run. One-time
validation can require uncached remote
execution with `require-uncached-remote-replay`. This requires
`remote-replay: true` on a trusted event and fails if only local replay
is available. It also checks that the native patched checker accepts the
exact downloaded export in Bubblewrap.
Consumers of the original reusable workflow still get its independent
Lake receipt comparison.

### Reports and selected exports

The original paper profile exposes the elaboration-time report outputs
(`//:reports`) and the first-party PaperLib helper launcher
(`//:paperlib`). Report text is a declared artifact of its Lean compilation
action, not a second proof build. The helper runs through Bazel's executable
target with explicit project and standalone artifact roots.

`lean_selected_export` is for consumers with an explicit declaration
inventory and pinned external exporter sources. It uses the same closed
Lean artifact runfile interface as the existing export rule, compiles the
supplied exporter support source, and emits the selected export. Its host
Lean runtime is explicit and the export action is local-only; no dependency
on a path absent from the remote image is implied. The unified consumer
instead registers the pinned exporter's modules as ordinary compilation
targets and uses `lean_check_action` with explicit declaration files for
both selected exports. Only the Rocq importer and its compilation need
the host Nix toolchain.
