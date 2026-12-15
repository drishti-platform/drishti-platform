<!--
Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
Drishti platform. Proprietary: see LICENSE.
-->
# drill_ready: the pre-drill check (i11)

One command, target 15 minutes, to run BEFORE a batch, a rehearsal or the release drill. It calls the tools the repositories already own; it
re-implements nothing except three small checks nobody owned (the -dev grep, Sutra level vs Rachana level, rachana-brief in .dmod).

```
export DRISHTI_PYTHON=~/IdeaProjects/drishti/drishti-console/.venv/bin/python
python3 drill_ready.py --src <folder with one checkout per repo> --out <log folder> [--release] [--m2 DIR] [--build-apps] [--no-maven]
```

`--src` has the layout of `i11-batch/B<nn>/src` (folder names: drishti, drishti-tools, drishti-rachana, drishti-lake, drishti-api, drishti-ai,
drishti-platform-engines, drishti-risk, drishti-rupaka, drishti-banking, drishti-elements, drishti-genui-sample, drishti-genomics, drishti-modules,
drishti-platform). Worktrees must be clean (a dirty one is a FAIL). `--release` is strict: any -dev/SNAPSHOT label, the pins guard `--release`.
Exit 0 only when no row is FAIL (SKIP rows are named gaps). Logs: `<out>/logs/<check>.log`, `<out>/summary.txt`, `<out>/results.json`.

Maven runs through `~/.cache/drishti-lanes/heavy.sh` (so it waits during a batch window or drill: run it before or after, or `--no-maven`)
with `-Dmaven.repo.local=--m2` (default `~/drishti-bench-scratch/drill-ready-m2`, seeded from `i11-batch/current/m2` without the framework group;
never `~/.m2`). `--no-heavy` only when the caller already holds a slot. Remove the m2 when done. TMPDIR is `~/drishti-bench-scratch/tmp`.

| Group | Check | Tool called |
|---|---|---|
| 1 | CONFIGURATION.md, UNDER_CONSTRUCTION, COMMAND_CATALOG, TABLE_CATALOGUE, contracts, feeds, glossaries, READMEs, product_docs, Help map, corpus (one row each) | `drishti/tools/docs/generate.py --check` |
| 1 | licence headers, settings catalogue, contracts, api_docs check-python, packgen make.py --check | `drishti/tools/drillkit/gate_static.py commands` (the drill's own list) |
| 1 | every `generators` + `commit` entry of each repo's gates.yaml (Banking, Rupaka, Rachana, Elements, index, framework) | `drishti-platform/quick.py commit` |
| 1 | PDFs current | `drishti/tools/docs/md_to_pdf.py --check` (fingerprint) |
| 1 | Javadoc built, every public member commented (unless `--skip-api-javadoc`) | `./mvnw -P api-docs process-classes`, `tools/api_docs.py check-java` |
| 2 | docs rot | `drishti-console/tests/test_docs_rot.py`; Banking `tests/console/test_docs_rot.py` (needs a Banking package: `--build-apps`) |
| 3 | pins table + release labels; -dev/SNAPSHOT grep over poms, pin files, VENDOR.md, VERSIONS.json | `guards/pins.py [--release]`; own grep (full list in logs/dev-grep.log) |
| 4 | Sutra/fragment levels (RCH-2008) | `guards/sutra_levels.py` |
| 4 | no Sutra above the Rachana language level; lake-wheel.pin = Lake version | own, small (Grammar.LEVELS + SINCE constants; pin file vs Lake pom) |
| 5 | Elements pack label + sha256 in framework, Rachana studio, Rupaka, GenUI sample; refs into the vendor tree | `guards/pack_sha.py`, `guards/vendor_refs.py`, `pack_sha.py --print`; GenUI `tests/test_latest_level.py`, `test_guard.py` |
| 6 | Spring context boot: `ModuleHealthTest` (full context, all capabilities + market_data), `KernelWithoutModulesTest` | JUnit via Maven (`kernel/drishti-server`; `testing/drishti-modules-it` runs its classes in the integration-test phase, so `ModuleHealthTest` and `ModuleArchitectureRulesTest` run alone, last, with `verify`) |
| 6 | guard tests: BrandingLiteralTest, ArchitectureRulesTest, ModuleArchitectureRulesTest, Microkernel{Boundary,Reach,LauncherAndMemory,Thread}GuardsTest, MicrokernelDocTest, NoBiProductInKernelGuardTest, TokenScopeGuardTest, TestPathsGuardTest, LaunchRootsTest; Lake LakePathsGuardTest; ApiSurfaceTest in drishti-api (4 modules), Lake, Tools, Rachana | JUnit via Maven; one row per class from surefire reports |
| 7 | rachana-brief jar in every built .dmod needing it (Rupaka), version = Rachana's | own (`--build-apps` builds sdk + Rupaka + Banking; removes the sdk/ it made) |
| 7 | generator-registry, leg-commands, parse guards; no `sdk/` in a worktree; `git status --porcelain` clean after the run | `guards/*.py`; own |

Build: `build_all.py --develop --skip-tests` over `--src` (about 5 min), which leaves `drishti/lib/drishti-server-*-exec.jar` that the checks of group 1 read.
`--skip-build` uses the jar already in `drishti/lib`.

Known gaps: the Banking generators that need `data/testdata` (packgen var/ccr/sensitivity, testdata) are not runnable in a bare checkout; Banking docs rot needs
a packed Banking module; no browser tests, no census, no Rachana/Rupaka JUnit beyond ApiSurface (those are the lanes, not a pre-check).
