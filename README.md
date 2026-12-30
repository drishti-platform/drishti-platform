<!-- Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE. -->

<p align="center"><picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/drishti_logo-on-dark.svg">
  <img src="brand/drishti_logo-on-light.svg" alt="Drishti framework mark: a ring and core with an orbit and three satellites" width="140">
</picture></p>

<h1 align="center">The Drishti platform</h1>

<p align="center"><b>Any data. Any domain. One grammar.</b><br>
<i>Your data is a treasury;</i> <b>Drishti is its sentinel.</b></p>

<p align="center">
  <a href="COMPATIBILITY.md"><img alt="platform release" src="https://img.shields.io/badge/versions-COMPATIBILITY.md-1f6feb"></a>
  <img alt="Java 25" src="https://img.shields.io/badge/Java-25-orange">
  <img alt="Python 3.13" src="https://img.shields.io/badge/Python-3.13-3776ab">
  <img alt="Windows | Linux | macOS" src="https://img.shields.io/badge/runs%20on-Windows%20%7C%20Linux%20%7C%20macOS-555">
  <img alt="licence" src="https://img.shields.io/badge/licence-proprietary-lightgrey">
</p>

**A platform for any domain, not a banking product.** Drishti connects to data where it lives (Delta and Iceberg lakes, files,
databases, streams), keeps it in one lake, aggregates on demand for any scope and explains every figure: where it came from, how it
was calculated and why it moved. Screens, reports and dashboards are described, not coded, in one grammar, and served to many users
at once with roles, masks, four eyes and an audit trail, on one machine or a cluster. Drishti never invents a number: it shows what
its sources supply and says exactly what is missing.

This repository is the **index** of the platform: which repositories there are, which versions go together, and the scripts that
fetch, build and bundle them. No product code lives here.

## In this README

