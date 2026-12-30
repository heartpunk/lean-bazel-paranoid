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

Profiles are exact admitted Lake configurations. IFRL and its existing consumer
profiles retain their original behavior. `formalized-papers` covers the root
library inventory plus check modules; `formalized-paper` covers each admitted
standalone Lake package. `//:checks` and `//:audit` are root paper targets.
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
