<!--
Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
Drishti platform. Proprietary: see LICENSE.
-->
# Guards that hold a release to the one before

Each reads clones of the platform's repositories; `<parent>` is the folder that holds them. The script headers give the rules.

| Command | What it does |
|---|---|
| `python3 guards/size_ledger.py --release <name> --ref <ref> --check --out <file> <clone>...` | files, lines and test count of each repository by class, Elements and Rachana totalled on their own lines |
| `python3 guards/census.py take --parent <parent> --check --out <file>` | every door (pages, server routes, commands, settings, modules, panel kinds and more) of the checked-out trees |
| `python3 guards/census.py compare <old> <new>` | fails when a door of the old census is gone and no forward names it |
| `python3 guards/capability_ledger.py guards/capability-ledger.tsv --parent <parent> [--base <old ledger>]` | every capability names a proof that is still there; rows are only added. A row marked `proof owed` is listed, and fails only with `--require-proofs` |
