<!-- Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE. -->

# Release checklist (template)

Copy this file for each release (sprint or patch), fill the tables, and keep the copy with the release's working papers. It is written on
**day 1** and reviewed once; nothing is added on release day without a decision recorded in section 1. Every input is checked **by reading**
(`python -m release plan`) before any long run. Commands: [release/README.md](../release/README.md), and for the gates and the drill [drill/README.md](../drill/README.md).

Release: `<name>` · kind: sprint / patch · planned date: `<date>` · written by: `<name>` · reviewed by: `<name>`

## 1. Definition of done (agreed before the drill)

A release is done when every line below is true; a line may be changed only by a written decision with the date.

- [ ] Every item of the sprint scope has its guide, README (where a reader sees a change), changelog entry, release-notes entry, known-limitations entry and Jira workbook row.
- [ ] Feature freeze held: no new feature after `<freeze date>`; later changes are faults in figures, access, start-up or data.
- [ ] Every test class named in the test plan is green, or the red is sorted: set-up, flaky, old defect, or new defect (only new defects in figures, access, start-up or data stop the release).
- [ ] The clean room is green (section 5): no copy of our own jars anywhere, a new user home, the documented commands only.
- [ ] Documents are final (section 4) before the first tag.
- [ ] Decisions after the freeze: `<date, decision, who>` (empty is the goal).

## 2. Versions and tags table

Fill from `platform.yaml` (row `<release>`, status pending) and the repositories. One row per live repository, the index included.
`python -m release plan` checks every column by reading; a red cell is fixed before the dry run.

| Repository | From (previous tag) | To (this tag) | Version carried at the commit | Branch and commit | Already tagged? | Notes section | Main fast-forwards? |
|---|---|---|---|---|---|---|---|
| `<repository>` | `<tag>` | `<tag>` | `<pom, manifest or train file>` | `<branch> <40-character commit>` | no / yes, on this commit | yes / missing | yes / no |

Rules the plan enforces:

- The list has exactly the live repositories of `platform.yaml`, each once, each with a full commit id; no extra column.
- A tag that exists must sit on exactly the listed commit; a tag is never moved, nothing is forced.
- The branch head on origin equals the listed commit; origin `main` is an ancestor of it.
- Where the listed commit is newer than the commit the tests ran on, only documents changed (`*.md *.pdf *.pptx *.png *.svg *.jpg`).
- The version the repository carries equals its tag, is not a development version, and has a notes section without `TODO`.

## 3. Test plan

| Stage | When | Result |
|---|---|---|
| Pre-push hook installed (`hooks.py install`): gate 0 on the sources | every push to develop | |
| Tests of what a change touches, plus the guard tests | every merge | |
| Rolling proof: the stale legs on develop's heads | whenever the machine is free | |
| Gate 0 (`gate0.py --release`): with the rows release pages, module certificates, modules guide byte-equal, and the doors (GenUI sample pins, Sutra levels, process words, modules packed after the jar, Rachana venv outside the clone) | before the drill | |
| The drill (`parallel.sh`; after a fix `--resume`, by leg key) | code complete | evidence file: |
| Whole suites, release dry run, local-zip check, clean room (nightly rehearsal) | every night | journal line |
| One full run, browser walk of every page, access test grid, zip check | QA days | |
| Acceptance on a running installation against the short list | UAT day | |

- [ ] Every leg is green for its current key (`legkeys.py --load <name> verdict`); the evidence file is written from the run, not typed.
- [ ] Every change that breaks a caller (a removed option, a property that became read-only, changed behaviour) is listed, and the screen tests of every consumer are green before the cut.

## 4. Documents final (before any tag)

