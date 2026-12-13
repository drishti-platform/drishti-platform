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

**The framework is the mothership; a field is a module on it.** The kernel, the console, the lake layer, the engine contract and the
screen language are the framework. Everything specific to a field (its data shapes, measures, screens and rules) is a module, and
a **domain application** is a framework plus the modules of one field, shipped as one distribution. **Banking risk is the first module,
never the definition of the platform**; trading systems, reference data, market data, external data, news and events and genomics are
modules too, and a new field is a new module, not a new product. Domain applications are released apart from the framework; this index
carries them, and `clone_all.py` and `make_bundle.py` take `--application <name>` for one (an application is a framework release plus its
own repository's tag). `build_all.py` takes a release or an unzipped bundle.

**Visual analytics and GenUI from the same parts.** Screens are written in **Rachana**'s Sutra language (language level 1.5 in this
release) and painted by **Elements**, plain JavaScript libraries for a grid with a pivot, charts, maps, forms and live tables. An AI
assistant can write a Sutra through MCP tools, Rachana checks and compiles it, Elements draws it, with no generated code to trust. The
same parts work outside Drishti: Rachana and Elements in your own Flask or FastAPI application (the GenUI sample shows one), Lake as a
Delta and Iceberg library in Java or Python, Tools as shared Java utilities, Engine as the contract any compute engine implements.

## Drishti GenUI

**Ask in plain words; get a live, checked dashboard.** [Drishti GenUI](https://github.com/drishti-platform/drishti-genui-sample) (version **1.2.1**) is
the platform's sample application for generative UI. You type a risk or banking question, an agent assembles a **Sutra** (a Rachana screen
description) from governed data with MCP tools, Rachana checks it, and the page paints a working dashboard: charts, tables, filters, drills,
written explanations. The page computes nothing; every figure is answered by the server, and rows never pass through the agent. Its data is synthetic.

- **The agent.** A mock agent that needs no model or network, or a live model (Anthropic, OpenAI, or any OpenAI-compatible server such as Ollama).
  The MCP tools are built in, or remote on an external server such as sajhamcpserver.
- **Ticking live tables** from a seeded generator: blotter, FX and rates prices, P&L by desk, limit alerts, order book.
- **A compiled-Sutra cache and a fast V8 check**: one warm V8 engine shared by the app, and checked Sutras reused.
- **The activity sidebar**: every step of the agent (tool calls, repairs, the final line) streams as it happens.
- **Entity links into Drishti**: a trade, counterparty or book opens in Drishti, with sign-in to Drishti by personal API token, real Drishti data
  through the Data Protocol, and a per-kind link target. Without Drishti, the sample uses its own pages and says so.
- **Rachana and Elements in your own FastAPI app**: the sample is a worked example of embedding both.

```bash
pip install -r requirements.txt     # into the Python of your choice (FastAPI, uvicorn, PyYAML, jsonschema, Jinja2)
python run.py                       # http://127.0.0.1:8765/
# open it, sign in with the demo user admin / admin123 (change it in config.yaml), click an example
```

