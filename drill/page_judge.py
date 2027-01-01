# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""How the upgrade proof reads a console page: an error code or the not-found page fails it; a warning's code is reported apart and fails nothing."""
from __future__ import annotations

import re

#: codes a correct page carries to warn: DRS-5218 is the disk guard's (the amber banner of a nearly full disk names it)
WARNINGS = ("DRS-5218",)


def read(status: int, body: str) -> tuple[bool, list[str], list[str]]:
    """(the page is good, its errors, its warnings)."""
    found = list(dict.fromkeys(re.findall(r"DRS-\d{4}|There is no page", body)))
    errors = [x for x in found if x not in WARNINGS]
    return status == 200 and not errors, errors, [x for x in found if x in WARNINGS]