- [ ] Root README of every changed repository; known limitations current (removed ones removed, new ones named).
- [ ] Guides carry every workaround for Linux, Windows and the IDE; PDFs regenerated where a guide has one; document checks clean.
- [ ] Changelog and release notes per product, in customer voice, no internal names, no paths of any machine.
- [ ] `COMPATIBILITY.md`, `ROADMAP.md`'s current-release line, the START_HERE pages and the index README regenerated from `platform.yaml` (`--check` clean; gate0 row `release-pages`).
- [ ] Every application row of `platform.yaml`, pending ones too, names a release key as its framework (`cut.py check`, `release plan`).
- [ ] The redate was rehearsed on scratch copies (`cut.py rehearse --parent DIR --date DAY --out DIR2`) with no FAIL.
- [ ] Every dated line of the release has the publish day, and no `unreleased` is left (`cut.py redate --date DAY --commit`, then `cut.py dates --final`), before any tag.
- [ ] Decks, posts and help pages that quote a version or a figure are updated.
- [ ] Jira workbook rebuilt with the new items, `ids.json` committed with it (never renumbered), Jira keys carried over.

## 5. Dry run, rehearsal, clean room

- [ ] `plan` clean on exactly the commits to be tagged.
- [ ] `dry-run` green (index tests on the flipped index, scratch tags, documents, zips, checksums, evidence check).
- [ ] `python -m release docs --release R` green: rows D1–D10 (the documents of section 4, judged on the cut checkouts and the dry run's zip, with the doors tables in `<release folder>/evidence/`); `publish` refuses while a row is red.
- [ ] `after-publish` checks green on the local zips; clean room green (leg `cleanroom`) and upgrade proof green (leg `upgrade`): new user home, empty Maven folder with third-party files only, no mirror that holds our jars, server started from the guide's commands.
- [ ] Independent review of the diff and of the dry run's output: gate passed `<date>`.

## 6. The tag pass (one pass, nothing tagged early)

- [ ] Gates named: review gate, approval, drill green, upgrade proof, clean room (`publish --gate ...`).
- [ ] `publish`: tags in dependency order, `main` of every product, product pages, then the index last with the release page marked latest.
- [ ] Known limitations written to `release-<release>/known-limitations.md` (beside the work folder) BEFORE `publish`: the page body is generated with it on every run, so a rerun never erases it.
- [ ] `publish` ended with `RESULT: <release> published, every asset verified`. On `INCOMPLETE`, rerun the same command: it finds the release (a draft too), uploads only the missing assets, verifies each by size and SHA-256 and publishes; it never replaces or deletes an asset (a wrong or broken one is named for removal by hand).
- [ ] Known limitations block on the release page; the previous page says "Superseded by".
- [ ] The organisation page names the release as current: `publish` writes it (`publish_profile.py`: its current-release section and the Recent releases table, committed and pushed; a rerun goes on). A rerun after the index was tagged goes on from the release's own index commit.

## 7. Zip content rule

The everything zip holds **every live repository whole**, hidden files included, plus the organisation front-page text, checksums and `RELEASE.yaml`.

- [ ] `unzip -l` read once; every repository folder equals the repository at its tag, file by file (`after-publish` does this: 0 missing, 0 differ; only the bundler's pinned wheels are named as additions).
- [ ] Asset count and `SHA256SUMS.txt` match the downloaded files.

## 8. After publication

- [ ] Release page: title, latest, assets, links resolve (`check_release.py --strict`).
- [ ] Organisation front page and `ROADMAP.md` on main name the release as current (`check_release.py` and `after-publish` fail otherwise).
- [ ] Installation upgrade: the reference installation is upgraded to the tags, all modules on, acceptance figures equal to the recorded ones.
- [ ] Jira workbook pushed to the index repository with the release (items Done, tags, dates).
- [ ] Working copies, scratch folders and caches of the release removed (read-only folders made writable first: `platform_lib.remove_tree`, `drill/clean.py`; `after-publish` removes its own once green).
- [ ] The cut's worktrees removed and its merged branch deleted in every repository (`cut.py untrees --from DIR --parent DIR`, exit 0), so the next cut's `trees` finds no left-over branch.

## 9. After the release

- [ ] Sprint review: reruns caused by set-up (target zero), time from commit to published, defects found after the tag.
- [ ] This checklist copy filed; changes to the template made here, not in the copy.
