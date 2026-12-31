#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# The drill chain in waves: drill/chain.sh run per group, each group with its own log folder and journal (DRILL_LOG_DIR/<group>). Run it as the ONE unit drishti-drill.
#   drill/parallel.sh --release i12 [--smoke | --resume]
# --resume: only the legs of drill/legkeys.py plan run: a leg whose key (a hash of exactly what it reads) has a green line in the evidence store, from any run, is not repeated;
#   after a fix only the legs whose key moved run, in the usual waves (and a producer whose artefact a leg to run lacks). In the same log folder the preflight accepts the engine
#   images and hot files this run wrote itself (after a fix chain.sh refuses those of before it); a new folder starts a new run. rc 0 = every leg green for its current key.
# From minute 0, beside every wave: the clean room, then the upgrade proof (drill/legs/cleanroom.sh, upgrade.sh).
# wave 1: libs (beside it: extras) -> framework (after extras ended; beside it: events) -> homes;  wave 2: stores | app2 | modules | rupaka -> (on | p1b -> ai -> cluster)
# -> containment once on has ended -> app1 (after on, containment, the proof legs and app2; its load guard waits while the load is above the core count). stores needs the
# framework leg alone (its checkout and jar, ports 18900 up): it is a wave 2 leg (R7). Two browser legs never run at once: containment after on, app1 after containment.
# Slots (owner 12-30): the clean room counts as one, so the chain has 2 until the side legs ended (the upgrade copy counts too), then 3: stores starts only then.
# That is a rule about the legs of this script (chain legs take no heavy slot). drill/heavy.sh still caps its own jobs at 2 for as long as a drill unit runs, after the
# clean room too: a third heavy.sh job waits. Pending: the cap changes after the timing run (not before).
# The installation the drill must not read: DRILL_OWNER_DIR in the site file (gate0.py --write-site --owner-dir), "none" where there is none.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"; REL=""; SMOKE=""; RESUME="";
while [ $# -gt 0 ]; do case "$1" in --release) REL=${2:?}; shift;; --smoke) SMOKE=--smoke;; --resume) RESUME=1;; *) echo "parallel: unknown option $1" >&2; exit 3;; esac; shift; done
[ -n "$REL" ] || { echo "parallel: --release is required" >&2; exit 3; }
[ -z "$SMOKE" ] || [ -z "$RESUME" ] || { echo "parallel: a smoke starts anew: --smoke or --resume" >&2; exit 3; }
set -a; . "${DRILL_SITE_ENV:?DRILL_SITE_ENV is not set}" || exit 3; set +a
# chain.sh reads the site file again for every group: a site file that sets DRILL_LOG_DIR outright would put every group's logs and journal in one folder
# shellcheck disable=SC1090
[ "$(DRILL_LOG_DIR=/group; . "$DRILL_SITE_ENV" >/dev/null 2>&1; echo "${DRILL_LOG_DIR:-}")" = /group ] || { echo "parallel: $DRILL_SITE_ENV sets DRILL_LOG_DIR outright: write : \"\${DRILL_LOG_DIR:=FOLDER}\"; export DRILL_LOG_DIR" >&2; exit 3; }
BASE=${DRILL_LOG_DIR:-$DRILL_BENCH_ROOT/logs/$REL/drill}; SUB=${SMOKE:+/smoke}; mkdir -p "$BASE"
grp() { local g=$1 nomask=$2; shift 2      # grp GROUP NOMASK(""|1) chain-arguments
  DRILL_LOG_DIR="$BASE/$g" DRILL_NO_INDEXER_MASK=${nomask:-${DRILL_NO_INDEXER_MASK:-}} bash "$HERE/chain.sh" --release "$REL" --keep-going $SMOKE "$@" 8>&- & wait $!; }      # in the background: a signal to this script is served at once, not after the leg
# the side legs (release process R1): from minute 0, beside the waves; each takes its own heavy slot. A run with stand-in legs names them itself (DRILL_SIDE_LEGS)
SIDE="cleanroom upgrade"; [ "${DRILL_PREFLIGHT:-1}" != 0 ] || SIDE=${DRILL_SIDE_LEGS:-}; [ -z "$SMOKE" ] || SIDE=""
# a leg of a run that goes on runs only without a green line; homes also when a leg still to run lacks its home copy
todo() { [ -z "$RESUME" ] || [[ " $TODO " == *" $1 "* ]]; }
TODO=""; tree() { local c; echo "$1"; for c in $(pgrep -P "$1" 2>/dev/null); do tree "$c"; done; }
# parents first: a chain.sh that is told to stop ends its own leg; told after its leg it would take the dead leg for a red one and start the next
exec 8>&1      # this script's own output: the trap may run inside a call whose output goes to a file
trap 'trap - INT TERM; echo "== parallel: stopped: ending its legs; go on with --resume" >&8; for p in $(tree $$ | tail -n +2); do kill -TERM "$p" 2>/dev/null; done; wait; exit 130' INT TERM
last_rc() { awk -F'\t' -v l="$2" '$2==l {rc=$4} END {print rc}' "$BASE/$1$SUB/chain.journal.tsv" 2>/dev/null; }
green_here() { { [ -n "$RESUME" ] && [[ " $TODO " != *" $2 "* ]]; } || [ "$(last_rc "$1" "$2")" = 0 ]; }      # GROUP LEG: green in this run, or not to run (green for its key)
finish() { [ -z "${beat:-}" ] || kill "$beat" 2>/dev/null; wait; local out="$BASE/chain.journal${SMOKE:+.smoke}.tsv"; cat "$BASE"/*"$SUB"/chain.journal.tsv 2>/dev/null | sort > "$out"
  if [ -n "$SMOKE" ]; then awk -F'\t' '{rc[$2]=$4} END {m=split("libs framework homes p1b rupaka on app1 stores app2 ai cluster extras events modules containment",L," ")
    for (i=1;i<=m;i++) if (rc[L[i]]!="0") {bad=1; print "== RED or not run: " L[i] " rc=" rc[L[i]]}; exit bad}' "$out"
  else python3 "$HERE/legkeys.py" --load "$REL" verdict; fi; local rc=$?
  [ -z "$SIDE" ] || python3 "$HERE/legkeys.py" --load "$REL" verdict $SIDE || rc=1      # every leg green for its CURRENT key (the store, any run of this host)
  # the one side part a leg used to hold: without a green run that counts, or a deferral (drill/deferred.tsv), the drill is not green
  [ -n "$SMOKE" ] || [ "${DRILL_PREFLIGHT:-1}" = 0 ] || bash "$HERE/side.sh" --release "$REL" --plan 2>/dev/null | grep -E '^== side (counted|deferred): lake-containers ' || { echo "== RED or not run: side part lake-containers (drill/side.sh --only lake-containers)"; rc=1; }
  [ -n "$SMOKE" ] || [ "${DRILL_PREFLIGHT:-1}" = 0 ] || [ -f "$BASE/jar-gate.ok" ] || { echo "== RED or not run: the jar gate ($BASE/jar-gate.out)"; rc=1; }
  # the evidence folder may be copied into the gate's papers: no environment and no secret in it
  python3 "$HERE/../evidence_check.py" "$BASE" > "$BASE/../evidence-check.txt" 2>&1 || { echo "== EVIDENCE: $(tail -1 "$BASE/../evidence-check.txt") (list: $BASE/../evidence-check.txt; delete those files, the legs' results stand)"; rc=1; }
  # the gate's evidence file (release process R8), written from what this run left; it never changes the run's verdict
  [ -n "$SMOKE" ] || [ "${DRILL_PREFLIGHT:-1}" = 0 ] || python3 "$HERE/evidence.py" --logs "$BASE" --root "$ROOT_OF" --out "$BASE/../g4-evidence.md" || echo "== EVIDENCE FILE not written (drill/evidence.py)"
  echo "== parallel end $(date '+%F %T') failed=$rc (journal $out)"; exit $rc; }
# the owner's installation is closed to the drill by the kernel, not by a promise: whatever opens a file there gets "Permission denied" at that very place. Nothing changes for the owner
OWNER=${DRILL_OWNER_DIR:-}      # unset: gate0 stops the run below (preflight row "the owner's folder")
[ "${DRILL_PREFLIGHT:-1}" = 0 ] || [ -z "$OWNER" ] || [ "$OWNER" = none ] || ! ls "$OWNER/" >/dev/null 2>&1 || { echo "parallel: the owner's folder $OWNER is open to this run: start it with  systemd-run --user -p InaccessiblePaths=$OWNER ...  (chain.sh, its header)" >&2; exit 3; }
# every gate check (gate0.py: preflight and more), one line each, and a stop before the first leg (DRILL_PREFLIGHT=0: only for tests of this script with stand-in legs)
ROOT_OF=$( set -a; DRILL_RELEASE=$REL; . "$HERE/drill.env" >/dev/null 2>&1; echo "$DRILL_ROOT" ); LOCK="$BASE/run.lock"; GOON=""
# the folders where a server keeps engine images and hot files (chain.sh's own check names the same): after a fix none of before it may be left
KEPT_IN=$( set -a; DRILL_RELEASE=$REL; . "$HERE/drill.env" >/dev/null 2>&1; echo "$DRILL_ROOT $DRILL_STATE ${DRILL_FW_HOME_RUPAKA:-} ${DRILL_FW_HOME_APP1:-} ${DRILL_FW_HOME_APP2:-} ${DRILL_FW_HOME_PROOF:-}" )
# a run with stand-in legs (DRILL_PREFLIGHT=0, tests of this script) never writes the machine's evidence store
[ "${DRILL_PREFLIGHT:-1}" != 0 ] || { DRILL_EVIDENCE=$BASE/evidence-unchecked.tsv; export DRILL_EVIDENCE; }
if [ -z "$SMOKE" ]; then
  exec 9> "$LOCK"; flock -n 9 || { echo "parallel: a process of this run is still alive (it holds $LOCK): $(fuser "$LOCK" 2>/dev/null)" >&2; exit 3; }
  if [ -n "$RESUME" ] && [ -f "$BASE/run.json" ]; then python3 "$HERE/run_id.py" restart "$BASE" "$ROOT_OF" "$REL" $KEPT_IN || { echo "== parallel: NOT STARTED (--resume)"; exit 4; }; GOON=1
  elif [ -z "$RESUME" ] && { [ -f "$BASE/run.json" ] || compgen -G "$BASE/*/chain.journal.tsv" >/dev/null; }; then echo "parallel: $BASE holds a run already: --resume, or move the folder away" >&2; exit 4; fi
  # one tool fingerprint for every group of this run; the legs to run on a resume: those whose key has no green line
  DRILL_TOOLS_PRINT=$(python3 "$HERE/legkeys.py" --load "$REL" tools) || { echo "== parallel: NOT STARTED (no tool fingerprint)"; exit 4; }; export DRILL_TOOLS_PRINT
  if [ -n "$RESUME" ]; then TODO=$(python3 "$HERE/legkeys.py" --load "$REL" plan) || { echo "== parallel: NOT STARTED (--resume: no plan, drill/legkeys.py plan)"; exit 4; }; [ -z "$SIDE" ] || TODO="$TODO $(python3 "$HERE/legkeys.py" --load "$REL" plan $SIDE)" || { echo "== parallel: NOT STARTED (--resume: no plan of the side legs)"; exit 4; }
    TODO=$(echo $TODO)      # one space between, none at the end: an empty plan of the side legs adds nothing
    echo "== parallel: still to run: ${TODO:-nothing}"; fi
fi
[ "${DRILL_PREFLIGHT:-1}" = 0 ] || python3 "$HERE/gate0.py" --release "$REL" $([ -n "$SMOKE" ] || echo --start) ${GOON:+--run "$BASE"} | tee "$BASE/preflight.txt"; [ "${PIPESTATUS[0]}" = 0 ] || { echo "== parallel: NOT STARTED (gate0)"; exit 4; }
# the start's free space was judged by the preflight; what the drill itself uses must not refuse its own later legs: from here each leg is judged by its need (chain.sh need_gb)
export DRILL_START_MIN_FREE_GB=${DRILL_LATER_MIN_FREE_GB:-50}
if [ -z "$SMOKE" ]; then
  if [ -n "$GOON" ]; then python3 "$HERE/run_id.py" go-on "$BASE"; else python3 "$HERE/run_id.py" start "$BASE" "$ROOT_OF" "$REL" || exit 4; fi
  touch "$BASE/run.alive"; ( exec 8>&- 9>&-; while kill -0 $$ 2>/dev/null; do touch "$BASE/run.alive"; sleep 5; done ) >/dev/null 2>&1 &
  beat=$!
fi
[ -n "$GOON" ] || : > "$BASE/parallel-start.mark"      # side.sh: the app1 log of THIS run is the one written after it
echo "== parallel start $(date '+%F %T') release $REL logs $BASE"
room_legs() { local l; for l in $SIDE; do todo "$l" || continue; grp room 1 --only "$l"; green_here room "$l" || break; done; }
pside=""; rm -f "$BASE/room.done"
[ -z "$SIDE" ] || { ( room_legs; : > "$BASE/room.done" ) > "$BASE/room.out" 2>&1 & pside=$!; }      # finish waits for it
side_ended() { while [ -n "$pside" ] && [ ! -e "$BASE/room.done" ] && kill -0 "$pside" 2>/dev/null; do sleep 1; done; }      # the slot the clean room and the upgrade copy hold
px=""; ! todo extras || { ( grp extras 1 --with-extras --only extras ) > "$BASE/extras.out" 2>&1 & px=$!; }
! todo libs || grp spine "" --only libs > "$BASE/spine.out" 2>&1
green_here spine libs || { echo "== libs red: nothing later runs"; finish; }
pev=""; ! todo events || { ( grp events 1 --only events ) > "$BASE/events.out" 2>&1 & pev=$!; }      # the events server: its own repository and the libraries' Maven repository
[ -z "$px" ] || wait "$px"   # extras ends before the framework starts: its GenUI suite holds a heavy slot and the framework preflight refuses a sibling heavy job
# the jar gate: what gate0 left "not judged (no jar)" is judged with the framework leg's jar, beside homes; red or not run = the unit is red (finish)
jar_gate() { [ -z "$SMOKE" ] && [ "${DRILL_PREFLIGHT:-1}" != 0 ] && [ ! -f "$BASE/jar-gate.ok" ] && green_here spine framework || return 0
  ( python3 "$HERE/gate0.py" --release "$REL" --only jar --jar "$ROOT_OF/drishti/lib/drishti-server-exec.jar" > "$BASE/jar-gate.out" 2>&1 && touch "$BASE/jar-gate.ok" ) 8>&- 9>&- & pj=$!; }
pj=""; [ -z "$RESUME" ] || todo framework || jar_gate
if todo framework; then grp spine "" --only framework >> "$BASE/spine.out" 2>&1; jar_gate; grp spine "" --only homes >> "$BASE/spine.out" 2>&1
elif todo homes; then grp spine "" --only homes >> "$BASE/spine.out" 2>&1; fi
green_here spine homes || { echo "== homes red: no home copies, wave 2 not run"; finish; }
pst=""; ! todo stores || { ( side_ended; grp stores 1 --only stores ) > "$BASE/stores.out" 2>&1 & pst=$!; }   # the whole stack on every store (a server and containers of its own)
pa2=""; ! todo app2 || { ( grp app2 1 --only app2 ) > "$BASE/app2.out" 2>&1 & pa2=$!; }
pmo=""; ! todo modules || { ( grp modules 1 --only modules ) > "$BASE/modules.out" 2>&1 & pmo=$!; }   # the catalogue on the proof home (its conformance under a heavy slot)
! todo rupaka || grp apps "" --only rupaka > "$BASE/apps.out" 2>&1
pon=""; ! todo on || { ( grp on 1 --only on ) > "$BASE/on.out" 2>&1 & pon=$!; }
# p1b, ai and cluster have ONE kill time together, the drill plan's 30 minutes; inside it p1b and ai keep their own 10, so a hang in one leaves time for the next
proof_legs() { local all=${DRILL_KILL_MIN_proof:-30} l left own v end; end=$(( $(date +%s) + all * 60 ))
  for l in p1b ai cluster; do todo "$l" || continue; left=$(( (end - $(date +%s)) / 60 )); case "$l" in cluster) own=$all;; *) own=10;; esac; v="DRILL_KILL_MIN_$l"; own=${!v:-$own}
    [ "$left" -ge 1 ] || { echo "== KILL TIME: p1b, ai and cluster used their $all min: $l is not run"; continue; }
    [ "$own" != 0 ] && [ "$own" -lt "$left" ] || own=$left
    export "DRILL_KILL_MIN_$l=$own"; grp proof 1 --only "$l"; done; }
( proof_legs ) > "$BASE/proof.out" 2>&1 & ppr=$!
[ -z "$pon" ] || wait "$pon"      # containment is a browser leg: it starts once on has ended, and app1 (browser tests too) waits for it
pct=""; ! todo containment || { ( grp containment 1 --only containment ) > "$BASE/containment.out" 2>&1 & pct=$!; }
wait "$ppr" $pa2 $pct   # app1 after the legs of the Rupaka and proof homes, app2 and containment; beside stores, its load guard holds it while the machine is loaded
! todo app1 || grp apps "" --only app1 >> "$BASE/apps.out" 2>&1
[ -z "$pst" ] || wait "$pst"
[ -z "$pev$pmo" ] || wait $pev $pmo      # never a bare wait: the heartbeat is a child too
finish
