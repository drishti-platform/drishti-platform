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
  <img alt="Java 21" src="https://img.shields.io/badge/Java-21-orange">
  <img alt="Python 3.13" src="https://img.shields.io/badge/Python-3.13-3776ab">
  <img alt="Windows | Linux | macOS" src="https://img.shields.io/badge/runs%20on-Windows%20%7C%20Linux%20%7C%20macOS-555">
  <img alt="licence" src="https://img.shields.io/badge/licence-proprietary-lightgrey">
</p>

**A platform for any domain, not a banking product.** Drishti connects to data where it lives (Delta and Iceberg lakes, files,
databases, streams), keeps it in one lake, aggregates on demand for any scope and explains every figure: where it came from, how it
was calculated and why it moved. Screens, reports and dashboards are described, not coded, in one grammar, and served to many users
at once with roles, masks, four eyes and an audit trail, on one machine or a cluster. Drishti never invents a number: it shows what
its sources supply and says exactly what is missing.

**The framework is the mothership; a field is a module on it.** The server, the console, the lake layer and the screen language are
the framework. Everything specific to a field (its data shapes, measures, screens and rules) is a module, and a **domain application**
is a framework plus the modules of one field. Banking risk is the first application, never the definition of the platform; Genomics
runs on the same framework with no finance at all.

**Visual analytics and GenUI from the same parts.** Screens are written in **Rachana**'s Sutra language and painted by **Elements**,
plain JavaScript libraries for a grid with a pivot, charts, maps, forms and live tables. **Rūpaka** is the BI and GenBI product on
them. An AI assistant can write a Sutra through MCP tools; Rachana checks and compiles it and Elements draws it, with no generated
code to trust. The same parts work outside Drishti: Rachana and Elements in your own Flask or FastAPI application (the GenUI sample
shows one), Lake as a Delta and Iceberg library in Java or Python, Tools as shared Java utilities, the API repository as the way to
write modules, plug-ins and engines.

This repository is the **index** of the platform: which repositories there are, which versions go together, and the scripts that fetch
and build them. No product code lives here.

## The repositories

