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

**A platform for any domain.** Drishti connects to data where it lives (Delta and Iceberg lakes, files, databases, streams),
keeps it in one lake, aggregates it on demand for any scope and explains every figure: where it came from, how it was calculated
and why it moved. Screens, reports and dashboards are described in one grammar, not coded, and served to many users at once with
roles, masks, four eyes and an audit trail, on one machine or a cluster. Drishti never invents a number: it shows what its sources
supply and says exactly what is missing. Banking risk is the first application built on it, not its definition.

This repository is the **index** of the platform: which repositories there are, which versions go together, and the scripts that
fetch, build, bundle and release them. No product code lives here.

[What Drishti is](#what-drishti-is) · [Current release](#current-release) · [Get started](#get-started) ·
[The repositories](#the-repositories) · [Compatibility](#compatibility) · [Making a release](#making-a-release) ·
[What is in this repository](#what-is-in-this-repository) · [Licence](#licence)

## What Drishti is

**The framework is the mothership; a field is a module on it.** The server, the console, the lake layer and the screen language
are the framework. Everything that belongs to one field (its data shapes, measures, screens and rules) is a module. A **domain
application** is the framework plus the modules of one field.

- **Data.** One lake API over stores that behave the same (Delta, Iceberg, PostgreSQL, Aerospike, memory), a loader for JSON Lines
  and Parquet with an inbox, retention and undo, and a hot tier that keeps the newest dates of a table in mapped files (a reader
  never knows which tier answered).
- **Compute on the server.** Every figure is computed on the server. Engines are Java or Python; Python engines read their inputs
  through one SDK reader, and engines report data quality findings; packs declare Python functions that people, engines and other functions call as the person asking.
- **Screens.** Rachana's Sutra language, painted by Drishti Elements (plain JavaScript: grid and pivot, charts, maps, forms, live
  tables). Every followed visual of a page rides one live stream. An AI assistant can write a Sutra through MCP tools; Rachana
  checks it and Elements draws it, with no generated code to trust.
- **Maths.** Drishti Math for statistics, linear algebra, optimisation, simulation and frames; Drishti Quant (in Drishti Risk) for
  the finance formulas.
- **Operations.** Health, counters and an Admin page; roles, masks, four eyes and an audit trail; modules added to and removed from a
  running server with one command or one click.

What runs on it:

| Application or module | What it is |
|---|---|
| **Banking** | the first application: trades and positions from the bank's own trading systems (one source module each), VaR and expected shortfall by historical simulation for any scope, counterparty exposure and a pre-deal limit check; every figure opens to its contributors and scenarios |
| **Rūpaka** | BI and GenBI: reports and boards built on Rachana and Elements, the module `rupaka` |
| **Genomics** | an application built with the Module SDK alone, with no finance in it: variants, samples, genes and cohorts (synthetic data) |
| **Module catalogue** | modules for many domains (energy, insurance, health, retail, compliance, financial crime, treasury and more), each added to a running server as a `.dmod` |
| **Python modules** | modules written in Python alone, engines named in `module.yaml`, with no Java build and no JAR: SA-CVA, SA-CCR, large exposures and energy analytics ship this way |
| **Drishti GenUI** | a standalone FastAPI sample: a question becomes a governed, working dashboard; it runs with a mock agent that needs no model or network |

Four rules hold for every repository: the framework never names an application; applications build against the framework SDK,
pinned exactly; two applications never share an install (each has its own server, console, data and settings folder); every
location comes from configuration or an environment variable.

## Current release

<!-- platform:current:begin (generated by make_compatibility.py from platform.yaml: edit that file) -->
**Current release: s15** (2027-01-01). Versions that go together:

| Product | Version | Tag |
|---|---|---|
| [drishti-tools](https://github.com/drishti-platform/drishti-tools) | 1.3.1 | `v1.3.1` |
| [drishti-rachana](https://github.com/drishti-platform/drishti-rachana) | 1.12.0 | `v1.12.0` |
| [drishti-lake](https://github.com/drishti-platform/drishti-lake) | 0.11.3 | `v0.11.3` |
| [drishti-elements](https://github.com/drishti-platform/drishti-elements) | 5.1.0 | `v5.1.0` |
| [drishti-math](https://github.com/drishti-platform/drishti-math) | 0.4.0 | `v0.4.0` |
| [drishti-api](https://github.com/drishti-platform/drishti-api) | 1.3.0 | `v1.3.0` |
| [drishti-ai](https://github.com/drishti-platform/drishti-ai) | 0.10.3 | `v0.10.3` |
| [drishti-platform-engines](https://github.com/drishti-platform/drishti-platform-engines) | 0.7.1 | `v0.7.1` |
| [drishti-risk](https://github.com/drishti-platform/drishti-risk) | 0.7.1 | `v0.7.1` |
| [drishti-events](https://github.com/drishti-platform/drishti-events) | 0.1.0 | `v0.1.0` |
| [drishti](https://github.com/drishti-platform/drishti) | 2.9.11.i_15 | `v2.9.11.i_15` |
| [drishti-genui-sample](https://github.com/drishti-platform/drishti-genui-sample) | 1.7.0 | `v1.7.0` |
| [drishti-banking](https://github.com/drishti-platform/drishti-banking) | 1.8.0 | `v1.8.0` |
| [drishti-genomics](https://github.com/drishti-platform/drishti-genomics) | 0.2.3 | `v0.2.3` |
| [drishti-rupaka](https://github.com/drishti-platform/drishti-rupaka) | 0.15.0 | `v0.15.0` |
| [drishti-modules](https://github.com/drishti-platform/drishti-modules) | s15 | `s15` |
| [drishti-publication](https://github.com/drishti-platform/drishti-publication) | s15 | `s15` |

Everything in one place: the [s15 release page](https://github.com/drishti-platform/drishti-platform/releases/tag/s15) (every product, document and publication) and its [`drishti-everything-s15-source.zip`](https://github.com/drishti-platform/drishti-platform/releases/download/s15/drishti-everything-s15-source.zip) (one download: every repository above at these pins, with all documents).
<!-- platform:current:end -->

<!-- platform:releases:begin (generated by make_compatibility.py from platform.yaml: edit that file) -->
### Recent releases

| Release | Tools | Rachana | Lake | Elements | Math | API | AI | Platform engines | Risk | Drishti Events | Drishti | Banking | Genomics | Rūpaka | GenUI sample |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **[s15](https://github.com/drishti-platform/drishti-platform/releases/tag/s15)** (2027-01-01) | 1.3.1 | 1.12.0 | 0.11.3 | 5.1.0 | 0.4.0 | 1.3.0 | 0.10.3 | 0.7.1 | 0.7.1 | 0.1.0 | `v2.9.11.i_15` | 1.8.0 | 0.2.3 | 0.15.0 | 1.7.0 |
| [s14](https://github.com/drishti-platform/drishti-platform/releases/tag/s14) (2026-12-30) | 1.3.1 | 1.11.0 | 0.11.2 | 5.0.0 | 0.3.1 | 1.2.0 | 0.10.2 | 0.7.0 | 0.7.0 | — | `v2.9.11.i_14` | 1.7.0 | 0.2.2 | 0.14.0 | 1.6.0 |
| [s13](https://github.com/drishti-platform/drishti-platform/releases/tag/s13) (2026-12-29) | 1.3.0 | 1.10.1 | 0.11.1 | 4.2.1 | 0.3.0 | 1.1.0 | 0.10.1 | 0.6.0 | 0.6.0 | — | `v2.9.11.i_13` | 1.6.0 | 0.2.1 | 0.13.0 | 1.5.1 |
| [i12.1](https://github.com/drishti-platform/drishti-platform/releases/tag/i12.1) (2026-12-20) | 1.3.0 | 1.10.0 | 0.11.0 | 4.2.0 | 0.3.0 | 1.0.0 | 0.10.0 | 0.5.0 | 0.5.0 | — | `v2.9.11.i_12` | 1.5.1 | 0.2.0 | 0.12.0 | 1.5.0 |
| [i12](https://github.com/drishti-platform/drishti-platform/releases/tag/i12) (2026-12-20) | 1.3.0 | 1.10.0 | 0.11.0 | 4.2.0 | 0.3.0 | 1.0.0 | 0.10.0 | 0.5.0 | 0.5.0 | — | `v2.9.11.i_12` | 1.5.0 | 0.2.0 | 0.12.0 | 1.5.0 |
| [i11.3](https://github.com/drishti-platform/drishti-platform/releases/tag/i11.3) (2026-12-17) | 1.2.0 | 1.9.0 | 0.10.0 | 4.1.0 | 0.2.0 | 0.11.0 | 0.9.1 | 0.4.0 | 0.4.0 | — | `v2.9.11.i_11.3` | 1.4.0 | 0.1.4 | 0.11.0 | 1.4.0 |
| [i11.2](https://github.com/drishti-platform/drishti-platform/releases/tag/i11.2) (2026-12-16) | 1.2.0 | 1.9.0 | 0.10.0 | 4.1.0 | 0.2.0 | 0.11.0 | 0.9.1 | 0.4.0 | 0.3.0 | — | `v2.9.11.i_11.2` | 1.3.1 | 0.1.4 | 0.11.0 | 1.4.0 |
| [i11.1](https://github.com/drishti-platform/drishti-platform/releases/tag/i11.1) (2026-12-16) | 1.2.0 | 1.9.0 | 0.10.0 | 4.1.0 | 0.2.0 | 0.11.0 | 0.9.1 | 0.4.0 | 0.3.0 | — | `v2.9.11.i_11.1` | — | — | — | 1.4.0 |
<!-- platform:releases:end -->

## Get started

You need **JDK 25** and **Python 3.13** (the index scripts themselves need only Python 3.10 or later and git). Every repository
carries its own Maven wrapper: no Maven install, no bash and no `.exe`.

**From the release zip.** GitHub's green *Code, Download ZIP* button gives only this index. Download
`drishti-platform-<release>-source.zip` from the [release page](https://github.com/drishti-platform/drishti-platform/releases/latest)
instead (every product at its release tag, this index's scripts, the platform `pom.xml` and the IDE launchers), plus the wheel
pack for your operating system when the machine has no internet for pip. Then follow `START_HERE_WINDOWS.pdf`, `START_HERE_LINUX.pdf`
or `START_HERE_MACOS.pdf` at the top of the zip: every step, with what you should see.

**With git.**

```
python clone_all.py --mirror --parent <folder>                  # every repository of the organisation, on main (= the latest release), side by side
python clone_all.py --release latest --parent <folder>          # or: every repository at the tags of a release
python clone_all.py --application drishti.genomics              # or: one application and the framework release it runs on
python build_all.py --release latest --parent <folder> --skip-tests   # build and install in order (tests run unless --skip-tests)
```

`build_all.py` builds in the order of [platform.yaml](platform.yaml): Tools, Rachana, Lake, Math, the API, Drishti AI, the platform
engines, then Drishti. Elements has no Java build; Rūpaka, Banking and Genomics are built with their own `tools/app.py`.
`--repo-local` uses a dedicated Maven repository `<parent>/.m2-drishti`. The `pom.xml` here is the same build for Maven and
IntelliJ IDEA (`mvn -DskipTests` in the parent folder).

**Run it.** From the `drishti` folder, once the console's requirements are installed into the Python you choose (Drishti never
creates a Python environment and never installs packages itself):

```
python tools/drishti.py setup                   # checks only; ends "Drishti is ready."
python tools/drishti.py lake demo --engine java # the demo lakes, once
python tools/drishti.py start all --demo        # server and console, then open http://localhost:17480
python tools/drishti.py doctor --acceptance     # the stock acceptance check
```

IntelliJ IDEA, PyCharm and VS Code: [IDE_GUIDE.md](IDE_GUIDE.md) (every repository has a visible `run-configs/` folder; VS Code
opens `drishti-platform.code-workspace`). Running Drishti for real users: the framework's `docs/guides/OPERATIONS_GUIDE.md`,
section "Production deployment (Linux)". An application is installed on the framework by its own guide.

## The repositories

Each repository is useful on its own and released on its own; [platform.yaml](platform.yaml) lists them, and the versions that go
together are in the current release above.

| Repository | What it is |
|---|---|
| [drishti](https://github.com/drishti-platform/drishti) | the framework: the domain-free server and console, the stock modules, the guides |
| [drishti-rachana](https://github.com/drishti-platform/drishti-rachana) | the Sutra language, its compiler (Java, JavaScript, Python), fragment libraries, Data Protocol and Studio |
| [drishti-elements](https://github.com/drishti-platform/drishti-elements) | the JavaScript libraries (grid and pivot, charts, maps, inputs, live tables) and the painter |
| [drishti-lake](https://github.com/drishti-platform/drishti-lake) | one storage API over Delta, Iceberg, PostgreSQL, Aerospike and memory, with the loader and a parity kit; Java and Python |
| [drishti-tools](https://github.com/drishti-platform/drishti-tools) | shared, domain-free Java utilities |
| [drishti-math](https://github.com/drishti-platform/drishti-math) | maths, statistics, optimisation, simulation and frames over memory the host owns (Java, Arrow, optional native BLAS) |
| [drishti-api](https://github.com/drishti-platform/drishti-api) | how to extend Drishti: the module API, plug-in SPI, analytics API, Module SDK, engine API and kit, the Python SDK and the published HTTP surface |
| [drishti-ai](https://github.com/drishti-platform/drishti-ai) | model providers, guards and the MCP client; optional, off until configured |
| [drishti-platform-engines](https://github.com/drishti-platform/drishti-platform-engines) | the first-party engines the server loads (capacity, indicators, query, Python, analytics) |
| [drishti-risk](https://github.com/drishti-platform/drishti-risk) | market and counterparty risk engines and Drishti Quant (pinned by Banking) |
| [drishti-banking](https://github.com/drishti-platform/drishti-banking) | the Banking application |
| [drishti-rupaka](https://github.com/drishti-platform/drishti-rupaka) | Rūpaka: BI and GenBI |
| [drishti-genomics](https://github.com/drishti-platform/drishti-genomics) | the Genomics application |
| [drishti-modules](https://github.com/drishti-platform/drishti-modules) | the module catalogue, Python modules included |
| [drishti-genui-sample](https://github.com/drishti-platform/drishti-genui-sample) | Drishti GenUI: a standalone FastAPI sample |
| [drishti-publication](https://github.com/drishti-platform/drishti-publication) | decks, articles and posts; mirrored, never built |

`drishti-modules` and `drishti-publication` have no version of their own: a release tags their `main` with the release's name.
`drishti-engine` and `drishti-rachana-libraries` are archived; their contents live in `drishti-api` and `drishti-rachana`.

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
  D -. framework SDK .-> APP[Banking, Genomics, Rūpaka, catalogue modules]
  K -. engine JARs .-> APP
```

Rachana, Lake and the API build on Tools; Drishti Math needs nothing of the platform. Drishti builds on Rachana, Lake, Math and the
API, carries Drishti AI and the platform engines, and vendors the Elements bundles. Applications build against the framework SDK,
pinned exactly; Banking also pins Drishti Risk.

## Compatibility

[COMPATIBILITY.md](COMPATIBILITY.md) has every release with its versions, the applications and the framework each runs on, and the
rules for combining versions. Its tables and the current-release block above are generated from [platform.yaml](platform.yaml) by
`make_compatibility.py`, never typed. A product a release does not touch keeps its version in that release's row. What comes next:
[ROADMAP.md](ROADMAP.md).

## Making a release

For maintainers. Every release, sprint or patch, has **one** page on this repository's Releases (marked Latest) and **one**
`drishti-everything-<release>-source.zip` holding every live repository whole at the release's pins. The page is generated, never
typed. In order:

1. **Versions.** The release's row in `platform.yaml` (`status: pending`) names a ref for every live repository; the version flip of
   every product comes from one table (`drill/cut.py`).
2. **Plan.** `python -m release lists` and `python -m release plan` check every repository, commit, version and tag by reading,
   before any long run.
3. **Proof.** One release chain on exactly those commits (`drill/chain.sh`, one leg per area, after `drill/drill_ready.py` and
   `drill/preflight.py`); the clean room installs the zip on a new user home with no network and no copy of our jars
   (`drill/fresh_start.py`); the upgrade proof upgrades a running installation to the new tags. `python -m release rehearse` runs the
   whole release on throwaway clones first.
4. **Evidence.** The review gate reads the diff and the proof; `evidence_check.py` refuses any folder or zip that holds a process
   environment or a secret.
5. **Publish.** `python -m release publish` with every gate named: tags in dependency order, `main` of every product, the product
   pages, then this index's release page last. `python -m release after-publish` downloads every asset and checks it, then runs the
   clean room on the published zip.
6. **Close.** The row moves to `status: released`, `make_compatibility.py` regenerates the tables, and the commit is pushed.

How the drill kit works (gate 0 and the pre-push hook, leg keys and resume, evidence, the rolling proof, shards and heavy slots,
cut dates): [drill/README.md](drill/README.md).

The command set: [release/README.md](release/README.md). The checklist each release copies:
[docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md). The pre-release check: [drill/DRILL_READY.md](drill/DRILL_READY.md).

## What is in this repository

The scripts use the standard library only.

| Path | Does |
|---|---|
| `platform.yaml`, `pins.yaml` | the one home of the repositories, the release rows and every pin site |
| `clone_all.py` | clones or updates every repository: at a release's tags, on develop, as the whole organisation (`--mirror`) or for one application |
| `build_all.py` | builds and installs in order, from clones or from an unzipped source zip |
| `make_bundle.py`, `make_wheels.py` | the source zips (one release, one application, or `--everything`) and the offline wheel packs |
| `make_compatibility.py`, `make_start_here.py`, `make_release_page.py` | the generated documents: COMPATIBILITY.md and the block above, the START_HERE pages, the release page |
| `publish_release.py`, `check_release.py`, `check_packages.py` | publish a release (dry run unless `--execute`), check a published one (GET only), refuse a module package packed against another server jar |
| `release/` | the release command set (`python -m release`) |
| `drill/`, `quick.py`, `guards/` | the release chain and the clean room; the tier-0 checks run before every commit (`python quick.py commit`); read-only guards over every repository (pins, vendored files, Sutra levels, names not used) |
| `evidence_check.py` | refuses evidence that holds an environment or a secret |
| `pom.xml`, `run-configs/`, `parent-run-configs/`, `IDE_GUIDE.md`, `START_HERE_*` | the platform build and launchers for the parent folder, and the first pages of a source zip |
| `tools/jira/` | the traceability workbook in `docs/` |
| `tests/` | the index's own tests: `python -m pytest tests` |

## Licence

Proprietary, all rights reserved: see [LICENSE](LICENSE). Organisation: https://github.com/drishti-platform.