[What the platform is](#what-the-platform-is) · [The repositories](#the-repositories) · [How they fit](#how-they-fit) ·
[Current release](#current-release) · [Releasing](#releasing-one-place-per-tagged-release) · [Get the code](#get-the-code) · [Build](#build) · [Run it](#run-it) ·
[Folder layout](#folder-layout) · [IDE launchers](#ide-launchers) · [Test kit](#test-kit) · [Scripts](#the-scripts-in-this-repository)

What comes next, sprint by sprint: [ROADMAP.md](ROADMAP.md) (two-week sprints from s13).

## What the platform is

**The framework is the mothership; a field is a module on it.** The server, the console, the lake layer and the screen language
are the framework. Everything specific to a field (its data shapes, measures, screens and rules) is a module, and a **domain
application** is a framework plus the modules of one field. Banking risk is the first application, never the definition of the
platform; Genomics runs on the same framework with no finance at all.

- **Data and storage.** One lake API over four stores that behave the same (Delta, Iceberg, PostgreSQL, Aerospike), a
  loader (JSON Lines and Parquet) with an inbox, retention and undo, and an in-memory lake. A hot memory keeps the newest dates of a
  table as one mapped file each, under every store, and a reader never says which tier answered.
- **Compute on the server.** Every figure is computed in Java on the server. Packs declare Python functions that people, engines and
  other functions call as the person asking; frames (Polars or Java) run a table's `steps:` over tables and files, also larger than
  memory; an engine's kept build streams to disk and queues for a slot.
- **Screens.** Rachana's Sutra language painted by Elements, plain JavaScript libraries for a grid with a pivot, charts, maps, forms
  and live tables. Rūpaka builds reports and boards on them. An AI assistant can write a Sutra through MCP tools; Rachana checks and
  compiles it and Elements draws it, with no generated code to trust.
- **Maths.** Drishti Math for statistics, linear algebra, optimisation, simulation and frames; Drishti Quant (in drishti-risk) for the
  finance formulas.
- **Operations.** Counters, health and an Admin page for pack functions, per-pack logs and an enforced memory limit, one build queue
  for engines, roles, masks, four eyes and an audit trail.
- **Reuse outside Drishti.** Rachana and Elements in your own Flask or FastAPI application (the GenUI sample shows one), Lake as a
  Delta and Iceberg library in Java or Python, Tools as shared Java utilities, the API repository as the way to write modules,
  plug-ins and engines.

What you can run on it:

- **Banking risk (the first application).** Trades and positions arrive from the trading systems a bank already runs (Endur,
  Calypso, Murex and others, each through its own source module) into one lake. Drishti computes VaR and expected shortfall by
  historical simulation for any scope, plus exposure and a pre-deal check of a trade against its limits. Every figure opens to its
  contributors, its scenarios and how it was calculated. VaR is closed by default: a role sees the nodes a site gives it, and
  the Banking guide says how to give them. The dates of the VaR window are built before people ask, each once, also on a cluster.
- **Genomics.** An application built with the Module SDK alone, which shows the platform carries no domain of its own: variants,
  samples, genes and cohorts, with a GWAS Manhattan plot, gene lollipops and an oncoprint. Its data is synthetic.
- **Drishti GenUI.** A standalone FastAPI application: you type a question, an agent assembles a Sutra from governed data with MCP
  tools, Rachana checks it and the page paints a working dashboard. The page computes nothing; every figure is answered by the
  server. It runs with a mock agent that needs no model or network.
- **Modules.** The framework ships four stock modules (reference data, market data, external data, news and events). More come from
  the [module catalogue](https://github.com/drishti-platform/drishti-modules). A module is added to and removed from a running
  server with one command or one click, and a role is granted or denied it in one place. A module can be written entirely in
  Python, with its engines named in `module.yaml` and no Java, no Maven step and no JAR; it is packed as a `.dmod` and installed
  like any other. The SA-CVA capital module ships that way.
- **One live stream.** Every followed visual of every page a person has open rides one stream from the server, so a page of forty
  live visuals needs one connection, and a slow browser is sent the newest answer, never a backlog.

Four rules hold for every repository:

- **The framework never names an application.**
- **Applications build against the framework SDK, pinned exactly.**
- **Banking and Genomics never share an install.** Each gets its own server, console, data and settings folder.
- **Every location comes from config or an environment variable.** No path is written into code.

## The repositories

Each repository is useful on its own and is released on its own. The versions that go together are in the
[current release](#current-release) below and, for every release, in [COMPATIBILITY.md](COMPATIBILITY.md).

| Repository | What it is |
|---|---|
| [drishti](https://github.com/drishti-platform/drishti) | the framework: the domain-free server and console, the stock modules, the guides |
| [drishti-rachana](https://github.com/drishti-platform/drishti-rachana) | the Sutra language, its compiler (Java, JavaScript, Python), fragment libraries, Data Protocol, Studio |
| [drishti-elements](https://github.com/drishti-platform/drishti-elements) | the JavaScript libraries (grid and pivot, charts, maps, inputs, live tables) and the painter |
| [drishti-lake](https://github.com/drishti-platform/drishti-lake) | one storage API over Delta, Iceberg, PostgreSQL, Aerospike and memory, with the loader and a parity kit |
| [drishti-tools](https://github.com/drishti-platform/drishti-tools) | shared, domain-free Java utilities |
| [drishti-math](https://github.com/drishti-platform/drishti-math) | maths, statistics, optimisation, simulation and frames for large data, on views over memory the host owns (Java, Arrow, optional native BLAS). Finance formulas are not here: they are Drishti Quant's, in drishti-risk |
| [drishti-api](https://github.com/drishti-platform/drishti-api) | how to extend Drishti, as one API 1.0 promise: the module API, plug-in SPI, analytics API, Module SDK, engine API with its kit, the Python SDK and the published HTTP surface |
| [drishti-ai](https://github.com/drishti-platform/drishti-ai) | model providers, guards and the MCP client; optional, off until configured |
| [drishti-platform-engines](https://github.com/drishti-platform/drishti-platform-engines) | the first-party platform engines the server loads from `lib/engines` |
| [drishti-risk](https://github.com/drishti-platform/drishti-risk) | market and counterparty risk engines and Drishti Quant (the Banking application's pin) |
| [drishti-modules](https://github.com/drishti-platform/drishti-modules) | the module catalogue: content for domains beyond the framework's stock modules |
| [drishti-rupaka](https://github.com/drishti-platform/drishti-rupaka) | Rūpaka: BI and GenBI, the module `rupaka` |
| [drishti-banking](https://github.com/drishti-platform/drishti-banking) | the Banking application: market risk, counterparty exposure and the trading-system source modules |
| [drishti-genomics](https://github.com/drishti-platform/drishti-genomics) | the Genomics application |
| [drishti-genui-sample](https://github.com/drishti-platform/drishti-genui-sample) | Drishti GenUI: a standalone FastAPI sample that turns a question into a live dashboard |
| [drishti-publication](https://github.com/drishti-platform/drishti-publication) | decks, articles and posts (sources and built files); not a product, only mirrored, never built |

`drishti-modules` and `drishti-publication` have no version of their own: a release row names the tag (the release's name) put on their `main`. `drishti-engine` (the engine API and kit) is retired: its contents live in
`drishti-api`. The Rachana fragment libraries are part of each Rachana release; `drishti-rachana-libraries` is an archived
repository.

### How they fit

```mermaid
flowchart LR
  T[Drishti Tools] --> R[Drishti Rachana]
  T --> L[Drishti Lake]
  T --> A[Drishti API]
  M[Drishti Math] --> A
  M --> D
  R --> A
  L --> A
  A --> AI[Drishti AI]
  A --> PE[Platform engines]
  A --> K[Drishti Risk]
  L --> K
  E[Drishti Elements] -. vendored .-> R
  R --> D[Drishti]
  L --> D
  A --> D
  AI --> D
  PE -. engine JARs .-> D
  E -. vendored .-> D
  D -. framework SDK .-> APP[Banking, Genomics, Rūpaka]
  K -. engine JARs .-> APP
```

Rachana, Lake and the API build on Tools. Drishti Math needs nothing of the platform; the API's engine kit and the framework use it.
Drishti builds on Rachana, Lake, Math and the API, carries Drishti AI and the platform engines, and vendors the Elements bundles
(Elements has no Java build). Applications build against the framework's SDK, pinned exactly. Banking pins Drishti Risk and
installs its two engine JARs into its own folder.

## Current release

<!-- platform:current:begin (generated by make_compatibility.py from platform.yaml: edit that file) -->
**Current release: s13** (2026-12-29). Versions that go together:

| Product | Version | Tag |
|---|---|---|
| [drishti-tools](https://github.com/drishti-platform/drishti-tools) | 1.3.0 | `v1.3.0` |
| [drishti-rachana](https://github.com/drishti-platform/drishti-rachana) | 1.10.1 | `v1.10.1` |
| [drishti-lake](https://github.com/drishti-platform/drishti-lake) | 0.11.1 | `v0.11.1` |
| [drishti-elements](https://github.com/drishti-platform/drishti-elements) | 4.2.1 | `v4.2.1` |
| [drishti-math](https://github.com/drishti-platform/drishti-math) | 0.3.0 | `v0.3.0` |
| [drishti-api](https://github.com/drishti-platform/drishti-api) | 1.1.0 | `v1.1.0` |
| [drishti-ai](https://github.com/drishti-platform/drishti-ai) | 0.10.1 | `v0.10.1` |
| [drishti-platform-engines](https://github.com/drishti-platform/drishti-platform-engines) | 0.6.0 | `v0.6.0` |
| [drishti-risk](https://github.com/drishti-platform/drishti-risk) | 0.6.0 | `v0.6.0` |
| [drishti](https://github.com/drishti-platform/drishti) | 2.9.11.i_13 | `v2.9.11.i_13` |
| [drishti-genui-sample](https://github.com/drishti-platform/drishti-genui-sample) | 1.5.1 | `v1.5.1` |
| [drishti-banking](https://github.com/drishti-platform/drishti-banking) | 1.6.0 | `v1.6.0` |
| [drishti-genomics](https://github.com/drishti-platform/drishti-genomics) | 0.2.1 | `v0.2.1` |
| [drishti-rupaka](https://github.com/drishti-platform/drishti-rupaka) | 0.13.0 | `v0.13.0` |
| [drishti-modules](https://github.com/drishti-platform/drishti-modules) | s13 | `s13` |
| [drishti-publication](https://github.com/drishti-platform/drishti-publication) | i12 | `i12` |

Everything in one place: the [s13 release page](https://github.com/drishti-platform/drishti-platform/releases/tag/s13) (every product, document and publication) and its [`drishti-everything-s13-source.zip`](https://github.com/drishti-platform/drishti-platform/releases/download/s13/drishti-everything-s13-source.zip) (one download: every repository above at these pins, with all documents).
<!-- platform:current:end -->

Every earlier release, and the rules for combining versions: [COMPATIBILITY.md](COMPATIBILITY.md). The machine-readable source of
both is [platform.yaml](platform.yaml). A product a release does not touch keeps its version in that release's row.

## Releasing (one place per tagged release)

Every release and every patch has ONE page, `Drishti Platform <release>` on this repository's Releases (marked Latest), and ONE
`drishti-everything-<release>-source.zip` holding every live repository at the row's pins. The page is generated, never typed.

1. The row in `platform.yaml` (`status: pending`) names a ref for every live repository (the `repos:` and `extras:` keys); `python check_release.py --organisation` compares the lists of live and archived repositories with GitHub; `python make_compatibility.py` (one table: frameworks, applications, catalogue, publication; `--profile <.github checkout>/profile/README.md` writes the organisation profile block); `pytest tests` green.
2. The owner's OK and the release gate review, then the product tags. What is built for the release is built in this order: the server jar, the SDK (`build sdk --framework`), Rūpaka, Banking, Genomics, the other modules, then the zips. A package that uses the kernel's internals (Rūpaka, Banking) loads only on the one jar it was packed against, also when a later jar comes from the same commit: a new jar means every package again. `python check_packages.py --jar <home>/lib/drishti-server-exec.jar <folders with .dmod>` must print OK.
3. `python make_bundle.py --release <r> --everything --parent <folder of clones> --out <assets>`, `python make_bundle.py --release <r>` (framework zip), `python make_wheels.py --target all`. The everything zip holds every live repository whole, this one included (folder `drishti-platform/`, from the same commit as the files at the top), and fails when one is missing from the row or the zip.
4. `python make_release_page.py --release <r> --parent <folder> --sizes <assets>`: read the page once (its documents are one table row per document). The dry run of step 5 also lists the one generated first line "Superseded by <r>" that the previous release page gets (body only).
5. `python publish_release.py --release <r> --assets <assets>` is a DRY RUN: read the command list; `--execute --work <folder>` changes GitHub (tags of modules and publication, product titles and footers, the index release last with `--latest`).
6. `python check_release.py --release <r>` must print OK (GET only; it lists the everything zip by range requests). Then `unzip -l` the zip once.
7. Row to `status: released`, regenerate the tables, commit; the patch releases follow the same steps.

## Get the code

GitHub's green **Code, Download ZIP** on this page gives **only this index** (the scripts and this README), not the products.

- **One download.** Open **[Releases](https://github.com/drishti-platform/drishti-platform/releases)** and download
  `drishti-platform-<release>-source.zip`: every product's source at its release tag, the platform `pom.xml` and its IntelliJ
  launchers (`run-configs/`), Drishti's pinned Lake Python wheel already in `drishti/lib/wheels/`, `build_all.py` and checksums. On a
  machine without internet for pip, also download the wheel pack for your operating system. Then follow `START_HERE_WINDOWS.pdf`
  (or `_LINUX`, `_MACOS`) at the top of the zip.
- **With git.** `python clone_all.py --release <release>` clones every repository at the release's tags.

```
python clone_all.py --release latest        # every repository at the tags of a release (--develop for develop)
python clone_all.py --mirror                # the whole GitHub organisation (platform.yaml mirror:) on main, side by side
python clone_all.py --application drishti.genomics   # the framework release it runs on and the application at its tag
python make_bundle.py --release latest      # the source zip of the release
python make_bundle.py --application drishti.genomics # an application's source zip, its own pins included
```

## Build

```
python build_all.py --skip-tests            # every repository of the release, in order (tests run unless --skip-tests)
```

Each repository installs its jars into the Maven repository and the next one finds them there, in the order of
[platform.yaml](platform.yaml): Tools, Rachana, Lake, Math, the API, Drishti AI, the platform engines, then Drishti. Elements has no
Java build; Rūpaka, Banking and Genomics are built with their own `tools/app.py`. `--repo-local` uses a dedicated Maven repository
`<parent>/.m2-drishti` instead of `~/.m2`. Only Java 25 and Python 3.13 are needed: each repository carries its Maven wrapper, there
is no bash and no `.exe`. `pom.xml` here is the same build for Maven and IntelliJ (`mvn -DskipTests` in the parent folder).

## Run it

The steps below are for Windows; on Linux and macOS use `python3.13` and `/`. Unzip the source into `drishti-platform\` and the wheel
pack into `%USERPROFILE%\drishti-wheels\`, then:

```
cd drishti-platform
py -3.13 build_all.py --skip-tests
cd drishti\drishti-console
py -3.13 -m pip install --no-index --find-links "%USERPROFILE%\drishti-wheels" -r requirements.txt
py -3.13 -m pip install --no-index --find-links "%USERPROFILE%\drishti-wheels" -r ..\config\compute\locks\python.lock
cd ..
py -3.13 tools\drishti.py setup                                      # checks only; ends "Drishti is ready."
py -3.13 tools\drishti.py lake demo --engine java                    # the demo lakes, once
py -3.13 tools\drishti.py start all --demo                           # server and console
py -3.13 tools\drishti.py doctor --acceptance                        # the framework's stock acceptance check
```

Open `http://localhost:17480` (sign in `drishti-dev-admin` / `drishti-dev-admin123`). Drishti never creates a Python environment and
never installs packages: the two pip lines are yours, into the Python you choose. The same steps in IntelliJ IDEA and PyCharm, with
what you should see at each step: `START_HERE_*.pdf` and [IDE_GUIDE.md](IDE_GUIDE.md). Running Drishti for real users (Linux):
`drishti/docs/guides/OPERATIONS_GUIDE.md`, section "Production deployment (Linux)". An application is installed on the framework by
its own guide (for example Banking's `docs/DEPLOYMENT_GUIDE.md`).

## Folder layout

All repositories sit side by side in one parent folder:

```
~/IdeaProjects/drishti-platform/            (Windows: C:\Users\<you>\IdeaProjects\drishti-platform\)
    pom.xml  build_all.py  run-configs/  START_HERE_*.pdf  IDE_GUIDE.md
    drishti-tools/  drishti-rachana/  drishti-lake/  drishti-elements/  drishti-math/  drishti-api/  drishti-ai/  drishti-platform-engines/  drishti/
    (beside them, not built here: drishti-rupaka/  drishti-risk/  drishti-genui-sample/  drishti-banking/  drishti-genomics/  drishti-modules/  drishti-publication/)
    drishti-platform/          this repository, whole: clone_all.py, make_bundle.py, check_release.py, quick.py, the drill kit (drill/) and their tests
```

The framework repository:

```
drishti/
├── kernel/                        the server core: engine, engine host, module runtime, packs, registry, identity, common
├── capabilities/                  the server's capability jars (pivot, live tables, collaboration, cluster, entitlements, GenUI, ...)
├── compute/                       tables, inference, compute next to the data, the Sutra grammar host
├── plugins/                       the connector plug-ins (Delta, Iceberg, JDBC, Kafka, S3, ...)
├── modules/                       stock modules only
├── drishti-console/               the web console (Python)
├── config/                        settings and their examples
├── data/                          test and demo data
├── docs/                          architecture, guides, tutorials and admin documents
├── tools/                         the operator CLI (drishti.py) and tooling
├── testing/                       integration, benchmark and test-kit modules
├── deploy/                        Docker, AWS, systemd, Prometheus and Grafana files
└── packaging/                     the distribution build
```

An application repository follows one shape, with Banking as the example: `modules/`, `console-plugin/`, `config/`,
`distribution/` (the distribution descriptors), `testdata/`, `tests/`, `tools/` (`app.py`, the application CLI), `docs/` and
`run-configs/`.

## IDE launchers

Every launcher sits in a visible `run-configs/` folder, in a group named **IDE-part-purpose**:

| Group | Where | What |
|---|---|---|
| **IntelliJ-platform-build** | `drishti-platform` (IntelliJ IDEA) | `platform-clean-install`: the same build as `build_all.py` |
| **IntelliJ-drishti-build / -run / -test** | `drishti` (IntelliJ IDEA) | build Drishti, debug the server (demo, QA, samples), tests |
| **PyCharm-console-setup / -data / -run / -check** | `drishti/drishti-console` (PyCharm) | setup, demo lakes and loading, the server and the console, acceptance |
| **PyCharm-platform-build / -test** | `drishti-platform` (PyCharm) | clone all, build all, make bundle, the index's tests |
| **IntelliJ- / PyCharm-rachana, -lake, -elements-...** and **Tools** | each product's folder | that product's build, run, test, check, install |

From a terminal, `py -3.13 tools\drishti.py launchers --list` shows Drishti's launchers with their exact commands and
`launchers --run "<name>"` runs one. VS Code: open `drishti-platform.code-workspace`. The full IDE walk-through is
[IDE_GUIDE.md](IDE_GUIDE.md).

## Test kit

`quick.py` reads each repository's `tools/gates.yaml` (generators with their `--check` line, and the commit, merge and batch lists)
and runs the tier-0 checks:

| Command | What it does |
|---|---|
| `python3 quick.py commit` | before every commit, under 60 s, no JVM and no server: the generators' `--check` lines, the guards below, the licence header, a parse of changed Python, `pytest --collect-only` of changed tests, `node --check` of changed JavaScript, then the `commit` entries whose paths changed |
| `python3 quick.py merge` | the repository's `merge` entries (tier 1), in a heavy slot where they ask for one |
| `python3 quick.py doctor` | refuses, with the reason, a run that would write the owner's settings folder or `~/.m2`, uses `/tmp` for work, or holds a jar that is not the batch's |
| `python3 quick.py list TIER` | prints the entries of `generators`, `commit`, `merge` or `batch` |
| `python3 quick.py batch --build` / `--run` | `--build` makes the read-only batch set (`i11-batch/B<nn>`); `--run` starts, detached, every repository's `batch` entries on that set (one log per entry and `summary.tsv`; an entry whose needs are unmet is a failure) |
| `python3 quick.py skips LOG...` | compares the skips of a `pytest -rs` log or JUnit file with the repository's `tools/skips-known.txt`; an unknown skip, or a skip for a missing file, pack or checkout, exits 1 |
| `python3 quick.py metric --tier 0..3` | appends one measure line (3 = the release chain) |
| `python3 quick.py report` | prints the measures and the batch set (`--since DAYS`, `--lane`, `--repository`, `--json`) |
| `python3 drill/drill_ready.py --src <folder with one checkout per repository> --out <log folder>` | the pre-release check: the generated documents and PDFs current, the documents' commands and links, the pins and `-dev` labels, Sutra levels, the vendored trees and pack hashes, the Spring context boot and the guard tests ([drill/DRILL_READY.md](drill/DRILL_READY.md)) |
| `drill/chain.sh --release <name> [--keep-going] [--resume] [--from LEG] [--to LEG] [--only LEG] [--with-extras] [--smoke] [--dry]` | the release chain: the legs in `drill/legs/`, the environment in `drill/drill.env` (one JDK for every leg: JDK 25, or the one `DRILL_JAVA_HOME` names), one journal line per leg |
| `python3 drill/preflight.py --release <name> [--root DIR] [--start] [--built]` | what the legs need, one line each, and exit 1 when one is missing: the JDK, every checkout and its variable, the pinned wheels and that Python imports our packages from them, bare `python3`, Tools and Rachana in the drill's Maven repository, the versions of our products in every pom, the MinIO binary, the ports, disk, memory and Docker. `drill_ready.py` runs it first, and `drill/gate0.py` holds it |
| `python3 drill/gate0.py --release <name> \| --tree --repo DIR` | every gate check in minutes, before any heavy leg (`drill/parallel.sh` runs it first) and, with `--tree`, on every develop push (`drill/hooks.py install`); `--write-site` writes the drill's site file |
| `python3 drill/wave0.py --release <name> --shas FILE --from DIR --m2-seed DIR [--jar FILE] [--dry-run] [--compile-libs]` | what the drill starts from: a clone per repository at the cut's commit, the engines' link, the Maven repository with third-party files only, both pinned wheels, Tools and Rachana built from their clones, then the preflight and the static gate (`drill/static_gate.py`: every generated file current, every static rule green, with the server jar of the cut, which must be proved to come from the same commit by the `.build.json` that the build writes beside it). `--compile-libs` also compiles every library, with no test run |
| `python3 drill/cut.py trees\|flip\|check\|wheels\|redate\|dates\|later --parent DIR` | the version flip of a release from one table (`drill/cut-s13.toml`): worktrees on the cut's branch, every version, pin and manifest, the generators that need no JVM (the sizing workbook and capacity template, the test tags, `COMPATIBILITY.md`; every pending application row of `platform.yaml` pointed at the release key), separate commits for the versions, the generated documents and the landing lines; it stops before it writes when a file holds a version that the table doesn't know; `later` names the steps that need a build. A table with `cut_at_start` is flipped on develop on the sprint's first day with every date `unreleased`; `redate --date DAY` writes the publish day once (the CHANGELOG headings and the release row), and `dates [--final]` checks that every dated line holds the same value (gate0 `--release` shows the rows `cut at sprint start` and `release date`; `release plan` and the release script refuse a tag while a line still says `unreleased`, and accept in platform.yaml only the release row's date). A number changed after the cut is an ordinary commit; the table keeps the in-sprint number after the new one (`lib = ["1.2.0", "1.4.0", "1.3.0"]`), so a 1.3.0 left anywhere is found. It never pushes or tags |
| `drill/side.sh --release <name> [--plan] [--only PART]` | the parts that belong to one repository and to no leg; beside a running drill each waits for the console part of leg app1 and a low load (Elements' tests and census, the engines' Python tests, the Lake containers, the API on the shipped versions): a part with a green run on the same commit is counted, otherwise it runs |
| `python3 evidence_check.py PATH...` | refuses a folder or zip that holds a process environment or a secret (names the file, never the value); the two bundle scripts call it on every file they write |
| `drill/release-i12.sh --shas FILE [--cut FILE] [--execute]` | the release steps, a dry run unless `--execute` is given with every approval: the index tests on the released index first, then every version, tag and branch, the bundles and their checksums |

The guards (`guards/`, each reads files only and takes `--parent DIR` and `--ref origin/<branch>` to read the clones at a git ref
with no checkout): `sutra_levels.py` (a Sutra that uses a fragment written for a higher level), `pins.py` (one table, `pins.yaml`,
of every pin site), `vendor_refs.py` (a path under the vendored Elements pack that no longer exists), `pack_sha.py` (the vendored
copies of a pack agree), `generator_registry.py`, `leg_commands.py`, `parse_check.py` and `names_not_used.py` (another company's product
name in a tracked file or file name: each repository's `config/names-not-used.txt`, else this index's). Tests: `python3 -m pytest tests`.

## The scripts in this repository

Standard library only (Python 3.10 or later runs them); no bash, no `.exe`.

| Script | Does |
|---|---|
| `clone_all.py` | clones or updates every repository at a release's tags (`--release`), at a develop branch (`--develop [--branch B]`), as the whole organisation on main (`--mirror`) or for one application (`--application`); places `pom.xml`, `run-configs/` and the guides |
| `build_all.py [--release R \| --develop \| --bundle DIR] [--skip-tests] [--repo-local]` | builds and installs in order (from an unzipped source zip with no option); on Windows trusts the Windows certificate store; Maven gets a space-free temporary folder |
| `make_bundle.py --release R` (or `--application ID`; `--release R --applications` for every application of a release; `--release R --everything`) | the source zip: every repository at its tag, the top files and checksums (no `.git`, no IDE folders); `--everything`: every live repository of the organisation, this one included, RELEASE.yaml, RELEASE_PAGE.md, DOCS.md |
| `make_wheels.py --release R --target <os>` | the offline wheel pack: every wheel the console and the server's Python work need on that system, Python 3.13 |
| `make_start_here.py [--check]` | writes the three START_HERE pages from one template |
| `make_compatibility.py [--check]` | writes the version table of COMPATIBILITY.md and the current-release block above from `platform.yaml`; a test holds them to it |
| `make_release_page.py`, `publish_release.py`, `check_release.py` | the release page generated from `platform.yaml`; the publisher (dry run unless `--execute`); the GET-only checker of a published release (see Releasing) |
| `python -m release <command>` (folder `release/`) | the release command set: `lists`, `plan`, `dry-run`, `publish`, `after-publish`, `rehearse`; see [release/README.md](release/README.md) and [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md) |
| `tools/jira/` | rebuilds the Jira traceability workbook ([tools/jira/README.md](tools/jira/README.md)) |
| `check_packages.py --jar <exec jar> <folders>` | refuses a module package that was packed against another server jar (see Releasing) |
| `quick.py`, `drill/`, `guards/` | the test kit above |

## Links

Organisation: https://github.com/drishti-platform. Versions that go together: [COMPATIBILITY.md](COMPATIBILITY.md). Licence:
[LICENSE](LICENSE); proprietary, all rights reserved.