Each repository is useful on its own and is released on its own. The versions that go together are in the
[current release](#current-release) below and, for every release, in [COMPATIBILITY.md](COMPATIBILITY.md).

| Repository | What it is |
|---|---|
| [drishti](https://github.com/drishti-platform/drishti) | the framework: the domain-free server and console, the stock modules, the guides |
| [drishti-rachana](https://github.com/drishti-platform/drishti-rachana) | the Sutra language, its compiler (Java, JavaScript, Python), fragment libraries, Data Protocol, Studio |
| [drishti-elements](https://github.com/drishti-platform/drishti-elements) | the JavaScript libraries (grid and pivot, charts, maps, inputs, live tables) and the painter |
| [drishti-lake](https://github.com/drishti-platform/drishti-lake) | one storage API over Delta, Iceberg, plain files, PostgreSQL, Aerospike and memory, with the loader and a parity kit |
| [drishti-tools](https://github.com/drishti-platform/drishti-tools) | shared, domain-free Java utilities |
| [drishti-api](https://github.com/drishti-platform/drishti-api) | how to extend Drishti: the module API, plug-in SPI, analytics API, Module SDK, engine API with its kit, Python SDK |
| [drishti-ai](https://github.com/drishti-platform/drishti-ai) | model providers, guards and the MCP client; optional, off until configured |
| [drishti-platform-engines](https://github.com/drishti-platform/drishti-platform-engines) | the first-party platform engines the server loads from `lib/engines` |
| [drishti-risk](https://github.com/drishti-platform/drishti-risk) | market and counterparty risk engines (the Banking application's pin) |
| [drishti-modules](https://github.com/drishti-platform/drishti-modules) | the module catalogue: content for domains beyond the framework's stock modules |
| [drishti-rupaka](https://github.com/drishti-platform/drishti-rupaka) | Rūpaka: BI and GenBI, the module `rupaka` |
| [drishti-banking](https://github.com/drishti-platform/drishti-banking) | the Banking application: market risk, counterparty exposure and the trading-system source modules |
| [drishti-genomics](https://github.com/drishti-platform/drishti-genomics) | the Genomics application: variants, genes, samples and cohorts |
| [drishti-genui-sample](https://github.com/drishti-platform/drishti-genui-sample) | Drishti GenUI: a standalone FastAPI sample that turns a question into a live dashboard |
| [drishti-math](https://github.com/drishti-platform/drishti-math) | Drishti Math: maths, statistics, optimisation, simulation and frames for large data, on views over memory the host owns (Java, Arrow, optional native BLAS); the framework's compute and the platform engines use it. Finance formulas are not here: they are Drishti Quant's, in drishti-risk |
| [drishti-publication](https://github.com/drishti-platform/drishti-publication) | decks (PowerPoint and PDF) for the platform and each product, the Medium article and the LinkedIn post; public, every figure checked against its source |

`drishti-modules` is not part of a release row. `drishti-engine` (the engine API and kit) is retired: its contents live in
`drishti-api`. The Rachana fragment libraries are part of each Rachana release; `drishti-rachana-libraries` is an archived repository.
[drishti-publication](https://github.com/drishti-platform/drishti-publication) (decks, articles and posts: sources and built files) is not a
product: it is only mirrored by `clone_all.py --mirror`, and nothing is built from it.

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

Rachana, Lake and the API build on Tools; Drishti Math needs nothing of the platform and the API's engine kit and the framework use it; Drishti builds on Rachana, Lake, Math and the API, carries Drishti AI and the platform engines, and
vendors the Elements bundles (Elements has no Java build). Applications build against the framework's SDK, pinned exactly. Banking
pins Drishti Risk and installs its two engine JARs into its own folder.

Four rules hold for every repository:

- **The framework never names an application.**
- **Applications build against the framework SDK, pinned exactly.**
- **Banking and Genomics never share an install.** Each gets its own server, console, data and settings folder.
- **Every location comes from config or an environment variable.** No path is written into code.

## Current release

<!-- platform:current:begin (generated by make_compatibility.py from platform.yaml: edit that file) -->
**Current release: i10b.2** (2026-12-13). Versions that go together:

| Product | Version | Tag |
|---|---|---|
| [drishti-tools](https://github.com/drishti-platform/drishti-tools) | fdb217b0bbce | `fdb217b0bbce` |
| [drishti-rachana](https://github.com/drishti-platform/drishti-rachana) | c64b0fe24909 | `c64b0fe24909` |
| [drishti-lake](https://github.com/drishti-platform/drishti-lake) | 62328dbacfec | `62328dbacfec` |
| [drishti-elements](https://github.com/drishti-platform/drishti-elements) | 9508d35ef033 | `9508d35ef033` |
| [drishti-api](https://github.com/drishti-platform/drishti-api) | 5ba0a0eff81a | `5ba0a0eff81a` |
| [drishti-ai](https://github.com/drishti-platform/drishti-ai) | 20322f964a0f | `20322f964a0f` |
| [drishti-platform-engines](https://github.com/drishti-platform/drishti-platform-engines) | 2e65a3f6321f | `2e65a3f6321f` |
| [drishti](https://github.com/drishti-platform/drishti) | cd9d4f75f2d4 | `cd9d4f75f2d4` |
| [drishti-genui-sample](https://github.com/drishti-platform/drishti-genui-sample) | 192433a941c7 | `192433a941c7` |
<!-- platform:current:end -->

Every earlier release, and the rules for combining versions: [COMPATIBILITY.md](COMPATIBILITY.md). The machine-readable source of both
is [platform.yaml](platform.yaml). A product a release does not touch keeps its version in that release's row.

> **Getting the code.** GitHub's green **Code, Download ZIP** on this page gives **only this index** (the scripts and this
> README), not the products. For **everything in one download**, open **[Releases](https://github.com/drishti-platform/drishti-platform/releases)**
> and download **`drishti-platform-<release>-source.zip`**: every product's source at its release tag, the platform `pom.xml` and its IntelliJ launchers (`run-configs/`), Drishti's pinned Lake Python wheel already in `drishti/lib/wheels/`, `build_all.py` and checksums.
> Then follow **`START_HERE_WINDOWS.pdf`** (or `_LINUX`, `_MACOS`) at the top of the zip. With git installed you can instead run
> `python clone_all.py --release <release>` from this index.

## What the platform does today

- **Data and storage.** One lake API over five stores that behave the same (Delta, Iceberg, plain files, PostgreSQL, Aerospike), a loader with an inbox, retention and undo, and an in-memory lake.
- **Compute on the server.** Every figure is computed in Java on the server. Packs declare Python functions that people, engines and other functions call as the person asking; frames (Polars or Java) run a table's `steps:` over tables and files, also larger than memory; an engine's kept build streams to disk and queues for a slot.
- **Screens.** Rachana's Sutra language (level 1.8: chart looks, a map that drills, table steps) painted by Elements; Rūpaka builds reports and boards on them; live tables can follow MCP streaming tools.
- **Maths.** Drishti Math for statistics, linear algebra, optimisation, simulation and frames; Drishti Quant (in drishti-risk) for the finance formulas.
- **Operations.** Counters, health and an Admin page for pack functions, per-pack logs and a memory limit that is enforced; one build queue for engines; a drill kit that checks the generated documents, the pins and the vendored trees before a release.

Where each is documented: the [framework README](https://github.com/drishti-platform/drishti) and its guides.

## What you can run

**Banking risk (the first application).** Trades and positions arrive from the trading systems a bank already runs (Endur, Calypso,
Murex and others, each through its own source module) into one lake. Drishti computes VaR and expected shortfall by historical
simulation for any scope, from the whole bank down to an ad-hoc set of trades, plus exposure and a pre-deal check of a trade against
its limits. Every figure opens to its contributors, its scenarios and how it was calculated, and a playground lets a user rebuild it
step by step in a spreadsheet.

**Genomics.** An application built with the Module SDK alone, which shows the platform carries no domain of its own. It reads VCF
files into variants, samples, genes and cohorts; its screens include a GWAS Manhattan plot, gene lollipops, an oncoprint across a
cohort and a protein-engineering workbench, all written as Sutras on Elements. Its data is synthetic.

**Drishti GenUI.** A standalone FastAPI application: you type a question, an agent assembles a Sutra from governed data with MCP
tools, Rachana checks it and the page paints a working dashboard. The page computes nothing; every figure is answered by the server.
It runs with a mock agent that needs no model or network, or a live model, and with or without a Drishti server behind it.

```bash
pip install -r requirements.txt     # in the sample's folder, into the Python of your choice
python run.py                       # http://127.0.0.1:8765/ ; sign-in and examples: see its README
```

Full guide: [drishti-genui-sample](https://github.com/drishti-platform/drishti-genui-sample).

**Modules.** The framework ships four stock modules (reference data, market data, external data, news and events). More come from
the [module catalogue](https://github.com/drishti-platform/drishti-modules), whose `catalogue.yaml` lists every module with its
domain and what is built. A module is added to and removed from a running server with one command or one click, a role is granted or
denied it in one place, and each person chooses which of their modules are in their own Drishti.

## The framework repository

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

## Principles

- **Lean and streamlined:** one implementation of each job, one grammar for every expression, one storage API, one set of screen
  libraries.
- **Accuracy first:** every risk number is computed on the server and proven by goldens on every change.
- **Standards, not workarounds:** data stays 100% Delta and Iceberg compliant, read and written through the official libraries.
- **Plain to run:** Java 21 and Python only, on Windows, Linux and macOS; nothing to install from a CDN, no native executables.

## Quick start (Windows; Linux and macOS: `python3.13` and `/`)

Download two files from the newest [release](https://github.com/drishti-platform/drishti-platform/releases): the source zip and the
wheel pack for your computer. Unzip the source into `drishti-platform\` and the wheels into `%USERPROFILE%\drishti-wheels\`, then:

```
cd drishti-platform
py -3.13 build_all.py --skip-tests                                   # every repository of the release, in order
cd drishti\drishti-console
py -3.13 -m pip install --no-index --find-links "%USERPROFILE%\drishti-wheels" -r requirements.txt
py -3.13 -m pip install --no-index --find-links "%USERPROFILE%\drishti-wheels" -r ..\config\compute\locks\python.lock
cd ..
py -3.13 tools\drishti.py setup                                      # checks only; ends "Drishti is ready."
py -3.13 tools\drishti.py lake demo --engine java                    # the demo lakes, once
py -3.13 tools\drishti.py start all --demo                           # server and console
py -3.13 tools\drishti.py doctor --acceptance                        # the framework's stock acceptance check; an application adds its own
```

Open `http://localhost:17480` (sign in `drishti-dev-admin` / `drishti-dev-admin123`). Drishti never creates a Python environment and
never installs packages: the two pip lines are yours, into the Python you choose (use one just for Drishti if other work shares it).
The same steps in IntelliJ IDEA and PyCharm, with what you should see at each step: `START_HERE_*.pdf` and [IDE_GUIDE.md](IDE_GUIDE.md).
Running Drishti for real users (Linux): `drishti/docs/guides/OPERATIONS_GUIDE.md`, section "Production deployment (Linux)".

## IDE launchers

Every launcher sits in a visible `run-configs/` folder, in a group named **IDE-part-purpose**:

| Group | Where | What |
|---|---|---|
| **IntelliJ-platform-build** | `drishti-platform` (IntelliJ IDEA) | `platform-clean-install`: the same build as `build_all.py` |
| **IntelliJ-drishti-build / -run / -test** | `drishti` (IntelliJ IDEA) | build Drishti, run the server (demo, QA, samples), tests |
| **PyCharm-console-setup / -data / -run / -check** | `drishti/drishti-console` (PyCharm) | setup, demo lakes and loading, the console, acceptance |
| **IntelliJ- / PyCharm-tools, -rachana, -lake, -elements-...** | each product's folder | that product's build, run, test, check, install |

From a terminal, `py -3.13 tools\drishti.py launchers --list` shows Drishti's launchers with their exact commands and
`launchers --run "<name>"` runs one.

## Clone, build, bundle

```
python clone_all.py --release latest        # every repository at the tags of a release (--develop for develop)
python clone_all.py --mirror                # the whole GitHub organisation (platform.yaml mirror:) on main, side by side
python build_all.py --skip-tests            # every repository of the release, in order
python make_bundle.py --release latest      # the source zip of the release
```

An application: `python clone_all.py --application drishti.genomics` clones the framework release it runs on and the application's repository at its tag;
`python make_bundle.py --application drishti.genomics` makes its source zip (the repositories it pins itself included). Without `--application` a script takes a release, and the release is the framework with its products.

## Install order and layout

Tools, Rachana, Lake, Math, the API, Drishti AI, the platform engines, then Drishti: each installs its jars into the Maven repository
(`~/.m2`) and the next one finds them there. Rūpaka, Banking and Genomics are built with their own `tools/app.py`. All repositories sit
side by side in one parent folder:

```
~/IdeaProjects/drishti-platform/            (Windows: C:\Users\<you>\IdeaProjects\drishti-platform\)
    pom.xml  build_all.py  run-configs/  START_HERE_*.pdf  IDE_GUIDE.md
    drishti-tools/  drishti-rachana/  drishti-lake/  drishti-elements/  drishti-math/  drishti-api/  drishti-ai/  drishti-platform-engines/  drishti/
    (beside them, not built here: drishti-rupaka/  drishti-risk/  drishti-genui-sample/  drishti-banking/  drishti-genomics/  drishti-modules/)
```

## Test kit (quick.py and the guards)

`quick.py` reads each repository's `tools/gates.yaml` (generators with their `--check` line, and the commit, merge and batch lists) and runs the tier-0 checks:

| Command | What it does |
|---|---|
| `python3 quick.py commit` | before every commit, under 60 s, no JVM and no server: the generators' `--check` lines, the four guards below, the licence header, a parse of changed Python, `pytest --collect-only` of changed tests, `node --check` of changed JavaScript, then the `commit` entries whose paths changed |
| `python3 quick.py doctor` | refuses, with the reason, a lane that would write the owner's settings folder or `~/.m2`, uses `/tmp` for work, or holds a jar that is not the batch's |
| `python3 quick.py list TIER` | prints the entries of `generators`, `commit`, `merge` or `batch` |
| `python3 drill/drill_ready.py --src <folder with one checkout per repository> --out <log folder>` | the pre-drill check, about 15 minutes: the generated documents and PDFs current, documents' commands and links, the pins and `-dev` labels, Sutra levels, the vendored trees and pack hashes, the Spring context boot and the guard tests ([drill/DRILL_READY.md](drill/DRILL_READY.md)) |
| `python3 quick.py batch --build` / `--run` | `--build` makes the read-only batch set (`i11-batch/B<nn>`); `--run` starts, detached, every repository's `batch` entries on that set (one log per entry and `summary.tsv` in `i11-batch/logs/<set>-<time>`, one tier 2 measure each; an entry whose needs are unmet is a failure) |
| `python3 quick.py skips LOG...` | compares the skips of a `pytest -rs` log or JUnit file with the repository's `tools/skips-known.txt`; an unknown skip, or a skip for a missing file, pack or checkout, exits 1 |
| `python3 quick.py metric --tier 0..3` | appends one measure line (3 = the release chain) |
| `drill/chain.sh --release <name> [--keep-going] [--resume] [--from LEG] [--to LEG] [--dry]` | the release drill chain: the legs in `drill/legs/`, the environment in `drill/drill.env` (site values in the file `DRILL_SITE_ENV` names), one journal line per leg, tier 3 measures |

The guards (`guards/`, each a script that reads files only and takes `--parent DIR` and `--ref origin/<branch>` to read the clones at a git ref with no checkout):
`sutra_levels.py` (a Sutra that uses a fragment written for a higher level, RCH-2008), `pins.py` (one table, `pins.yaml`, of every pin site; `--release` refuses `-dev`
labels), `vendor_refs.py` (a path under the vendored Elements pack that no longer exists) and `pack_sha.py` (the vendored copies of a pack agree). Tests: `tests/test_guards.py`.

## The scripts in this repository

Standard library only (Python 3.10 or later runs them); no bash, no `.exe`.

| Script | Does |
|---|---|
| `clone_all.py --release <name>` (or `--application <id>`) | clones or updates every repository at that release's tags (`--develop` for the develop branches, `--develop --branch i10/develop` for another branch; `--application`: the framework release and the application's repository), places `pom.xml`, `run-configs/`, the guides |
| `build_all.py [--release <name> \| --develop] [--skip-tests] [--repo-local]` | builds and installs in order (from an unzipped source zip with no option); on Windows trusts the Windows certificate store; Maven gets a space-free temporary folder |
| `make_bundle.py --release <name>` (or `--application <id>`) | the source zip: every repository at its tag (`--application`: the application, its framework release and its own pins), the top files and checksums (no `.git`, no IDE folders) |
| `make_wheels.py --release <name> --target <os>` | the offline wheel pack: every wheel the console and the server's Python work need on that system, Python 3.13 |
| `make_start_here.py [--check]` | writes the three START_HERE pages from one template (the PDFs are made from them with Drishti's `tools/docs/md_to_pdf.py`) |
| `make_compatibility.py [--check]` | writes the version table of COMPATIBILITY.md and the current-release block above from `platform.yaml`; a test holds them to it |

`pom.xml` is the same build for Maven and IntelliJ (`mvn -DskipTests` in the parent folder). Tests: `python3 -m pytest tests`.
VS Code: open `drishti-platform.code-workspace`.

The version table of every release, with the rules for combining versions, is in [COMPATIBILITY.md](COMPATIBILITY.md).

## Links

Organisation: https://github.com/drishti-platform. Versions that go together: [COMPATIBILITY.md](COMPATIBILITY.md). Licence:
[LICENSE](LICENSE); proprietary, all rights reserved.
