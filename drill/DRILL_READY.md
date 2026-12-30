<!--
Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
Drishti platform. Proprietary: see LICENSE.
-->
# drill_ready: the pre-drill check

One command, target 15 minutes, to run BEFORE a batch, a rehearsal or the release drill. It calls the tools the repositories already own; it
re-implements nothing except three small checks nobody owned (the -dev grep, Sutra level vs Rachana level, rachana-brief in .dmod).

```
export DRISHTI_PYTHON=<the test interpreter>
python3 drill_ready.py --src <folder with one checkout per repo> --out <log folder> [--release --drill-release i12] [--m2 DIR] [--build-apps] [--no-maven] [--only-api-javadoc | --skip-api-javadoc]
```

`--src` has the layout of `i11-batch/B<nn>/src` (folder names: drishti, drishti-tools, drishti-rachana, drishti-lake, drishti-api, drishti-ai,
drishti-platform-engines, drishti-risk, drishti-rupaka, drishti-banking, drishti-elements, drishti-genui-sample, drishti-genomics, drishti-modules,
drishti-platform). Worktrees must be clean (a dirty one is a FAIL). `--release` is strict: any -dev/SNAPSHOT label, the pins guard `--release`.
Exit 0 only when no row is FAIL (SKIP rows are named gaps). Logs: `<out>/logs/<check>.log`, `<out>/summary.txt`, `<out>/results.json`.

Maven runs through `heavy.sh`, the machine's gate for heavy jobs (`drill/heavy.sh`; so it waits during a batch window or drill: run it before or
after, or `--no-maven`), with `-Dmaven.repo.local=<--m2>` (default `drill-ready-m2` in the scratch folder, seeded from the current batch set's Maven
repository without the framework group; never `~/.m2`). `--no-heavy` only when the caller already holds a slot. Remove the m2 when done. TMPDIR is in
the scratch folder, not `/tmp`.

`--drill-release NAME` (required with `--release`; `DRILL_SITE_ENV` names the site file) first checks the environment the legs get, one row each, and stops
before any build when a row fails. After the build it checks what the build must have left. `drill/parallel.sh` runs the same rows again before its first leg,
then with the owner's stack down and 40 GB of memory available. Alone: `python3 drill/preflight.py --release i12 --root <src>`.

