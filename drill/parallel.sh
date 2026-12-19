#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# The drill chain in waves: drill/chain.sh run per group, each group with its own log folder and journal (DRILL_LOG_DIR/<group>). Run it as the ONE unit drishti-drill.
#   drill/parallel.sh --release i11 [--smoke] [--java25]   (--java25: after app1 and stores, the report-only Java 25 leg, alone)
# wave 1: libs (beside it: extras) -> framework (after extras ended) -> homes;  wave 2: app2 | rupaka -> (on | p1b -> ai -> cluster) -> app1 -> stores (Banking alone: its load guard refuses above the core count). rc 0 = every leg green on ONE sha set.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"; REL=""; SMOKE=""; JAVA25=""
while [ $# -gt 0 ]; do case "$1" in --release) REL=${2:?}; shift;; --smoke) SMOKE=--smoke;; --java25) JAVA25=1;; *) echo "parallel: unknown option $1" >&2; exit 3;; esac; shift; done
[ -n "$REL" ] || { echo "parallel: --release is required" >&2; exit 3; }
set -a; . "${DRILL_SITE_ENV:?DRILL_SITE_ENV is not set}" || exit 3; set +a
BASE=${DRILL_LOG_DIR:-$DRILL_BENCH_ROOT/logs/$REL/drill}; SUB=${SMOKE:+/smoke}; mkdir -p "$BASE"
grp() { local g=$1 nomask=$2; shift 2      # grp GROUP NOMASK(""|1) chain-arguments
  DRILL_LOG_DIR="$BASE/$g" DRILL_NO_INDEXER_MASK=${nomask:-${DRILL_NO_INDEXER_MASK:-}} bash "$HERE/chain.sh" --release "$REL" --keep-going ${PARALLEL_RESUME:+--resume} $SMOKE "$@"; }
last_rc() { awk -F'\t' -v l="$2" '$2==l {rc=$4} END {print rc}' "$BASE/$1$SUB/chain.journal.tsv" 2>/dev/null; }
finish() { wait; local out="$BASE/chain.journal${SMOKE:+.smoke}.tsv"; cat "$BASE"/*"$SUB"/chain.journal.tsv 2>/dev/null | sort > "$out"
  awk -F'\t' '{rc[$2]=$4; d[$3]=1} END {n=0; for (k in d) n++; bad=(n!=1); m=split("libs framework homes p1b rupaka on app1 stores app2 ai cluster extras",L," ")
    for (i=1;i<=m;i++) if (rc[L[i]]!="0") {bad=1; print "== RED or not run: " L[i] " rc=" rc[L[i]]}; print "== sha sets on the journal: " n; exit bad}' "$out"; local rc=$?
  echo "== parallel end $(date '+%F %T') failed=$rc (journal $out)"; exit $rc; }
echo "== parallel start $(date '+%F %T') release $REL logs $BASE"
( grp extras 1 --with-extras --only extras ) > "$BASE/extras.out" 2>&1 & px=$!
grp spine "" --only libs > "$BASE/spine.out" 2>&1
[ "$(last_rc spine libs)" = 0 ] || { echo "== libs red: nothing later runs"; finish; }
wait "$px"   # extras ends before the framework starts: its GenUI suite holds a heavy slot and the framework preflight refuses a sibling heavy job
grp spine "" --from framework --to homes >> "$BASE/spine.out" 2>&1
[ "$(last_rc spine homes)" = 0 ] || { echo "== homes red: no home copies, wave 2 not run"; finish; }
( grp app2 1 --only app2 ) > "$BASE/app2.out" 2>&1 &
grp apps "" --only rupaka > "$BASE/apps.out" 2>&1
( grp on 1 --only on ) > "$BASE/on.out" 2>&1 & pon=$!
( grp proof 1 --only p1b; grp proof 1 --only ai; grp proof 1 --only cluster ) > "$BASE/proof.out" 2>&1 & ppr=$!
wait "$pon" "$ppr"   # Banking's leg must not start under another heavy leg
grp apps "" --only app1 >> "$BASE/apps.out" 2>&1
grp apps "" --only stores >> "$BASE/apps.out" 2>&1   # the whole stack on every store: after Banking, alone (it starts a server and containers)
[ -z "$JAVA25" ] || grp java25 1 --with-java25 --only java25 > "$BASE/java25.out" 2>&1   # report-only: its rc is 0; the finish below judges the other legs
finish
