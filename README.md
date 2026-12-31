# Lean Bazel paranoid

Extracted from IFRL's checked six-kernel replay machinery. See [source
provenance](PROVENANCE.md) and the original [GPL-3.0 license](LICENSE).
The initial extraction is kept distinct from changes for the first new consumer.

The entry point prepares a fresh Bazel workspace from a reviewed Lake package
profile. It does not execute the consuming repository's Bazel configuration.

```sh
python3 -I ci/lean-paranoid/graph.py PROJECT PROFILE DECLARATION WORKSPACE LEAN_PREFIX
cd WORKSPACE
bazel build --incompatible_autoload_externally= //:proofs //:replay
```

IFRL and its existing consumer profiles retain their exact Lake file pins.
For `formalized-papers`, the root profile checks the four original libraries
and one default library for every tracked paper. Each new library supplies
a source directory under `arxiv`, `journals` or `other` and the same
`Papers.<slug>.+` glob as its standalone `formalized-paper` package.
The slug replaces hyphens in the package name with underscores. The root
and standalone inventories must each cover all tracked proof sources.

Adding papers within this layout requires no shared workflow revision.
The two supported standalone option sets, PaperLib dependency and root
settings are explicit in `ci/lean-paranoid/graph.py`. Review changes to
these settings in this repository. Run the regression suite with
`python3 -B ci/lean-paranoid/test_paper_profiles.py`.

`//:checks` and `//:audit` are root paper targets.
The workspace inventory and `artifacts.py` support a separate standalone
package check without recompiling first-party sources under Lake.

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
Full hosted CI and BuildBuddy execution remain to be verified. This extraction
does not change IFRL itself.

### Worker compilation

For an immutable BuildBuddy worker image, pass both the verified host prefix
and the image's exact Lean prefix:

```sh
python3 -I ci/lean-paranoid/graph.py PROJECT PROFILE DECLARATION WORKSPACE HOST_LEAN_PREFIX worker WORKER_LEAN_PREFIX
```

Worker compilation actions use the image-provided executable and explicit
source, setup, and import-artifact inputs. The consumer must pin the image
digest, use remote execution without local fallback, and select local test
execution for the generated audit launchers; these use the host's matching
Lean toolchain to load the downloaded artifacts. The original direct and
sandbox modes retain their tool selection. This is a compilation-only worker
path: do not run worker-mode paranoid replay with a stock Nanoda image.
The inherited six-kernel replay workflow still builds the pinned Nanoda fix.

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
against the actual Bazel execution log and verifies all seven actions consume
the same export digest. The Nanoda action must consume the exact built
portable binary's SHA-256. One-time validation can require uncached remote
execution with `require-uncached-remote-replay`; this also checks that the
native patched checker accepts the exact downloaded export in Bubblewrap.
The ordinary independent Lake receipt comparison remains in force.

### Reports and selected exports

The paper profile also exposes the elaboration-time report outputs
(`//:reports`) and the first-party PaperLib helper launcher
(`//:paperlib`). Report text is a declared artifact of its Lean compilation
action, not a second proof build. The helper runs through Bazel's executable
target with explicit project and standalone artifact roots.

`lean_selected_export` is for consumers with an explicit declaration
inventory and pinned external exporter sources. It uses the same closed
Lean artifact runfile interface as the existing export rule, compiles the
supplied exporter support source, and emits the selected export. Its host
Lean runtime is explicit and the export action is local-only; no dependency
on a path absent from the remote image is implied.