| Group | Check | Tool called |
|---|---|---|
| 0 | one JDK (25) = the Java release of every pom; every checkout and the `drishti-platform-engines` link; DRISHTI_API_HOME, DRISHTI_RISK_HOME, DRISHTI_RACHANA, DRISHTI_ELEMENTS, DRISHTI_HOME, DRISHTI_RISK_RECORDED; DRISHTI_MINIO_BIN, and that the framework's drill passes it on; the drishti_client and drishti_lake wheels = their pins; `-Ddrishti.risk.jars` passed by Banking; the interpreter, that bare `python3` is the same one and that it imports our packages from the pinned wheels, the copies installed in it (version and every file as in the pinned wheels), a console process's copies; Tools and Rachana of the cut in the drill's Maven repository (its own clones only); every version of our products in a pom = the one a checkout makes; free ports (with `--start` also no held heavy slot, no queued ticket and no foreign JVM, by the framework's own pre-flight), disk, memory, Docker and its images | `drill/preflight.py` |
| B | after the build: the Risk engine JARs, the platform engine JARs, the Genomics engine | `drill/preflight.py --built` |
| 1 | CONFIGURATION.md, UNDER_CONSTRUCTION, COMMAND_CATALOG, TABLE_CATALOGUE, contracts, feeds, glossaries, READMEs, product_docs, Help map, corpus (one row each) | `drishti/tools/docs/generate.py --check` |
| 1 | licence headers, settings catalogue, contracts, api_docs check-python, packgen make.py --check | `drishti/tools/drillkit/gate_static.py commands` (the drill's own list) |
| 1 | every `generators` + `commit` entry of each repo's gates.yaml (Banking, Rupaka, Rachana, Elements, index, framework) | `drishti-platform/quick.py commit` |
| 1 | PDFs current | `drishti/tools/docs/md_to_pdf.py --check` (fingerprint) |
| 1 | Javadoc built, every public member commented (unless `--skip-api-javadoc`) | `./mvnw -P api-docs process-classes`, `tools/api_docs.py check-java` |
| 2 | docs rot | `drishti-console/tests/test_docs_rot.py`; Banking `tests/console/test_docs_rot.py` (needs a Banking package: `--build-apps`) |
| 3 | pins table + release labels; -dev/SNAPSHOT grep over poms, pin files, VENDOR.md, VERSIONS.json | `guards/pins.py [--release]`; own grep (full list in logs/dev-grep.log) |
| 4 | Sutra/fragment levels (RCH-2008) | `guards/sutra_levels.py` |
| 4 | no Sutra above the Rachana language level; the wheel pins = the versions of Lake and the Drishti API | own, small (Grammar.LEVELS + SINCE constants; pin files vs the two poms) |
| 5 | Elements pack label + sha256 in framework, Rachana studio, Rupaka, GenUI sample; refs into the vendor tree | `guards/pack_sha.py`, `guards/vendor_refs.py`, `pack_sha.py --print`; GenUI `tests/test_latest_level.py`, `test_guard.py` |
| 6 | Spring context boot: `ModuleHealthTest` (full context, all capabilities + market_data), `KernelWithoutModulesTest` | JUnit via Maven (`kernel/drishti-server`; `testing/drishti-modules-it` runs its classes in the integration-test phase, so `ModuleHealthTest` and `ModuleArchitectureRulesTest` run alone, last, with `verify`) |
| 6 | guard tests: BrandingLiteralTest, ArchitectureRulesTest, ModuleArchitectureRulesTest, Microkernel{Boundary,Reach,LauncherAndMemory,Thread}GuardsTest, MicrokernelDocTest, NoBiProductInKernelGuardTest, TokenScopeGuardTest, TestPathsGuardTest, LaunchRootsTest; Lake LakePathsGuardTest; ApiSurfaceTest in drishti-api (4 modules), Lake, Tools, Rachana | JUnit via Maven; one row per class from surefire reports |
| 7 | rachana-brief jar in every built .dmod needing it (Rupaka), version = Rachana's | own (`--build-apps` builds sdk + Rupaka + Banking; removes the sdk/ it made) |
| 7 | generator-registry, leg-commands, parse guards; no `sdk/` in a worktree; `git status --porcelain` clean after the run | `guards/*.py`; own |

Build: `build_all.py --develop --skip-tests` over `--src` (about 5 min), which leaves `drishti/lib/drishti-server-*-exec.jar` that the checks of group 1 read.
`--skip-build` uses the jar already in `drishti/lib`.

Known gaps: the Banking generators that need `data/testdata` (packgen var/ccr/sensitivity, testdata) are not runnable in a bare checkout; Banking docs rot needs
a packed Banking module; no browser tests, no census, no Rachana/Rupaka JUnit beyond ApiSurface (those are the lanes, not a pre-check).

## The drill's site file, homes and reruns

- **Gate 0.** `python3 drill/gate0.py --release <name>` runs every gate check before the first heavy leg (`parallel.sh` runs it itself); `--tree` judges the sources alone. `python3 drill/hooks.py install --parent <folder of the repositories> --bench <scratch folder>` makes every push to develop run it (run from a lasting develop checkout of this repository); `hooks.py lane-done --m2 <folder> --parent <repositories>` removes a finished lane's Maven repository at its close. What needs the server jar is judged after the framework leg (the jar gate). Of the numbers that are no product version only those of `drill/contract-literals.tsv` are judged.
- **Shards (R7).** `stores` starts with wave 2 (it needs only the framework leg: its checkout, jar and ports 18900 up), beside app2, the Rupaka homes and the proof legs, and may overlap app1 (app1's load guard stays). app1 runs its Java side (`start,goldens,it`, in `<state>/out`) beside the lake, console and browser (in `<state>/out/ui`) once the package is installed, the UI side with its own application home (the package installed again), settings folder and lake cache; then Banking's `timing` part alone (the tests tagged timing, left out of `it`). The judge and the skip check read both folders. A load that stays at or above the core count for 30 minutes reds app1 with its reason; it never starts anyway. The framework's N-java is two parts, `N-java-1` and `N-java-2` (drishti `tools/drillkit/drill_parts.py`); `--parts=N-java` selects both.
- **Site file.** Written by `python3 drill/gate0.py --release <name> --write-site <file> ...`, never by hand (template: `drill/site.example.env`). It names
  `DRISHTI_MODULES_HOME` among the homes the preflight checks (`modules/sa_ccr_py/module.yaml` must be there).
- **Homes.** `drill/legs/homes.sh` copies each checkout to its home and gives the home a git folder at the same commit (objects borrowed from
  the checkout, nothing copied), so every check that asks git works in the home. The application's lake cache is removed with its home.
- **Refused files.** The stores leg writes `<log folder>/files-run`: the build logs of the files the stores refused.
- **The on leg.** When the framework's jar is newer than the application's packed module, the leg packs the module again before it runs. A red
  test file is run again alone, once (`drill/on_reds.py again`); a test green on that rerun is FLAKY, logged in `<leg folder>/on-again/flakes.log`,
  and does not fail the leg. A test red twice does.
- **The judge** reads each leg's known reds and refused files only from that leg's own run folder, never an older run's.
- **The index tests** never read the owner's own folders: they run with `DRISHTI_OWNER_ENVS` pointing at an empty test folder.
