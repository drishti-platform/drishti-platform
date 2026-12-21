# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# epic|type|summary|detail|target
A='''REL-E|Story|Nightly release rehearsal with a clean-room install|Every night: release dry run, after-publish check on the local zip, and a fresh start with an empty Maven folder|S13
REL-E|Story|Patch lane for small changes|Test by risk, publish, install only the changed product|S13
REL-E|Task|Release SA-CVA module 0.1.1 and the three module developer guides|Python, Java and Rust guides; verify their commands|S13
VARO|Story|Large VaR dates answer in under 15 seconds|Measure where the time goes, then fix the biggest cost; figures equal to the reference run|S13
VARO|Story|Single precision for P&L vectors|Half the bytes on disk and in memory; sums stay in double; a switch per site|S13
VARO|Story|VaR dates prepared in advance|A daily job builds the configured rolling dates (15 or 90); one added and one retired a day|S13
VARO|Bug|A large build outlives the person who asked|The build belongs to the server; later asks join it and see "being built"|S13
LIVE|Story|One live connection per person|Instead of one per chart; the 20-visual limit gone in practice|S13
MSDK|Story|Modules written entirely in Python|Engines declared in module.yaml; no JAR, Maven or JDK for the author; SA-CVA converted as proof|S13
MSDK|Bug|Generated "is loaded" acceptance check fails for catalogue modules|The generator writes a check that asks a route that does not exist|S13
EL-DATA|Bug|Live adapter never draws answers slower than one second|It asks again every second and cancels the question before|S13
BIREP|Bug|Drilling down a date fails when the chart is ordered by date|DRS-9020, for example the cashflow ladder report|S13
CHART|Bug|A masked name shows as a dash in a chart|Tables and exports show the mask|S13
CHART|Bug|A very small bar cannot be picked by a click|Bars thinner than a pixel|S13
BIREP|Bug|Inserting a library fragment needs language level 1.8|RCH-2008; reports are written at 1.7|S13
LAKE|Story|A whole lake on plain files|format: files is refused today|S13
AUD|Bug|Audit events recorded while the server stops can be missing|Stop order of the scheduler, connectors and audit store|S13
AP-EXT|Task|Reference comments for 16 public API members|Hand-over and hot-memory types|S13
DEPLOY|Bug|Module quickstart needs the Drishti folder set twice|The module build passes DRISHTI_HOME itself|S13
MSDK|Story|The SDK carries Drishti Risk|Banking builds without a separate Risk install|S13
VAR|Story|One rule for unusable rows in VaR|Left out, counted, named and shown on both routes, in exports and official records|S13
ENT|Story|Access rules for market risk evaluated in one place|One rule set for every risk engine|S13
VAR|Story|VaR data checks run for the whole date|Codes RSK-3171 to 3177|S13
QA|Task|One access test grid|Role by route by way out, for every module with its own limits|S13
OPS|Bug|A lake whose format differs from its tables answers empty|Health, doctor and start-up should say it loudly|S13
ENG|Story|Production profile tool for engine pins and certificates|Writes pins, copies certificates; a loud start-up message when an engine is blocked|S13
QA|Task|Steady browser tests|Proper waits instead of timing|S13
DOCS|Task|Remove review notes from the changelogs|Customer wording only|S13
OPS|Story|Data quality checks that warn or hold a load|Quality engine; a bad load never reaches the figures|S14
ALERT|Story|One lifecycle for every data issue|Open, owned, resolved; chips on the affected figures|S14
AI|Story|Verified questions|Trusted answers for Ask|S14
EXPL|Story|Explain expected shortfall per measure|ES card actions of its own|S14
EMB|Task|Design of Drishti Events, a standalone events server|For applications on different origins; settles the overlap with the live channel|S14
EL-SHELL|Story|Stable contract for host applications|Data, events, theme, identity, actions and storage|S14 or later
EL-DOC|Story|Review of Elements against leading libraries|Licence, install path, upgrade promise, security reports|S14 or later
EL-DOC|Story|Accessibility report with every Elements release||S14 or later
RA-STUD|Story|Plain-words difference between two Sutras|For reviews and AI edits|S14 or later
RA-STUD|Story|Impact check when a column is renamed|List every Sutra that breaks and offer the fix|S14 or later
EL-CHART|Story|Notes on a figure or chart point|Author and date, carried into exports|S14 or later
EL-GRID|Story|Compare view of two dates or two books|Changes highlighted in a grid or chart|S15
OPS|Story|Reconcile two sources with tolerances|Keyed compare; breaks become issues|S15
EXPL|Story|Explain the difference between two results|As-of compare and causes|S15
DELTA|Story|Safe concurrent Delta writes on S3|Steps E1 to E6: no lost or half-visible commit|S15
NET|Story|Risk measures on their own servers|VaR, FRTB and stress placed on different nodes behind one console|S16
NET|Task|Three-node disjoint placement proof|VaR, FRTB and genomics each on one node, with failover|S17
MODEL|Story|One searchable data catalogue with tags|Tags can later drive masks|Later
VAR|Story|Smoothed rank rule for VaR|Optional; the official figure stays as it is|Later
PENG|Story|"What changed since" says why|Connect the changes engine to Home|Later
JAVA|Task|Spring Boot 4 and Jackson 3||S18 or later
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
EMB|Story|Drishti Events server, first version|One node: sign-in, topic rules, allowed origins, last value, short replay|After the S14 design
EMB|Story|FDC3 support|Pick an instrument in one application and others follow|Later
EMB|Story|Drishti Events across several nodes|Optional Kafka or Redis connector|Later
EL-DOC|Story|Kits for React, Angular, Vue, Jupyter, Office and Teams||Later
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
MSDK|Story|Ask any engine output from the command line||Later'''
