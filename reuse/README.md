<!-- Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE. -->
# Reuse proof

A stand-alone application built from the released Drishti Elements and Drishti Rachana packages alone: no Drishti server, no file of any
repository. It is what another product that uses the grid and input parts would write.

| Part | Uses |
|---|---|
| `consumer/blotter.mjs`, `blotter.html` | Elements: an editable grid with write-back, a form from a schema, a chart |
| `consumer/desk.sutra.yaml`, `dashboard.html` | Rachana: a Sutra dashboard over files, through its static host |
| `tests/` (Node) | editing rules, form rules, the chart, the dashboard, an edit showing in the dashboard; the GenUI sample vendors the released bytes |
| `browser_test.py` | both pages in Chromium under a strict Content-Security-Policy |

`pin.json` names the three released tags; moving to a new release is one edit there. `packages.py` makes the packages from the tags (the
Elements release zip; the Rachana wheel's layout as its `pyproject.toml` declares it) and deletes the checkouts before anything is tested.

    python3 reuse/run.py                          # Node tests; clones the tags from GitHub
    python3 reuse/run.py --from ~/checkouts       # from checkouts that hold the tags, with no network
    python3 reuse/run.py --browser                # also the two pages (Playwright; take a heavy slot)

Needs Python 3.11, Node 22 and git.
