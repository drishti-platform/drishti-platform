<!-- Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE. -->

# tools/jira: the Jira traceability workbook

Builds `docs/Drishti_Jira_Traceability.xlsx`: epics, items (stories, bugs, tasks), planned features, current features, releases and commits, each
traced to a tag and a changelog commit. Standard library only. Paths are arguments (see `jira_paths.py`), nothing is read from a fixed place.

## Rebuild

From a work folder (it receives the intermediate files `parsed.json`, `items.json`, `model.json`):

```
python /path/to/tools/jira/parse.py --src <folder of clones at the release tags> --work <work>   # changelogs and tags -> parsed.json
python /path/to/tools/jira/prep.py  --work <work>                                              # classify, de-duplicate -> items.json
python /path/to/tools/jira/build.py --src <folder of clones> --work <work>                     # epics, commits, features -> model.json
python /path/to/tools/jira/xl.py    --work <work> --out <index>/docs/Drishti_Jira_Traceability.xlsx
```

`--scrub FILE` (also `DRISHTI_JIRA_SCRUB`) names words to replace in every text, one `word=replacement` per line; that file stays outside the repository.
`epics.py` holds the epic rules (keywords), `planned.py` the planned features: edit them when scope changes, then rebuild. `xl.py` also adds the one
story of the 1.5.1 patch by hand; a later sprint adds its own items the same way or through `planned.py`.

## Ids are permanent

`ids.json` (kept here, committed with the workbook) remembers the id of every item and epic by its release, repository, type and title.
**Never renumber and never delete it**: a rebuild gives an existing item the same `DRI-nnnnn`, a new item the next free number. Commit the new
`ids.json` together with the new workbook, and rebuild from the committed one.

## Jira keys survive a rebuild

Once the items are imported into Jira, paste the key Jira gives each item or epic into the **Jira key** column (sheets Epics, Jira items, Planned features)
and save the workbook in place. The next `xl.py` reads that column from the existing workbook (`keys.py`, also from a workbook saved by a spreadsheet
program), stores the keys in `ids.json` under `keys` and writes them back into the rebuilt sheets. A blank cell never erases a key already known;
a changed key replaces the old one. The rebuild no longer refuses an edited workbook.
