<!-- Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE. -->

# release/: the release command set

One Python command set (standard library only) for everything between "the sprint's commits are chosen" and "the release is verified".
Run it from the index repository's folder: `python -m release <command> --release <name> ...`. Nothing in it names a machine: every folder comes
from an argument, `DRISHTI_RELEASE_<NAME>`, or the settings file (`release.ini`, copied from [release.example.ini](release.example.ini)).

| Command | Does | Changes anything? |
|---|---|---|
| `lists --release R [--branch DIR=BRANCH] --out DIR` | writes `shas.txt` and `cut.txt` from the heads on origin: every live repository of `platform.yaml` | files in `--out` only |
| `plan --release R --shas F [--cut F]` | reads the versions-and-tags table and checks it: every live repository listed once, branch head equals the list, main fast-forwards, only documents changed since the cut, the tag is new / already on this commit (reported as already tagged) / elsewhere (stops), the carried version equals the tag, the notes section exists | no (fetch and ls-remote only) |
| `dry-run --release R --shas F [--cut F]` | `plan`, then the whole release on throwaway clones with no remote (`drill/release-i12.sh`): flipped index, tests, scratch tags, documents, zips, checksums | no |
| `docs --release R [--shas F] [--only D1,D3]` | the release's documents, rows D1–D10 (`release/docs_gate.py`), on the sources and the release folder (the work folder's parent): index README, organisation page, repository READMEs, notes and CHANGELOGs, CONFIGURATION with the jar of the commit, the generated index files, the Jira workbook and `ids.json`, the decks, the dry run's everything zip and release page, plan codes, personal paths, old version literals and the doors tables (`<release folder>/evidence/doors*.json`) | no |
| `publish --release R --shas F --gate GATE_OK --gate OWNER_OK --gate DRILL_GREEN --gate UPGRADE_PROOF_OK --gate FRESH_INSTALL_OK [--known-limitations F]` | tags, main, pages: only if the journal shows a green dry run of exactly this list, the plan is clean again, every gate is named, and every `docs` row passes | **yes** |
| `after-publish --release R [--assets DIR] [--patch-banking]` | downloads the assets and checks: count and sums, `check_release.py --strict`, every folder of the zip against its repository at the tag, pages (latest, "Superseded by", application pages, Known limitations), then the clean room | no |
| `rehearse --release R --shas F [--cut F]` | `dry-run`, then the `after-publish` checks on the dry run's local zips (repositories read at the commits `RELEASE.yaml` names), then the clean room | no |

The **clean room** is `drill/fresh_start.py`: the zip unpacked on a new user home inside a sandbox with no network, built and started by the commands
of the START_HERE guide, with a Maven folder (`m2_seed`) that holds third-party files only. It is copied without `com/ash`, so no jar of ours is
there, and no company mirror is configured. Linux only (util-linux `unshare`, `setpriv`).
It also packs every Python module of the catalogue (and the modules they require), installs them together on the framework, starts it and runs
`doctor --acceptance` with the token secret: each module's declared checks and the platform's own (every pack loaded, module connectors running, no
critical `source-down` alert, a record of each module kind).

Every run appends **one line** to the journal file (`journal`, default `<work>/release-journal.log`):
`date | command | release | rc=N | list <digest> | summary`. `publish` reads it to refuse a list that has no green dry run.

## Order of a release

`lists` → `plan` (red = a normal work item, fix by reading) → `dry-run` or `rehearse` → documents final → `docs` green → `publish` (one tag pass) → `after-publish`.

`python check_release.py --release R --docs --parent <cut checkouts> --release-dir <release folder>` runs the same rows without a settings file; `check_release.py --release R` alone (live mode, after the publication) checks the page, the zip, and that the organisation page, ROADMAP.md and README.md on main name the release.
The checklist is [docs/RELEASE_CHECKLIST.md](../docs/RELEASE_CHECKLIST.md).

## Nightly rehearsal (not installed, not enabled)

[nightly/drishti-release-rehearsal.service](nightly/drishti-release-rehearsal.service) and [.timer](nightly/drishti-release-rehearsal.timer) are a systemd
user unit pair. To use them, a person decides, then:

1. Put `release.ini` (settings), `shas.txt`, `cut.txt` and `rehearsal.env` (`REHEARSAL_RELEASE=<name of the pending row of platform.yaml>`) in `~/.config/drishti-release/`; edit `WorkingDirectory=` in the service to the index checkout.
2. `cp release/nightly/drishti-release-rehearsal.* ~/.config/systemd/user/ && systemctl --user daemon-reload`
3. `systemctl --user enable --now drishti-release-rehearsal.timer`; run once by hand with `systemctl --user start drishti-release-rehearsal.service`.
4. Read the result: `tail -n 5 <journal file>`; the full output of the last run is in `<work>/logs/`. To stop: `systemctl --user disable --now drishti-release-rehearsal.timer`.

A user timer runs only while the user is logged in unless `loginctl enable-linger <user>` is set.
