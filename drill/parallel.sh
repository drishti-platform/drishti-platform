#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# The drill chain in waves: drill/chain.sh run per group, each group with its own log folder and journal (DRILL_LOG_DIR/<group>). Run it as the ONE unit drishti-drill.
#   drill/parallel.sh --release i12 [--smoke]
# wave 1: libs (beside it: extras) -> framework (after extras ended) -> homes;  wave 2: app2 | rupaka -> (on | p1b -> ai -> cluster) -> app1 alone (its load guard refuses above the core count) -> stores alone. rc 0 = every leg green on ONE sha set.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"; REL=""; SMOKE="";
while [ $# -gt 0 ]; do case "$1" in --release) REL=${2:?}; shift;; --smoke) SMOKE=--smoke;; *) echo "parallel: unknown option $1" >&2; exit 3;; esac; shift; done
[ -n "$REL" ] || { echo "parallel: --release is required" >&2; exit 3; }
set -a; . "${DRILL_SITE_ENV:?DRILL_SITE_ENV is not set}" || exit 3; set +a
# chain.sh reads the site file again for every group: a site file that sets DRILL_LOG_DIR outright would put every group's logs and journal in one folder
# shellcheck disable=SC1090
[ "$(DRILL_LOG_DIR=/group; . "$DRILL_SITE_ENV" >/dev/null 2>&1; echo "${DRILL_LOG_DIR:-}")" = /group ] || { echo "parallel: $DRILL_SITE_ENV sets DRILL_LOG_DIR outright: write : \"\${DRILL_LOG_DIR:=FOLDER}\"; export DRILL_LOG_DIR" >&2; exit 3; }
BASE=${DRILL_LOG_DIR:-$DRILL_BENCH_ROOT/logs/$REL/drill}; SUB=${SMOKE:+/smoke}; mkdir -p "$BASE"
grp() { local g=$1 nomask=$2; shift 2      # grp GROUP NOMASK(""|1) chain-arguments
  DRILL_LOG_DIR="$BASE/$g" DRILL_NO_INDEXER_MASK=${nomask:-${DRILL_NO_INDEXER_MASK:-}} bash "$HERE/chain.sh" --release "$REL" --keep-going ${PARALLEL_RESUME:+--resume} $SMOKE "$@"; }
last_rc() { awk -F'\t' -v l="$2" '$2==l {rc=$4} END {print rc}' "$BASE/$1$SUB/chain.journal.tsv" 2>/dev/null; }
finish() { wait; local out="$BASE/chain.journal${SMOKE:+.smoke}.tsv"; cat "$BASE"/*"$SUB"/chain.journal.tsv 2>/dev/null | sort > "$out"
  awk -F'\t' '{rc[$2]=$4; d[$3]=1} END {n=0; for (k in d) n++; bad=(n!=1); m=split("libs framework homes p1b rupaka on app1 stores app2 ai cluster extras",L," ")
    for (i=1;i<=m;i++) if (rc[L[i]]!="0") {bad=1; print "== RED or not run: " L[i] " rc=" rc[L[i]]}; print "== sha sets on the journal: " n; exit bad}' "$out"; local rc=$?
  # the one side part a leg used to hold: without a green run that counts the drill is not green
  [ -n "$SMOKE" ] || [ "${DRILL_PREFLIGHT:-1}" = 0 ] || bash "$HERE/side.sh" --release "$REL" --plan 2>/dev/null | grep '^== side counted: lake-containers ' || { echo "== RED or not run: side part lake-containers (drill/side.sh --only lake-containers)"; rc=1; }
  # the evidence folder may be copied into the gate's papers: no environment and no secret in it
  python3 "$HERE/../evidence_check.py" "$BASE" > "$BASE/../evidence-check.txt" 2>&1 || { echo "== EVIDENCE: $(tail -1 "$BASE/../evidence-check.txt") (list: $BASE/../evidence-check.txt; delete those files, the legs' results stand)"; rc=1; }
  echo "== parallel end $(date '+%F %T') failed=$rc (journal $out)"; exit $rc; }
# the owner's installation is closed to the drill by the kernel, not by a promise: whatever opens a file there gets "Permission denied" at that very place. Nothing changes for the owner
OWNER="$HOME/IdeaProjects/drishti-platform"
[ "${DRILL_PREFLIGHT:-1}" = 0 ] || ! ls "$OWNER/" >/dev/null 2>&1 || { echo "parallel: the owner's folder $OWNER is open to this run: start it with  systemd-run --user -p InaccessiblePaths=$OWNER ...  (chain.sh, its header)" >&2; exit 3; }
# what every leg needs, one line each, and a stop before the first leg (DRILL_PREFLIGHT=0: only for tests of this script with stand-in legs)
[ "${DRILL_PREFLIGHT:-1}" = 0 ] || python3 "$HERE/preflight.py" --release "$REL" $([ -n "$SMOKE" ] || echo --start) | tee "$BASE/preflight.txt"; [ "${PIPESTATUS[0]}" = 0 ] || { echo "== parallel: NOT STARTED (preflight)"; exit 4; }
# the start's free space was judged by the preflight; what the drill itself uses must not refuse its own later legs: from here each leg is judged by its need (chain.sh need_gb)
export DRILL_START_MIN_FREE_GB=${DRILL_LATER_MIN_FREE_GB:-50}
: > "$BASE/parallel-start.mark"      # side.sh: the app1 log of THIS run is the one written after it
echo "== parallel start $(date '+%F %T') release $REL logs $BASE"
( grp extras 1 --with-extras --only extras ) > "$BASE/extras.out" 2>&1 & px=$!
grp spine "" --only libs > "$BASE/spine.out" 2>&1
[ "$(last_rc spine libs)" = 0 ] || { echo "== libs red: nothing later runs"; finish; }
wait "$px"   # extras ends before the framework starts: its GenUI suite holds a heavy slot and the framework preflight refuses a sibling heavy job
grp spine "" --from framework --to homes >> "$BASE/spine.out" 2>&1
[ "$(last_rc spine homes)" = 0 ] || { echo "== homes red: no home copies, wave 2 not run"; finish; }
( grp app2 1 --only app2 ) > "$BASE/app2.out" 2>&1 & pa2=$!
grp apps "" --only rupaka > "$BASE/apps.out" 2>&1
( grp on 1 --only on ) > "$BASE/on.out" 2>&1 & pon=$!
# p1b, ai and cluster have ONE kill time together, the drill plan's 30 minutes; inside it p1b and ai keep their own 10, so a hang in one leaves time for the next
proof_legs() { local all=${DRILL_KILL_MIN_proof:-30} l left own v end; end=$(( $(date +%s) + all * 60 ))
  for l in p1b ai cluster; do left=$(( (end - $(date +%s)) / 60 )); case "$l" in cluster) own=$all;; *) own=10;; esac; v="DRILL_KILL_MIN_$l"; own=${!v:-$own}
    [ "$left" -ge 1 ] || { echo "== KILL TIME: p1b, ai and cluster used their $all min: $l is not run"; continue; }
    [ "$own" != 0 ] && [ "$own" -lt "$left" ] || own=$left
    export "DRILL_KILL_MIN_$l=$own"; grp proof 1 --only "$l"; done; }
( proof_legs ) > "$BASE/proof.out" 2>&1 & ppr=$!
wait "$pon" "$ppr" "$pa2"   # app1 runs alone: Banking's leg must not start under another heavy leg
grp apps "" --only app1 >> "$BASE/apps.out" 2>&1
grp apps "" --only stores >> "$BASE/apps.out" 2>&1   # the whole stack on every store: after Banking, alone (it starts a server and containers)
finish
