<!--
Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
Drishti platform. Proprietary: see LICENSE.
-->
# The drill kit

What proves a release before it is tagged. In the commands, `<name>` is the release, `<parent>` the folder that holds the repositories,
`<bench>` the scratch folder of the drill (`DRILL_BENCH_ROOT`) and `<index>` this repository. Each script describes its options in its
header. The pre-release check `drill_ready.py` has its own page: [DRILL_READY.md](DRILL_READY.md). The release itself:
[release checklist](../docs/RELEASE_CHECKLIST.md).

## Gate 0 and the pre-push hook

| Command | What it does |
|---|---|
| `python3 drill/gate0.py --release <name> [--start]` | every gate check in minutes, before any heavy leg; reads only; exit 0 only when no line fails. `parallel.sh` runs it itself; a `chain.sh` run by hand does not |
| `python3 drill/gate0.py --tree --repo <folder of one repository>` | the sources alone: no site, no machine |
| `python3 drill/gate0.py --release <name> --write-site <site.env> --bench-root <bench> --lanes-root <folder> --platform-root <folder> --python <interpreter> --owner-dir <folder>\|none` | writes the drill's site file; `--owner-dir` is the live installation the drill must never read, or `none` |
| `python3 drill/hooks.py install --parent <parent> --bench <bench>` | every push to develop runs `gate0 --tree` on the pushed commit; run it from a lasting develop checkout of this repository, because the hook holds its path |
| `python3 drill/hooks.py lane-done --m2 <folder> --parent <parent> [--dry]` | at the close of a lane, removes its Maven repository once its branches are merged and nothing uses it |