Repository and full guide: [drishti-genui-sample](https://github.com/drishti-platform/drishti-genui-sample).

## Sample uses

**Banking risk (the first module).** Trades and positions arrive from the trading systems a bank already runs (Endur, Calypso, Murex and others, each
through its own source module) into one lake. Drishti computes VaR and expected shortfall by historical simulation for any scope, from
the whole bank down to an ad-hoc set of trades, plus exposure and a pre-deal check of a trade against its limits. Every figure opens to
its contributors, its scenarios and how it was calculated, and a playground lets a user rebuild it step by step in a spreadsheet.

**Genomics.** An application built with the Module SDK alone, in its own repository, and run with no finance at all, which shows the platform carries no
domain of its own. It reads VCF files into variants, samples, genes and cohorts, and its screens include a GWAS Manhattan plot, gene
lollipops, an oncoprint across a cohort and a protein-engineering workbench, all written as Sutras on Elements. Its data is synthetic.

**Drishti GenUI (sample application).** A standalone FastAPI application that turns a plain-words question into a live dashboard on Rachana and
Elements, with or without a Drishti server behind it (section above).

Other modules work the same way: market data, trading systems, and economic and public-sector data from sources such as the World Bank and FRED.

The platform is **eleven repositories, each useful on its own**, released separately, with the applications beside them (Banking, Genomics): the framework and
four products are built in one order, and the rest (Drishti Risk, the platform engines, the GenUI sample, the applications) are built and released on their own.
This repository is their index: what each one is, which versions go together, and the
scripts that fetch and build them all. No product code lives here.

| Repository | Release | What it is |
|---|---|---|
| [drishti](https://github.com/drishti-platform/drishti) | **2.9.11.i10a** (`v2.9.11.i_10a`) | the domain-free server, console and stock modules |
| [drishti-rachana](https://github.com/drishti-platform/drishti-rachana) | **1.7.0** | the Sutra language (level 1.6), compiler, ten fragment libraries, Data Protocol, Studio |
| [drishti-elements](https://github.com/drishti-platform/drishti-elements) | **3.8.1** | the JavaScript libraries and the painter |
| [drishti-lake](https://github.com/drishti-platform/drishti-lake) | **0.9.5** | one storage API over Delta, Iceberg, files and memory |
| [drishti-tools](https://github.com/drishti-platform/drishti-tools) | **1.2.0** (`v1.2.0`) | shared Java utilities |
| [drishti-api](https://github.com/drishti-platform/drishti-api) | **0.9.0** (`v0.9.0`) | the extension API: module API (`plugin-api`), `plugin-kit`, `analytics-api`, engine API, kit and reference host, Python SDK (replaces drishti-engine) |
| [drishti-ai](https://github.com/drishti-platform/drishti-ai) | **0.9.0** (`v0.9.0`) | Drishti AI: providers, guards, MCP client and tool packs; the exec jar carries it, the AI features stay off until configured |
| [drishti-rupaka](https://github.com/drishti-platform/drishti-rupaka) | **0.9.0** (`v0.9.0`) | Rūpaka: BI and GenBI, the module `rupaka` (an application folder beside the framework; Banking requires it) |
| [drishti-risk](https://github.com/drishti-platform/drishti-risk) | **0.2.5** | market and counterparty risk engines (Banking's pin) |
| [drishti-platform-engines](https://github.com/drishti-platform/drishti-platform-engines) | **0.2.0** | the platform engines (capacity, indicators, query, Python, analytics, genomics workbench) |
| [drishti-genui-sample](https://github.com/drishti-platform/drishti-genui-sample) (Drishti GenUI, sample application) | **1.2.2** (`v1.2.2`) | the GenUI sample application: a standalone FastAPI app on Rachana and Elements |

The Rachana fragment libraries (core, finance, market-risk, credit-risk, liquidity, treasury, regulatory, genomics, ops and ai, ten in all) are part of the Rachana 1.7.0
release; the repository [drishti-rachana-libraries](https://github.com/drishti-platform/drishti-rachana-libraries) is where they are developed.

## How the platform is organised

Three kinds of repository make up the platform: the **framework**, the **products** and the **applications**. The framework never
names an application, and an application is always built against the framework.

**The GitHub organisation** (`github.com/drishti-platform`)

```
drishti-platform                   the index: versions, scripts and guides (this repository)
.github                            the organisation profile
drishti                            FRAMEWORK: the mothership, domain-free
PRODUCTS (each its own release)
├── drishti-tools                  shared, domain-free Java utilities
├── drishti-lake                   one storage API over Delta, Iceberg, files and memory
├── drishti-rachana                the Sutra screen language, its compiler and Studio
├── drishti-rachana-libraries      the Rachana fragment libraries, developed apart
├── drishti-elements               plain JavaScript libraries for grids, charts, maps and forms
├── drishti-api                    the extension API (module API, engine API and kit, Python SDK)
├── drishti-ai                     Drishti AI: providers, guards, MCP client
├── drishti-platform-engines       the platform engines (the repository was drishti-engines until i10)
└── drishti-risk                   market and counterparty risk engines
APPLICATIONS (built, installed and run separately)
├── drishti-rupaka                 Rūpaka: BI and GenBI as the module `rupaka` (Banking requires it)
├── drishti-banking                banking risk and trading-system modules
├── drishti-genomics               genomics: VCF variants, cohorts and lab workbench screens
└── drishti-genui-sample           Drishti GenUI: a standalone FastAPI sample on Rachana and Elements
```

**The framework repository `drishti`**

```
drishti/
├── kernel/                        the framework core
│   ├── drishti-api                the plugin SPI and data model
│   ├── drishti-kernel-api         the kernel API that a module compiles against
│   ├── drishti-server             the server application (Spring Boot)
│   ├── drishti-engine             the view pipeline, caches and live hub
│   ├── drishti-engine-host        loads and runs the engine JARs
│   ├── drishti-module-runtime     loads .dmod modules and checks them
│   ├── drishti-packs              domain packs: Sutras, vocabulary, links, roles, samples
│   ├── drishti-registry           the access registry: licence, module, lens and permission
│   ├── drishti-identity           users, roles, sign-in, preferences and audit
│   ├── drishti-common             errors, JSON, config and the live-data cache
│   └── drishti-ai                 the LLM provider layer
├── compute/
│   ├── drishti-bicompute          the pivot engine (plain Java)
│   ├── drishti-tables             the table layer: virtual tables and models
│   ├── drishti-compute            compute next to the data, out of process
│   ├── drishti-inference          shape analysis and layout inference
│   └── drishti-rachana            the Sutra layout grammar and Rachana-EL
├── modules/                       stock modules only
│   ├── reference_data
│   ├── market_data
│   ├── external_data
│   └── news_and_events
├── drishti-console/               the web console (Python)
├── drishti-sdk/                   the module SDK: archetype and parent pom
├── config/                        settings and their examples
├── data/                          test and demo data
├── docs/                          architecture, guides and admin documents
├── tools/                         the operator CLI (drishti.py) and tooling
├── testing/                       integration, benchmark and test-kit modules
├── deploy/                        Docker, AWS, systemd, Prometheus and Grafana files
├── packaging/                     the distribution build
└── run-configs/                   IntelliJ launchers
```

**An application repository, with banking as the example** (`drishti-banking`; genomics and the GenUI sample follow the same idea)

```
drishti-banking/
├── modules/                       banking and trading-systems
├── console-plugin/                the banking screens for the console
├── config/                        the application's settings
├── distribution/                  the distribution descriptors (banking, risk)
├── testdata/                      the application's test data
├── tests/                         the application's tests
├── tools/                         app.py (the application CLI) and drill.py (the drill)
├── docs/                          Deployment, QA, IDE and Upgrade guides
├── run-configs/                   IntelliJ launchers
└── drishti-banking.code-workspace VS Code workspace
```

Four rules hold for every repository:

- **The framework never names an application.** Nothing in `drishti` refers to banking, genomics or any other application by name.
- **Applications build against the framework SDK, pinned exactly.**
- **Banking and Genomics never share an install.** Each gets its own server, console, data and settings folder.
- **Every location comes from config or an environment variable.** No path is written into code.


<!-- platform:current:begin (generated by make_compatibility.py from platform.yaml: edit that file) -->
**Current release: i10a** (2026-12-11). Versions that go together:

| Product | Version | Tag |
|---|---|---|
| [drishti-tools](https://github.com/drishti-platform/drishti-tools) | 1.2.0 | `v1.2.0` |
| [drishti-rachana](https://github.com/drishti-platform/drishti-rachana) | 1.7.0 | `v1.7.0` |
| [drishti-lake](https://github.com/drishti-platform/drishti-lake) | 0.9.5 | `v0.9.5` |
| [drishti-elements](https://github.com/drishti-platform/drishti-elements) | 3.8.1 | `v3.8.1` |
| [drishti-api](https://github.com/drishti-platform/drishti-api) | 0.9.0 | `v0.9.0` |
| [drishti-ai](https://github.com/drishti-platform/drishti-ai) | 0.9.0 | `v0.9.0` |
| [drishti-platform-engines](https://github.com/drishti-platform/drishti-platform-engines) | 0.2.0 | `v0.2.0` |
| [drishti](https://github.com/drishti-platform/drishti) | 2.9.11.i_10a | `v2.9.11.i_10a` |
| [drishti-genui-sample](https://github.com/drishti-platform/drishti-genui-sample) | 1.2.2 | `v1.2.2` |
<!-- platform:current:end -->

Every earlier release, and the rules for combining versions: [COMPATIBILITY.md](COMPATIBILITY.md). The machine-readable source of both
is [platform.yaml](platform.yaml).

> **Getting the code.** GitHub's green **Code → Download ZIP** on this page gives **only this index** (the scripts and this
> README), not the products. For **everything in one download**, open **[Releases](https://github.com/drishti-platform/drishti-platform/releases)**
> and download **`drishti-platform-<release>-source.zip`**: every product's source at its release tag, the platform `pom.xml` and its IntelliJ launchers (`run-configs/`), Drishti's pinned Lake Python wheel already in `drishti/lib/wheels/`, `build_all.py` and checksums.
> Then follow **`START_HERE_WINDOWS.pdf`** (or `_LINUX`, `_MACOS`) at the top of the zip. With git installed you can instead run
> `python clone_all.py --release <release>` from this index.

## Prebuilt applications and modules

**Applications** are complete distributions built on the framework; **modules** are the content they are made of. Both are listed here from their repositories.

**Applications**

| Application | Repo | Capabilities | State |
|---|---|---|---|
| Drishti Banking | [drishti-banking](https://github.com/drishti-platform/drishti-banking) | Market risk (VaR, expected shortfall, FRTB SA, SIMM), counterparty exposure, trading-system source modules (Endur, Calypso, Murex, WSS, SwapOne, ICI) and the console plugin; two modules on one framework. | released 1.0.0 (framework i9f; Drishti Risk 0.2.4 is its own pin) |
| Drishti Genomics | [drishti-genomics](https://github.com/drishti-platform/drishti-genomics) | Variants, genes, samples and cohorts, a cohort showcase and a protein-engineering workbench; synthetic sample data; never mixed with Banking in one install. | released 0.1.0 (framework tag and application tag: COMPATIBILITY.md) |
| Drishti GenUI | [drishti-genui-sample](https://github.com/drishti-platform/drishti-genui-sample) | Turns a plain-words question into a live Rachana and Elements dashboard through an agent and MCP tools; runs with no Drishti server, or links into one. | released 1.2.1 |
| Drishti Shell (planned) | none yet | An empty composable application: an administrator installs modules from a catalogue release into the running server, and each user activates the modules they are entitled to. | planned |

**Modules** (from the `catalogue.yaml` of [drishti-modules](https://github.com/drishti-platform/drishti-modules); the framework's four stock modules are listed with it)

| Module | Domain | Capabilities | State |
|---|---|---|---|
| `geography` | cross-domain | Countries, admin-1 regions, cities, postal areas, time zones: the join keys of every map | built |
| `energy-markets` | energy | Power and gas prices, load, generation mix, storage, outages | built |
| `it-operations` | operations | Services, hosts, incidents, changes, service levels, cloud cost, capacity of a Drishti install | code-written |
| `retail-sales` | retail | Sales, baskets, stores, products, promotions, stock; like-for-like | code-written |
| `reference-data` | foundation | Parties and organisation; GLEIF legal entities | stock (moves to drishti-modules after i9f) |
| `market-data` | foundation | Curves, surfaces, FX, equities, credit, inflation, commodities, fixings, bonds | stock (moves to drishti-modules after i9f) |
| `economics` | foundation | Economies, forecasts, development, national statistics, central banks; World lens | planned |
| `listed-companies` | foundation | US listed companies, filings, facts, funds and ETFs; Markets lens | planned |
| `news-and-events` | foundation | Official press releases, news, GDELT world events | stock (moves to drishti-modules after i9f) |
| `trades` | finance | The one trade kind and the live trade blotter | planned |
| `source-endur` | finance | Endur export mapped onto the trade kind | planned |
| `source-calypso` | finance | Calypso export mapped onto the trade kind | planned |
| `source-murex` | finance | Murex export mapped onto the trade kind | planned |
| `source-wss` | finance | WSS export mapped onto the trade kind | planned |
| `source-swapone` | finance | SwapOne export mapped onto the trade kind | planned |
| `source-ici` | finance | ICI export mapped onto the trade kind | planned |
| `climate-and-emissions` | climate | Emissions by country and sector, hazard zones | code-written |
| `identifiers` | cross-domain | Cross-references as supplied data | planned |
| `data-quality-rules` | cross-domain | Ready check sets per kind family | planned |
| `reconciliation` | cross-domain | Ready comparisons and the break board | planned |
| `limits` | cross-domain | A limit on any measure at any scope | planned |
| `document-intelligence` | cross-domain | Documents as data | planned |
| `treasury-liquidity` | finance | Cash positions, funding, liquidity ladder inputs as supplied | planned |
| `asset-management` | finance | Holdings, benchmarks, look-through, performance as supplied | planned |
| `insurance` | insurance | Policies, exposures, claims, loss triangles as aggregations of supplied claims, treaties; never actuarial modelling | documents |
| `cat-exposure` | insurance | Insured locations by peril zone | planned |
| `public-finance` | public-sector | Budgets, spending, debt, procurement awards | code-written |
| `public-health` | health | WHO/CDC-style public indicators, surveillance counts, vaccination coverage | documents |
| `clinical-trials` | health | Trial registry (ClinicalTrials.gov), sites, enrolment, arms | documents |
| `hospital-operations` | health | Admissions, beds, waiting times, theatres, staffing (synthetic data only; personal fields masked) | documents |
| `lab-operations` | health | Samples, assays, instruments, runs, QC | documents |
| `supply-chain` | logistics | Orders, shipments, inventory, suppliers, on-time-in-full | code-written |
| `workforce` | people | Headcount, organisation, absence (synthetic only until masks exist) | code-written |
| `watchlists` | compliance | Sanctions and watch lists, keyed matching only | planned |
| `compliance-controls` | compliance | Obligations, controls, tests, findings, evidence | planned |
| `external-data` | foundation | Public economic, public-sector and listed-company data; the catalogue splits it into economics and listed-companies | stock (moves to drishti-modules after i9f) |

A module is added to and removed from a running single server with one command or one click (module ids use underscores, `market_data`), a role is granted or denied it in one place, and each person chooses which of their modules are in their own Drishti. A built module has a README, a GUIDE, a DATA_GUIDE and a commands list; planned and documents-only modules are not built yet, and their state says so.

## The products

<table>
<tr>
<td width="200" align="center"><img src="brand/drishti_logo-on-light.svg" alt="Drishti framework mark" width="110"></td>
<td><b><a href="https://github.com/drishti-platform/drishti">Drishti</a></b>: <b>any data, any domain, one grammar.</b> The server, the
console and the domain modules: connectors and lakes, the cluster, screens written as Sutras, the pivot and BI engines, roles, masks,
four eyes and an audit trail; domains such as banking risk (VaR, ES, exposure, the pre-deal check), markets, economics and genomics.</td>
</tr>
<tr>
<td align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/drishti_rachana-logo.svg"><img src="brand/drishti_rachana-logo-light.svg" alt="Drishti Rachana" width="170"></picture></td>
<td><b><a href="https://github.com/drishti-platform/drishti-rachana">Drishti Rachana</a></b>: <b>describe a screen, supply the data, get a fast,
professional UI.</b> <i>Screens become assembly, not writing.</i> The Sutra language, its compiler (Java, JavaScript, Python),
fragment libraries, live tables, the Data Protocol, a standalone server and Studio.</td>
</tr>
<tr>
<td align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/drishti_elements-logo-light.svg"><img src="brand/drishti_elements-logo.svg" alt="Drishti Elements" height="48"></picture></td>
<td><b><a href="https://github.com/drishti-platform/drishti-elements">Drishti Elements</a></b>: plain JavaScript libraries for data-heavy
screens: a grid with a pivot, charts and maps, inputs and forms, live updates and the painter that draws a Sutra. No framework, strict
CSP, vendored, never from a CDN.</td>
</tr>
<tr>
<td align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/drishti_lake-logo.svg"><img src="brand/drishti_lake-logo-light.svg" alt="Drishti Lake" width="170"></picture></td>
<td><b><a href="https://github.com/drishti-platform/drishti-lake">Drishti Lake</a></b>: <b>One lake. Every store.</b> Delta, Iceberg and plain files, loaded
and read as one lake. One storage API proven feature-identical across stores (local, memory, S3), one loader in Java and Python with
guards, <code>lake maintain</code>, data contracts, fully Databricks Delta compliant.</td>
</tr>
<tr>
<td align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/drishti_tools-logo.svg"><img src="brand/drishti_tools-logo-light.svg" alt="Drishti Tools" width="170"></picture></td>
<td><b><a href="https://github.com/drishti-platform/drishti-tools">Drishti Tools</a></b>: <b>Fix it once. Use it everywhere.</b> Shared, domain-free
Java utilities for the Drishti family. Settings, networking, concurrency, time, one xlsx writer, codecs, CSV, files, a test kit and a BOM, so every
product fixes a bug in one place.</td>
</tr>
<tr>
<td align="center"><b>Drishti Engine</b></td>
<td><b><a href="https://github.com/drishti-platform/drishti-engine">Drishti Engine</a></b>: <b>engines by contract, proven with a JDK only.</b> A small
JDK-only API an engine implements, a kit that proves an engine keeps it, and the delivery a host shares: one class loader per engine JAR,
discovery, and the compatibility rule in words. A host loads an engine from its lib folder; no engine is compiled into a host.</td>
</tr>
<tr>
<td align="center"><b>Drishti Risk</b></td>
<td><b><a href="https://github.com/drishti-platform/drishti-risk">Drishti Risk</a></b>: <b>market and counterparty risk as engines, one JAR for any host.</b>
Historical and parametric VaR, expected shortfall, backtesting, FRTB-SA, SIMM and exposure, each figure explained and with its formula
workbook. The Banking application pins it: its <code>market-risk</code> and <code>ccr</code> engine JARs are built from this repository and installed into the application's own <code>engines</code> folder.</td>
</tr>
</table>

## How they fit

```mermaid
flowchart LR
  T[Drishti Tools] --> R[Drishti Rachana]
  T --> L[Drishti Lake]
  T --> N[Drishti Engine]
  R --> N
  N --> K[Drishti Risk]
  L --> K
  E[Drishti Elements] -. vendored .-> R
  R --> D[Drishti]
  L --> D
  N --> D
  K -. engine JARs .-> B[Banking application]
  D -. framework SDK .-> B
  E -. vendored .-> D
```

Rachana, Lake and Engine build on Tools; Risk builds on Engine, Lake and Tools; Drishti builds on Rachana, Lake and Engine and vendors Elements' bundles
(Elements has no Java build). Drishti Risk is no longer part of the framework: the Banking application pins it, builds against the framework's SDK and installs
Risk's two engine JARs into its own folder.

**drishti-platform-engines** (the repository was `drishti-engines`; an older clone keeps that folder name and must be re-cloned under the new one) ships inside Drishti: its platform engine JARs go into Drishti's `lib/engines`,
built beside the checkout (`drishti.engines.home`) before Drishti; the genomics workbench engine is built by it too, and the Genomics application installs it. `build_all.py` builds it (and `drishti-ai`) between the API and Drishti. Rūpaka is built with its own `tools/app.py`, like an application. **drishti-genui-sample** is built and run on its own (`build_dir: -`, nothing to build here).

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
py -3.13 build_all.py --skip-tests                                   # tools, Rachana, Lake, Engine, Drishti, in order
cd drishti\drishti-console
py -3.13 -m pip install --no-index --find-links "%USERPROFILE%\drishti-wheels" -r requirements.txt
py -3.13 -m pip install --no-index --find-links "%USERPROFILE%\drishti-wheels" -r ..\config\compute\locks\python.lock
cd ..
py -3.13 tools\drishti.py setup                                      # checks only; ends "Drishti is ready."
py -3.13 tools\drishti.py lake demo --engine java                    # the demo lakes, once
py -3.13 tools\drishti.py start all --demo                           # server and console
py -3.13 tools\drishti.py doctor --acceptance                        # PASS: the framework's stock check; an application adds its own (Banking: VaR 167,372,692)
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
| **IntelliJ- / PyCharm-tools, -rachana, -lake, -elements-…** | each product's folder | that product's build, run, test, check, install |

From a terminal, `py -3.13 tools\drishti.py launchers --list` shows Drishti's launchers with their exact commands and
`launchers --run "<name>"` runs one.

## Clone, build, bundle

```
python clone_all.py --release latest        # every repository at the tags of a release (--develop for develop)
python clone_all.py --mirror                # the whole GitHub organisation (platform.yaml mirror:) on main, side by side
python build_all.py --skip-tests            # tools, Rachana, Lake, Engine, Drishti, in order
python make_bundle.py --release latest      # the source zip of the release
```

An application: `python clone_all.py --application drishti.genomics` clones the framework release it runs on and the application's repository at its tag;
`python make_bundle.py --application drishti.genomics` makes its source zip (the repositories it pins itself included). Without `--application` a script takes a release, and the release is the framework with its products.

## Install order and layout

Tools, then Rachana, then Lake, then the API, then Drishti AI, then the platform engines, then Drishti (an older release: Engine for the API, Risk too where it names a Risk tag): each installs its jars into the Maven repository (`~/.m2`) and the next one finds them
there. All repositories sit side by side in one parent folder:

```
~/IdeaProjects/drishti-platform/            (Windows: C:\Users\<you>\IdeaProjects\drishti-platform\)
    pom.xml  build_all.py  run-configs/  START_HERE_*.pdf  IDE_GUIDE.md
    drishti-tools/  drishti-rachana/  drishti-lake/  drishti-elements/  drishti-api/  drishti-ai/  drishti-platform-engines/  drishti/
    (beside them, not built here: drishti-rupaka/  drishti-risk/  drishti-genui-sample/  drishti-banking/  drishti-genomics/)
```

## Test kit (quick.py and the guards)

`quick.py` reads each repository's `tools/gates.yaml` (generators with their `--check` line, and the commit, merge and batch lists) and runs the tier-0 checks:

| Command | What it does |
|---|---|
| `python3 quick.py commit` | before every commit, under 60 s, no JVM and no server: the generators' `--check` lines, the four guards below, the licence header, a parse of changed Python, `pytest --collect-only` of changed tests, `node --check` of changed JavaScript, then the `commit` entries whose paths changed |
| `python3 quick.py doctor` | refuses, with the reason, a lane that would write the owner's settings folder or `~/.m2`, uses `/tmp` for work, or holds a jar that is not the batch's |
| `python3 quick.py list TIER` | prints the entries of `generators`, `commit`, `merge` or `batch` |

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
