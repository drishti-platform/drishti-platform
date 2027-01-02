# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# epic|type|summary|detail|target
A='''LAKE|Story|A whole lake on plain files|format: files is refused today|Later
AUD|Bug|Audit events recorded while the server stops can be missing|Stop order of the scheduler, connectors and audit store|Later
MSDK|Story|The SDK carries Drishti Risk|Banking builds without a separate Risk install|Later
ENT|Story|Access rules for market risk evaluated in one place|Node limits applied inside the market-risk engine; another desk's node answers as an unknown node|S14
OPS|Bug|A lake whose format differs from its tables answers empty|Health, doctor and start-up should say it loudly|Later
OPS|Story|Data quality checks that warn or hold a load|Quality engine; a bad load never reaches the figures|S14
ALERT|Story|One lifecycle for every data issue|Open, owned, resolved; chips on the affected figures|S14
AI|Story|Verified questions|Trusted answers for Ask|Later
EXPL|Story|Explain expected shortfall per measure|ES card actions of its own|Later
EL-SHELL|Story|Stable contract for host applications|Data, events, theme, identity, actions and storage|Later
EL-DOC|Story|Review of Elements against leading libraries|Licence, install path, upgrade promise, security reports|Later
EL-DOC|Story|Accessibility report with every Elements release||S14
RA-STUD|Story|Plain-words difference between two Sutras|For reviews and AI edits|Later
RA-STUD|Story|Impact check when a column is renamed|List every Sutra that breaks and offer the fix|Later
EL-CHART|Story|Notes on a figure or chart point|Author and date, carried into exports|Later
EL-GRID|Story|Compare view of two dates or two books|Changes highlighted in a grid or chart|Later
OPS|Story|Reconcile two sources with tolerances|Keyed compare; breaks become issues|Later
EXPL|Story|Explain the difference between two results|As-of compare and causes|Later
DELTA|Story|Safe concurrent Delta writes on S3|Steps E1 to E6: no lost or half-visible commit|Later
NET|Story|Risk measures on their own servers|VaR, FRTB and stress placed on different nodes behind one console|S16
NET|Task|Three-node disjoint placement proof|VaR, FRTB and genomics each on one node, with failover|S17
MODEL|Story|One searchable data catalogue with tags|Tags can later drive masks|Later
VAR|Story|Smoothed rank rule for VaR|Optional; the official figure stays as it is|Later
PENG|Story|"What changed since" says why|Connect the changes engine to Home|Later
JAVA|Task|Spring Boot 4.2 trial with Jackson 2 kept|One day: compile, start and one browser lane; the move follows only if it is small enough|S17
JAVA|Task|Jackson 3||Later
QA|Task|JUnit 6 in the framework and applications||S18 or later
CDB|Task|DuckDB 2|Two blockers known: last-digit drift in sums, lambda syntax|S18 or later
MODEL|Story|Time-series operators|As-of join, buckets, fill, lag, rolling|S18 or later
REG|Story|Identity map across sources|For search, links and joins|S18 or later
MSDK|Story|Modules and engines written in Rust|A native library called inside the server for a few hot paths|Later
MATH|Story|Native kernels behind one seam|Rust kernels with a Java reference, including a Parquet decoder|Later
DEPLOY|Story|AWS deployment kit|Images, entry point, CDK construct, partner checklist|S18 or later
DEPLOY|Story|Container images for every part||S18 or later
NET|Story|Install a module on a running cluster without downtime||S18 or later
OPS|Story|Alarms and recovery under failure|Node loss, restart, full disk|S18 or later
SEC|Story|Secrets management||S18 or later
ENT|Story|Entitlements per command|Access per mnemonic, roles and row rules end to end|S18 or later
SEC|Task|Security test campaign||S18 or later
CALC|Task|Review of Python worker isolation||S18 or later
THEME|Story|French and other languages|A language toggle per person; English and French first|Later
AUTH|Story|Administration data on PostgreSQL|Users, roles, audit and saved views; copy tool and backup guide|Later
ADMIN|Story|Admin screens generated from the contract registry, first wave|12 to 15 of the screens, the simplest first; the rest later|S17
MOD|Story|Product modules in module format 2|The seven product modules converted; each fact once, a pack is a folder|S17
MCAT|Story|Sample modules ship as their released packages|Not converted to module format 2; one samples download, labelled sample|S17
CLI|Story|Upgrade tools from the 2026 releases|settings migrate and product convert; no tool for old module sources|S17
DEPLOY|Task|Rolling upgrade proof|Proven at the first fix release|Later
THEME|Story|One menu|The classic menu option is dropped|S17
DEPLOY|Story|One example product folder||S17
SEC|Task|Browser containment run for generated code|The suite ships with Elements; its run against the product in Chromium, Chrome and Firefox|S17
EMB|Story|Drishti Events server, first version|One node: sign-in, topic rules, allowed origins, last value, short replay|S15
EMB|Story|FDC3 support|Pick an instrument in one application and others follow|Later
EMB|Story|Drishti Events across several nodes|Optional Kafka or Redis connector|Later
EL-DOC|Story|Kits for React, Angular, Vue, Jupyter, Office and Teams|React, Angular and Vue kits are planned for S14; the Jupyter, Office and Teams kits remain|Later
RA-STUD|Story|Cost shown before a screen runs||Later
RA-STUD|Story|Record and replay of a screen with its data|Masked data stays masked|Later
FRTB|Story|Full FRTB engine|Internal models: ES by liquidity horizon, P&L attribution, non-modellable factors|Later
CCR|Story|Supplied exposure against limits|Aggregation and reporting only; no exposure calculation|Later
ICE|Story|Publish tables to AWS Glue||Later
FLIGHT|Story|Data out to C#, R and Go||Later
CACHE|Story|Hot memory row on the health page|With a measure of how much is resident|Later
CACHE|Story|One snapshot per table for a whole piece of work|Read-versions scope|Later
CAPA|Story|Heap advice per VaR book size||Later
VARO|Bug|Intraday updates applied late after a restart|Intraday P&L is a preview today|Later
CONN|Bug|Connectors of a pack added for the first time need a restart||Later
CONN|Bug|Stopping a pack's connectors is slow|About three seconds each|Later
AUD|Story|Audit retention setting||Later
AUD|Task|Audit store ordering under load||Later
RU-PKG|Task|Ship the canvas scripts inside the Rūpaka package||Later
RU-REP|Story|Link from a trade id in a report to the terminal||Later
MSDK|Story|Module pages import Elements by name||Later
MSDK|Story|Ask any engine output from the command line||Later
EL-CORE|Story|Elements maths libraries (preview)|Statistics, linear algebra, numerics and finance helpers in the browser for previews, checked against the server maths with shared test vectors|S14
EL-DOC|Story|Elements docs site with versioned documents|Earlier versions with a picker and a banner, on the repository's own pages address|S14
EL-DOC|Story|Sign and verify commands for Elements zips|For your own builds; official releases are checked with SHA256SUMS.txt|S14
EL-DOC|Story|Typed framework kits for every Elements custom element|React, Vue, Angular and Svelte; marked stable in 5.0.0|S14
EL-GRID|Story|Header components and host menu items in the framework kits|A host's own header renderer and grid menu items from any framework|S14
EL-INP|Story|New value inputs|Number stepper, slider, masked text, tags, accordion and wizard; what-if controls use the shared slider and number input|S14
EL-CORE|Task|Elements 5.0.0: the grid's own option names|Earlier names work and warn until 6.0; the compatibility adapter is removed|S14
EL-CORE|Task|Elements proof on Chromium and Firefox|Right-to-left, high contrast, translated labels, phone width|S14
CALC|Story|One shared columnar reader for Python engines|Columns read from the files the host writes; SA-CVA converted as proof with the same figures|S14
CALC|Story|Python engines read hot data in place|One route to a hot date's file; several dates read in place|S14
RU-REP|Bug|A report card can stay empty after Reset|The answer of a superseded run is painted over the newer one (DRS-9083); reload or Retry|S14
VAR|Bug|First answer of a one-million-position VaR date can take more than 15 seconds|On a loaded machine; the figure is the same|Later
THEME|Story|Hindi language labels for Elements|Machine-prepared sample; further work is paused|Paused'''
# planned features since delivered: summary -> release. They keep the id they had as planned work.
DELIVERED={'Access rules for market risk evaluated in one place': 's14', 'Data quality checks that warn or hold a load': 's14', 'One lifecycle for every data issue': 's14', 'Accessibility report with every Elements release': 's14', 'Drishti Events server, first version': 's15', 'Elements maths libraries (preview)': 's14', 'Elements docs site with versioned documents': 's14', 'Sign and verify commands for Elements zips': 's14', 'Typed framework kits for every Elements custom element': 's14', 'Header components and host menu items in the framework kits': 's14', 'New value inputs': 's14', "Elements 5.0.0: the grid's own option names": 's14', 'Elements proof on Chromium and Firefox': 's14', 'One shared columnar reader for Python engines': 's14', 'Python engines read hot data in place': 's14', 'A report card can stay empty after Reset': 's14'}
