#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# The verdict chain.sh applies to every leg after it ran: the skip judge (test-kit review B4). It decides green or red, so it is an input of every leg's key
# (drill/legkeys.py puts this file in every closure); the orchestration files hold no verdict.
#   drill/leg_verdict.sh LEG START-MARK      prints the verdict; rc 1 on a finding in strict mode
# Every skip in the logs the leg wrote is compared with the repository's tools/skips-known.txt (quick.py skips); an unknown skip, or one that says a file, pack or checkout is
# missing, turns a green leg red (list in <DRILL_LOG_DIR>/skips-<leg>.txt). The framework, libs, homes, extras, cleanroom and upgrade legs are advisory (the pristine world skips the Rupaka pages by
# design, its ON leg runs them); DRILL_SKIPS=off|advisory|strict overrides every leg. A smoke run (DRILL_SMOKE=1) judges no skips.
set -u
leg=${1:?leg}; mark=${2:?start mark}; IDX="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"; mode=${DRILL_SKIPS:-}; logs=()
[ "$mode" != off ] && [ "${DRILL_SMOKE:-0}" != 1 ] && [ -f "$IDX/quick.py" ] || exit 0
[ -n "$mode" ] || case "$leg" in framework|libs|homes|extras|cleanroom|upgrade) mode=advisory;; *) mode=strict;; esac
case "$leg" in
  rupaka) repo=$DRILL_RUPAKA_HOME;; app1) repo=$DRILL_APP1_HOME;; app2) repo=$DRILL_APP2_HOME;; *) repo=$DRILL_ROOT/drishti;;
esac
while IFS= read -r f; do logs+=("$f"); done < <({ echo "$DRILL_LOG_DIR/leg-$leg.log"
  find "$DRILL_LOG_DIR/proof-legs" -maxdepth 1 \( -name '*.log' -o -name '*.txt' \) -newer "$mark" 2>/dev/null
  case "$leg" in framework) find "$DRILL_ROOT/drishti/data/drill" -maxdepth 1 \( -name '*.log' -o -name 'console-*.txt' \) -newer "$mark" 2>/dev/null;;
    app1) find "$DRILL_APP1_STATE/out" "$DRILL_APP1_STATE/out/ui" -maxdepth 1 \( -name '*.log' -o -name '*.txt' \) -newer "$mark" 2>/dev/null;; esac; } | sort -u)
python3 "$IDX/quick.py" skips "${logs[@]}" --repo "$repo" > "$DRILL_LOG_DIR/skips-$leg.txt" 2>&1; src=$?
if [ "$src" != 0 ]; then echo "== leg $leg skips ($mode): $(grep -c . "$DRILL_LOG_DIR/skips-$leg.txt") line(s) in $DRILL_LOG_DIR/skips-$leg.txt"; head -8 "$DRILL_LOG_DIR/skips-$leg.txt"; [ "$mode" = strict ] && exit 1; fi
exit 0
