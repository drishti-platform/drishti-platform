#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg upgrade (release process R1): the upgrade proof after the clean room. A COPY of a snapshot of the owner's stack (drill/stack_snapshot.sh, taken outside the drill
# unit: the owner's folders are closed to the drill) upgraded to the clean room's build, started on ports 28xxx and asked (drill/upgrade_proof.sh), under a heavy slot.
# input: DRILL_STACK_SNAPSHOT
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=upgrade
: "${DRILL_ROOM_DIR:?DRILL_ROOM_DIR is not set}" "${DRILL_STACK_SNAPSHOT:?}" "${DRILL_ROOM_RELEASE:?}"
BUILD=$("$DRISHTI_PYTHON" -B "$(dirname "$(readlink -f "$0")")/../room.py" built) || { echo "$BUILD"; exit 1; }
unset HEAVY_SLOT_HELD HEAVY_SLOT
BUILD=$BUILD SNAPSHOT=$DRILL_STACK_SNAPSHOT OUT=$DRILL_ROOM_DIR/upgrade EVIDENCE=$D/upgrade-proof \
  HEAVY_DURING_DRILL=1 HEAVY_TIMEOUT=45m "${XDG_CACHE_HOME:-$HOME/.cache}/drishti-lanes/heavy.sh" bash "$(dirname "$(readlink -f "$0")")/../upgrade_proof.sh"