The release mode also checks, from `drill/prechecks.py`: `module-versions` (every module changed since the last release has a higher number,
the same in `module.yaml` and its `pom.xml`); `refs` (each clone's last fetch is recent, fetched its branch, and origin's ref equals both what
the fetch printed and the listed commit; `DRILL_REFS_MAX_AGE_H`, default 12); `env+` (the engines home, the SDK README, no server running
on the drill's jar); `m2` (one fresh Maven repository per leg, none under `~/.m2`); `fae` (every Maven call goes on after a failed module);
`docs-checks` (settings catalogue, corpus, bring-your-data pages, documentation consolidation, documentation caps, the tutorial cap and the
code-size guard); `events-main` (a repository without `main` is planned as new, a `main` not fetched is a finding). A rolling label such as
`s15roll` reads the release row named by `DRILL_ROOM_RELEASE`.

Our two Python packages reach the legs without installing anything into the test interpreter: the site file names `DRILL_PYLIB`
(`<bench>/pylib`), and `drill.env` extracts the pinned Lake and Drishti API wheels there (`drill/pylib.py`: sha256 checked against
`lib/*-wheel.pin`, a new folder when a pin moves; `--write-site --wheels DIR` names where they are when `lib/wheels` lacks them) and puts
that folder first on `PYTHONPATH`. The installed-version rows read through it. A process that starts with a `PYTHONPATH` of its own, or
with `-I`/`-S`, does not see it. Commit subjects with a process word that are already on origin are acknowledged in
`drill/process-words-ack.tsv` (repository, commit, word, reason).

`drill/rolling.py` runs gate0 with `--rolling`: the quiet-machine rows (heavy slot, ticket, other JVMs) are reported, not judged, since the
rolling run waits on the load before each leg; the upgrade proof's stack snapshot is judged only with `--with-upgrade`. In every mode the
BOMs that leg libs builds (Lake, API, Math, engines, Risk, AI) are left to the framework leg's own check, and a commit-tier check that fails only
for the server jar or a packed module is not judged until the jar gate. The rolling root's release settings are `<bench>/release.ini`
(`release/release.example.ini` filled: its own clones, its scratch, a third-party Maven seed).

A check that needs the server jar is judged after the framework leg (the jar gate). Of the numbers that are no product version, only
those of `contract-literals.tsv` are judged.

The `api-breaks` check reads `docs/api-breaks.tsv` of Drishti Elements and looks for callers of each row in the other repositories: a
caller of a removed name fails, callers of changed behaviour are listed for the consumers' tests. In a drill the list must be there.

## Before a merge or a push: one command

`python3 drill/prepush.py --drishti <tree> --release <label>` (`--base <ref>` for another base; `--repos <parent>` if the other checkouts are
elsewhere; `--only` some of the parts). One PASS or FAIL line per part with seconds and log; exit 0 only when all pass.

| Part | What runs |
|---|---|
| `java`, `static`, `checks`, `docs` | the framework leg's gate: `gate_java` of the tree's `tools/drill.sh` under `heavy.sh`, and its three static jobs (`tools/drillkit/gate_static.py`). A gate job added to `drill.sh` that this does not run stops the command (exit 2) |
| `tags` | the tree's `tools/test_test_tags.py` |
| `repo` | the tree's `tools/repo_checks.py`: settings catalogue, domain boundary, commit hygiene, and the Java format when `java` is left out |
| `gate0` | `drill/gate0.py --tree` on the tree |

It needs `DRISHTI_LOCAL_MAVEN_REPO` (never under `~/.m2`), the pinned wheels in `lib/wheels`, and a server jar in `lib/` when `java` is left out.

Limits:

- `tags` sees tracked files only: `git add` a new test first.
- It can be stricter than the drill: the release's known-checks file is not read, and a flaky console test is not run again.

## Running the drill

Every command reads the site file named by `DRILL_SITE_ENV`, then `drill.env`. The site file is written by `gate0.py --write-site`, never
by hand ([site.example.env](site.example.env) shows its shape); it names `DRISHTI_MODULES_HOME`, where the preflight looks for
`modules/sa_ccr_py/module.yaml`, and `DRILL_OWNER_DIR`, the live installation or `none`. Run the drill as one systemd user unit named
`drishti-drill`, with that installation closed to it (`-p InaccessiblePaths=$DRILL_OWNER_DIR`): `parallel.sh` refuses to start while it
is readable. `parallel.sh` and `chain.sh` show the full `systemd-run` line in their headers.

| Command | What it does |
|---|---|
| `drill/parallel.sh --release <name> [--smoke]` | the whole drill in waves, the side legs beside them, then the verdict and the evidence file |
| `drill/parallel.sh --release <name> --resume` | only the legs whose key has no green line (below) |
| `drill/chain.sh --release <name> [--keep-going] [--resume] [--from LEG] [--to LEG] [--only LEG] [--with-extras] [--smoke] [--dry]` | the legs in `legs/`, one after another, one journal line each |

Legs: `libs`, `framework`, `homes`, `p1b`, `rupaka`, `on`, `app1`, `stores`, `app2`, `ai`, `cluster`, `extras`, `events` (the events
server, beside the framework leg), `modules` (the catalogue's kit and conformance on the proof home), `containment` (the containment suite in
three browsers, after `on` and before `app1`; green only when every browser ran blocking cases and missed none, a run of no case is
NOT RUN and red: `drill/containment_verdict.py` reads `results.json`, never the runner's exit code), and the side legs `cleanroom` and `upgrade`. Every leg runs on one JDK: 25, or the one
`DRILL_JAVA_HOME` names.

`DRILL_ROOT/DRILL-CLONES.txt` says that the folder holds the drill clones. A leg holds a shared lock on it while it runs. A release whose
`sources` setting is that folder (or links into it) says so, refuses to run while a leg runs, and holds the clones until it ends, so no leg
starts under it. The `lists` and `rehearse` of leg `cleanroom` on these clones run under the leg's own hold and share them. The rolling proof does not move the clones while a leg runs (`drill/clones_lock.py`).

## The environment of a drishti checkout's tests

`python -m release lane-env --repo <drishti checkout> [--bench DIR] [--lane NAME] [--print-env | --check | --fix [--jar FILE]]`, run from
this repository (or `python3 release/lane_env.py ...` from anywhere), says whether a drishti checkout (a worktree is fine) can run its
console and tools tests. Its contract, for the drishti test runs that call it before they start:

| Item | Value | Missing when |
|---|---|---|
| `JAVA_HOME` | `JAVA_HOME`, else `DRILL_JAVA_HOME`, else `/usr/lib/jvm/java-25-openjdk-amd64` | none of them is a JDK 25 |
| `DRISHTI_PYTHON` | the variable (never guessed) | not set, or not executable |
| `TMPDIR` | `TMPDIR`, else `<bench>/tmp` (`--bench`, default `DRILL_BENCH_ROOT`, else the site's default bench folder) | never: a `TMPDIR` under `/tmp` is replaced by `<bench>/tmp` |
| `DRISHTI_ENGINES_HOME` | the variable, else `drishti-platform-engines` (or `drishti-engines`) beside the checkout or beside its main checkout | no folder with `python/worker/src` |
| `DRISHTI_API_HOME` | the variable, else `drishti-api` beside the checkout or its main checkout (`tools/test_api_docs.py`, `tools/test_sdkbuild_folder.py`) | no folder with `java/drishti-api` |
| `DRISHTI_RACHANA_HOME` | the variable, else `drishti-rachana` beside the checkout (`tools/realdata/tests/test_pipeline.py`) | no `spec/1/rachana.lang.json` |
| `DRISHTI_TOOLS_HOME` | the variable, else `drishti-tools` beside the checkout (`tools/settings_catalogue.py`: the shared tls.* and proxy.* settings) | no `java/tools-net` |
| `DRISHTI_LOCAL_MAVEN_REPO` | the variable, else `<bench>/<name>-m2` (`--lane`, default the checkout's folder name) | under `~/.m2`, or no `drishti-kernel-api` at the `drishti.api.version` the checkout's pom pins |
| drishti-api built | `<DRISHTI_API_HOME>/java/drishti-kernel-api/target/drishti-kernel-api-<drishti.api.version>.jar`: the SDK test copies the kernel API from this build | absent (Maven then "cannot access drishti-kernel-api") |
| server jar | `lib/drishti-server-*-exec.jar` in the checkout (`tools/test_schemapack.py`, the console tests) | absent. `--fix --jar FILE` copies one; `--fix` alone builds it with `tools/drishti.py build jar --offline --maven-repo <DRISHTI_LOCAL_MAVEN_REPO>` under the site's heavy-job gate (`--heavy` names another script, `''` none). A jar older than the checkout's HEAD commit is a `lane-env: WARNING` line |
| platform engines built | `engine-capacity`, `engine-indicators` (`java/*/target`) and `engines-python` (`python/engine/target`) at the pom's `drishti.engines.version`, in `DRISHTI_ENGINES_HOME` (`--engines-home` names it) | one is absent |
| module packages | `modules/<id>-*.dmod` for every `modules/*/module.yaml` (sutra design, `tools/test_schemapack.py` WithJar) | one is absent. `--fix` builds them after the jar with `tools/drishti.py build modules` (needs the engines built) |

`--fix` refuses to build in the host folder (`--host`, default `DRILL_PLATFORM_ROOT`; with neither, `--fix` is refused) or to use an
engines build there: name a checkout and an engines build of your own.

`--print-env` writes `export NAME=value` lines for every item it found (`eval "$(python -m release lane-env --repo DIR --print-env)"`).
Every missing item is one line on standard error, `lane-env: MISSING <item>: <why and what to do>`. Exit 0 = all there, 1 = an item
missing, 2 = not a drishti checkout. gate0's `test-env` row runs the same check on the drill's drishti clone, without the jar (the
framework leg builds it, and likewise the API build, the engines build and the packages).

## Leg keys and resume

A leg's **key** is a hash of exactly what it reads: the repository trees, the kit files, the environment, the tools and the keys of the
legs whose artefacts it uses. A leg with a green line for its current key in the **evidence store** (`DRILL_EVIDENCE`, by default
`<bench>/evidence/legs.tsv`; one per machine, for every release) is not repeated, whichever run proved it. So after a fix only the legs
whose key moved run again. A changed or untracked file under a read path refuses the key; a red line after a green one on the same key is
named as an unstable leg. Each line of the store ends with what moved since that leg's previous line on the machine, the inputs by name and
never their values (`env DRILL_MVN_ARGS,repo drishti`; `-` for a rerun on the same key, `first` for the leg's first line); lines written before
that column (9 fields) are still read.

A leg is never green on an exit code alone where its tests leave reports: the framework leg is red when any test's last line at the commit in
the framework drill's journal failed, or when the journal holds no test of the commit (`drill/testlog.py red`), whatever `tools/drill.sh` ended with.

**The framework leg always resumes** (`tools/drill.sh --resume`; there is no mode switch). Its journal is kept beside the evidence store, one
per release and basis (`DRILL_FW_JOURNALS/<release>-<basis>.jsonl`; the basis, `legkeys.py basis framework drishti`, is the leg's key without
the drishti tree), so it survives fresh clones and the state folder that starts empty at every commit. At a new drishti commit the drill's
own rebase keeps a passed test only when every change is console code, tools, documents or a test source, and then only the tests the change
does not reach; any change to Java main sources, the build or a module's files reruns every part. Any other input that moves (another
repository, the kit, a setting, the tools, an upstream leg) names another basis, so a new journal and a full run. The framework's build,
its gate and what it installs run every time: only tests resume.

| Command (with `DRILL_SITE_ENV` set) | What it prints |
|---|---|
| `python3 drill/legkeys.py --load <name> plan` | the legs still to run, in order |
| `python3 drill/legkeys.py --load <name> why <leg>` | every input of the leg's key, and what moved since its last green key |
| `python3 drill/legkeys.py --load <name> keys` | each leg's key and the legs upstream of it |
| `python3 drill/legkeys.py --load <name> verdict` | exit 0 when every leg is green for its current key |

## The evidence file

`python3 drill/evidence.py --logs <bench>/logs/<name>/drill --root <drill root> --out <file>` writes the gate's evidence from what the run
left: each leg with its key and latest store line, the slow tests and the time budgets per part (`budgets.tsv`). `--notes <file>` adds
known limitations and rulings word for word. `parallel.sh` writes `<bench>/logs/<name>/g4-evidence.md` at its end.

## Clean room and upgrade proof

Both are legs, started by `parallel.sh` from minute 0, one after the other (`chain.sh --only cleanroom`, `--only upgrade` by hand).

- `cleanroom` runs the [release rehearsal and clean room](../release/README.md) on the drill's commits. Its settings file is
  `DRILL_RELEASE_INI` (copy `release/release.example.ini` and fill it in) and the release row `DRILL_ROOM_RELEASE`.
- `upgrade` upgrades a copy of a snapshot of an installation to the clean room's build, starts it on ports 28xxx and checks it. Take the
  snapshot beforehand, outside the drill unit: `drill/stack_snapshot.sh --framework <folder> --envs <folder> --app <folder> --out <bench>/stack-snapshot`.
  It holds the installation's secrets, so the output folder is private and may not be inside a git tree.
- `python3 drill/room.py check` says what the two legs still need.

Parts that belong to one repository and to no leg run by `drill/side.sh --release <name> [--plan] [--only PART]`.

`drill/deferred.tsv` puts a part off for named releases (part, releases, date, reason, known-limitations line). For those releases the
legs say DEFERRED, no verdict waits for the part, and the release page carries the line; every other release still owes it.

## Rolling proof

`drill/rolling.py` runs stale legs on develop's heads while the machine is free, so that most keys are already green at code complete.
[rolling/README.md](rolling/README.md) installs it.

## Shards and heavy slots

- `stores` starts with wave 2 (it needs only the framework leg), beside `app2`, the Rupaka homes and the proof legs, and may overlap `app1`.
- `app1` runs its Java side (start, goldens, integration tests) beside its lake, console and browser side, then the application's `timing`
  part alone. A load that stays at or above the core count for 30 minutes reds `app1` with its reason; it never starts anyway.
- The framework's Java tests are two parts, `N-java-1` and `N-java-2`; `--parts=N-java` selects both.
- Slots: the clean room counts as one, so the chain runs on 2 until the side legs (the upgrade copy too) have ended, then on 3; `stores`
  starts only then. The chain's legs take no heavy slot themselves.
- Heavy jobs go through `heavy.sh`: `HEAVY_SLOTS`, else the number in `heavy-slots`, else 3 slots; it holds its own jobs at 2 for as long
  as a drill or rehearsal unit is active, so a third waits. Lane jobs wait for the drill (`HEAVY_DURING_DRILL=1` is for the drill's own jobs).

## Homes and reruns

- `legs/homes.sh` copies each checkout to its home with a git folder at the same commit (objects borrowed, nothing copied), so every check
  that asks git works there. The application's lake cache is removed with its home.
- The stores leg writes the build logs of the files the stores refused to `<log folder>/files-run`.
- The `on` leg packs the module again when the framework's jar is newer than the packed module. A red test file is run again alone, once;
  green on that rerun is flaky (logged in `on-again/flakes.log`) and does not fail the leg; red twice does.
- The judge reads each leg's known reds and refused files only from that leg's own run folder.
- The index tests run with `DRISHTI_OWNER_ENVS` pointing at an empty folder.

## Cutting a release

`drill/cut.py` flips every version from one table, `cut-<release>.toml`; every command needs `--table`: there is no default (Python 3.11 or later). It never pushes
and never tags. `--only repo,repo` limits it; its header lists every option.

| Command | What it does |
|---|---|
| `python3 drill/cut.py trees --from <folder> --parent <parent> --table <table>` | a worktree on the cut's branch for every repository the flip or the redate writes (the `[[date]]` ones too, never a link to a source clone); a left-over cut branch stops it, naming the command that removes or reuses it |
| `python3 drill/cut.py untrees --from <folder> --parent <parent> --table <table>` | after the release: removes the cut's worktrees and deletes its branch wherever the source clone holds it; a branch with commits left, or a worktree with changes, is kept and named (exit 1) |
| `python3 drill/cut.py flip --parent <parent> --table <table> --dry-run` / `--commit` | every version, pin and manifest, and the generators that need no JVM; stops before writing if a file holds a version the table does not know |
| `... check` | no old version anywhere; every pending application row names the release key |
| `... wheels` | both pinned wheels, built twice, their sha256 into the pins |
| `... redate --date <day> --commit` | writes the publish day into the CHANGELOG headings and the release row |
| `... rehearse --parent <parent> --date <day> --out <folder>` | the publish minute on scratch copies: redate, `dates --final`, docs rows D4, D5, D6 (run it before the drill's list is written) |
| `... dates [--final]` | every dated line holds the same value; `--final`: one day, no `unreleased` |
| `... later` | names the steps that need a build |

A table with `cut_at_start = true` is flipped on develop on the sprint's first day with every date `unreleased`, so that an old number
brought back by a later merge is red at once. `redate` writes the publish day once: documents only, no leg runs again. A tag is refused
while a line still says `unreleased`.
