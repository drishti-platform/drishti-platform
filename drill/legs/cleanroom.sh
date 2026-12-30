#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg cleanroom (release process R1): from minute 0, beside libs. The release rehearsal on the drill's commits: lists, dry run, the check of the local zips, and the clean room
# (the everything zip built and started in an empty world) under its own heavy slot. drill/room.py holds the steps. Its build stays in DRILL_ROOM_DIR for leg upgrade.
# makes: DRILL_ROOM_DIR
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=cleanroom
: "${DRILL_ROOM_DIR:?DRILL_ROOM_DIR is not set}" "${DRILL_RELEASE_INI:?}"
unset HEAVY_SLOT_HELD HEAVY_SLOT
exec "$DRISHTI_PYTHON" -B "$(dirname "$(readlink -f "$0")")/../room.py" run
