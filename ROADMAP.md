<!-- Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE. -->

# Drishti roadmap: two-week sprints

From January 2027 the platform is released every two weeks. Each release is a sprint, named s13, s14 and so on; the
products inside keep their own version numbers, listed in [COMPATIBILITY.md](COMPATIBILITY.md). The next sprint is planned
in detail; later sprints are an outline that is planned in detail on their first day.

## How every sprint runs (10 working days)

- **Day 1:** scope frozen from this roadmap; the release checklist is written and reviewed; mock-ups for any new screen.
- **Days 1–6, development:** each change is tested by what it touches; the whole suite, a release rehearsal and a clean-room
  install run every night.
- **Days 7–8, QA:** one full test run, a browser walk of every page, the access test grid, and a check of the release zip.
  Only faults in figures, access, start-up or data are fixed after day 7.
- **Day 9, UAT:** the sprint's features are tried on a running installation against a short list.
- **Day 10, release:** documents final, one tagging pass, publication, a download check, and an install from the zip.
- **Small fixes between sprints** go through a patch lane: the tests of what changed, a dry run, publication and a download
  check, in under an hour.

## s13: 28 December 2026 to 8 January 2027

Theme: every issue found in i12 closed, large VaR books fast, live pages and dates ready.

1. **Release process:** the nightly rehearsal (release dry run, download check on a local zip, clean-room install), the
   release checklist template, and the patch lane.
2. **Every issue found in i12:**
   - the known limitations of i12: date drill-down in reports (DRS-9020), a masked name shown as a dash in a chart, very thin
     bars that cannot be clicked, inserting a library fragment in the Studio, a whole lake on plain files, audit events while
     the server stops, and the API members without a reference comment
   - installation: the module quickstart without extra settings; the Module SDK carries Drishti Risk
   - VaR access: one rule on every route (rows that cannot be used are left out, counted and shown), and one access test grid (role × route × way out)
   - a lake whose format does not match its tables is reported clearly; a tool for the production profile's engine pins and
     certificates
3. **Large VaR books, faster:** measure where the time of a one-million-position date goes, then single precision for the
   P&L vectors and a fix for the biggest cost. Goal: a one-million-position date in under 15 seconds, with the same figures.
4. **Live pages:** one live connection per person instead of one per chart.
5. **Dates built in advance:** a daily background job builds the configured rolling dates (for example the latest 15 or 90);
   a page asking for a date being built says so.
6. **Modules written entirely in Python (this sprint):** a module's engines are declared in its `module.yaml` and run from Python, with
   no Java build and no jar; the same install, switch-on and access rules as every other module.

## s14: from 11 January 2027

- **Drishti Elements 5:** the next major version of the screen libraries, taken up by the products that carry them. The sprint runs
  until this is done.
- **Drishti Events 0.1.0:** a standalone events server for the applications built on Elements: they tell each other what a person is
  doing (a selection, a filter, a focus), never the data itself.
- **Data quality:** checks from each data contract that warn or hold a date, one issue lifecycle and quality badges on screen.
- **VaR access:** the node limits applied inside the market-risk engine.
- **Python modules:** one columnar reader in the Python SDK.

## Later sprints (outline)

- **Rust modules (later):** the same module contract for engines written in Rust, loaded as native libraries.
- **s15 (25 January – 5 February 2027):** compare: reconcile with tolerances and explain the difference; safe writes to S3; actions per measure on the VaR and ES
  cards.
- **s16–s17 (8 February – 5 March 2027):** scale-out per measure: VaR, FRTB, exposure and other engines on their own nodes,
  one console.
- **s18 onwards (from 8 March 2027):** the Elements review and integration hooks; Spring Boot 4 and Jackson 3; time series
  and identity; production and AWS hand-over; security.
