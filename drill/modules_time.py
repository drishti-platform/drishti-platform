#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The minutes of leg modules, which follow the catalogue: the one place. Three limits, each above the one before, from the number of modules:
the conformance and doors pass (legs/modules.sh), the leg's kill time (chain.sh) and the rolling proof's heavy slot (rolling.py).

    python3 drill/modules_time.py modules|limit|kill|slot <drishti-modules checkout>
"""
from __future__ import annotations

import sys
from pathlib import Path

PER_MODULE_MIN = 5       # conformance and doors of one module
PASS_FLOOR_MIN = 100     # the pass is never given less
REST_MIN = 20            # the rest of the leg: the module kit, the kit stack's set-up and stop
SLOT_MARGIN_MIN = 20     # the slot ends after the kill time


def modules(checkout: Path) -> int:
    return len(list(checkout.glob("modules/*/module.yaml")))


def limit(checkout: Path) -> int:
    return max(modules(checkout) * PER_MODULE_MIN, PASS_FLOOR_MIN)


def kill(checkout: Path) -> int:
    return limit(checkout) + REST_MIN


def slot(checkout: Path) -> int:
    return kill(checkout) + SLOT_MARGIN_MIN


if __name__ == "__main__":
    asked = {"modules": modules, "limit": limit, "kill": kill, "slot": slot}
    if len(sys.argv) != 3 or sys.argv[1] not in asked:
        sys.exit(__doc__)
    print(asked[sys.argv[1]](Path(sys.argv[2])))
