#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# The release drill chain (i11 test plan, sections 1, 4 and 7): every leg in order, one journal line per leg, resumable. Versioned here, generic for every release.
#
#   drill/chain.sh --release i11 [--keep-going] [--resume] [--from LEG] [--to LEG] [--only LEG] [--with-extras] [--smoke] [--dry]
#
# Run it as ONE systemd unit (heavy.sh holds lane jobs back while a unit named drishti-drill or drishti-rehearsal runs):
#   systemd-run --user --unit=drishti-drill --collect -p RuntimeMaxSec=12h -p InaccessiblePaths=$DRILL_OWNER_DIR bash -lc "DRILL_SITE_ENV=<site.env> <index>/drill/chain.sh --release i11 --keep-going > <log> 2>&1"
#
# Legs, in order (each is drill/legs/<leg>.sh; its output goes to <DRILL_LOG_DIR>/leg-<leg>.log):
#   libs       the libraries, clean install with tests                                 a red stops the chain (everything downstream builds on it)
#   framework  the framework's own drill (tools/drill.sh --resume on its journal of this release and inputs: drill/legs/framework.sh)
#   homes      the home copies of the one install, every .dmod verified                  a red stops the chain
#   p1b        the Rupaka-OFF proof          rupaka   Rupaka build, pack, hosted tests    on   the Rupaka-ON console and browser groups
#   app1       the first application (Banking)   app2   the second application (Genomics)   ai   AI with and without its jar   cluster   three nodes + the Net* group
#   stores     the whole stack on every store (DRILL_STORES, default iceberg,files,postgres,aerospike), each equal to the Delta run, then the store-stack contract tests
#   extras     (only with --with-extras or --only extras) Rachana clean verify and the GenUI sample suite
#   events     Drishti Events verify   modules   the module kit and conformance on the proof home   containment   the containment suite, 3 browsers
#              (these three as extras: --with-extras or --only; parallel.sh starts them in their waves)
#   cleanroom  the release rehearsal and clean room on the drill's commits      upgrade   the upgrade proof on the clean room's build   (both only with --only:
#              parallel.sh starts them at minute 0, one after the other)
# Every leg runs on the one JDK 25 of drill.env (DRILL_JAVA_HOME).
# RuntimeMaxSec stands above the sum of the kill times on the longest path (10 h 40): the unit must never end a leg that its own limit still allows.
# A leg that runs longer than its kill time (minutes, table kill_min; DRILL_KILL_MIN_<leg> overrides, 0 = none) is stopped like one under the disk floor (TERM to its own tree): rc 124.
#
# --keep-going   a red leg does not stop the chain (the lead writes the diagnosis table after the last leg; nobody fixes mid-run); libs and homes still stop it
# --smoke        every leg, ONE test per part (each leg's own DRILL_SMOKE branch; a part that ran no test is red): implies --keep-going and --with-extras; journal and logs go to <DRILL_LOG_DIR>/smoke
#                (the release journal is not touched); a quick proof that the chain, its environment and every leg still work (the B2 batch, the rehearsal's first look)
# Through parallel.sh a DRILL_FW_MODE (gone: the framework leg always resumes on its journal) is refused by gate0; a run by hand of this script has no gate: run drill/gate0.py first.
# --resume       only the legs of drill/legkeys.py plan run: a leg whose KEY (a hash of exactly what it reads: drill/legkeys.py) has a green line in the evidence store, from any run,
#                is skipped, unless a leg to run needs what it makes and that is gone (a producer's artefact carries its key: <folder>/leg-keys/<leg>.key). After a fix only the legs
#                whose key moved run. Every leg (not --smoke) is keyed at its start: a key that cannot be computed (a changed or untracked file under a read path) refuses the leg (rc 3),
#                and so does an artefact of a producer that is not of its current key (drill/legkeys.py ready); a key that moved while the leg ran makes it red (rc 1)
# --from/--to/--only   run a range of legs;  --dry   check the environment, the leg files and the order, run nothing
# Disk guard (owner 2026-12-15, the last drill consumed the whole disk): the chain refuses to START under DRILL_START_MIN_FREE_GB (default 100) and stops a leg (TERM to its own
# process tree, by PID; rc 28) when free space falls under DRILL_STOP_FREE_GB (default 40); `df` is logged per leg in <DRILL_LOG_DIR>/disk.log; each leg starts only with the room it needs (need_gb; DRILL_LEG_FREE_GB_<leg> overrides), else rc 28; after a leg's rc is recorded,
# drill/clean.py deletes what a GREEN leg made and no later leg reads (home copies, state, Maven copies, SDK copies; text logs stay; a red leg keeps its state while the disk has room); the chain's Maven
# repository goes when the run reaches the last enabled leg and every enabled leg is green in the evidence store (also when the legs ran in separate invocations, --only; a leg checks only ITS home copy);
# the framework leg starts from a repository without the framework group of an earlier build (clean.py fw-installs); at the start the home copies and repositories of OTHER releases go (keep the latest only). DRILL_CLEAN=0 deletes nothing (diagnosis), DRILL_DISK_PATH names the disk.
# The verdict after a leg (the skip judge) is drill/leg_verdict.sh: a keyed file of every leg's closure, so this file decides no verdict.
# Journal: <DRILL_LOG_DIR>/chain.journal.tsv, one tab-separated line per leg run: time, leg, the leg's key, rc, seconds; the same line goes to the evidence store
# (DRILL_EVIDENCE, one per machine; drill/legkeys.py record; never in a smoke run). Every run also appends a tier 3 line to the
# metrics file through quick.py metric. Settings: DRILL_SITE_ENV (a file that sets the site's roots, the interpreter and the application checkouts) is sourced first, then
# drill/drill.env (or DRILL_ENV_FILE); both under `set -a`. Command line > environment > file > default.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
LEGS=(libs framework homes p1b rupaka on app1 stores app2 ai cluster extras events modules containment cleanroom upgrade)
HARD_STOP=" libs homes "
SMOKE=0; KEEP=0; RESUME=0; DRY=0; FROM=""; TO=""; ONLY=""; EXTRAS=0; REL="${DRILL_RELEASE:-}"
usage() { sed -n '4,30p' "$0" | sed 's/^# \{0,1\}//'; }
while [ $# -gt 0 ]; do
  case "$1" in
    --release) REL=${2:?--release needs a name (i11)}; shift;; --release=*) REL=${1#*=};;
    --keep-going) KEEP=1;; --smoke) SMOKE=1;; --resume) RESUME=1;; --dry|--dry-run) DRY=1;; --with-extras) EXTRAS=1;;
    --from) FROM=${2:?}; shift;; --to) TO=${2:?}; shift;; --only) ONLY=${2:?}; shift;;
    -h|--help) usage; exit 0;; *) echo "chain: unknown option $1" >&2; usage >&2; exit 3;;
  esac; shift
done
[ -n "$REL" ] || { echo "chain: --release (or DRILL_RELEASE) is required, e.g. --release i11" >&2; exit 3; }
rank() { local i; for i in "${!LEGS[@]}"; do [ "${LEGS[$i]}" = "$1" ] && { echo "$i"; return; }; done; echo -1; }
for n in "$FROM" "$TO" "$ONLY"; do [ -z "$n" ] || [ "$(rank "$n")" -ge 0 ] || { echo "chain: no leg $n (legs: ${LEGS[*]})" >&2; exit 3; }; done
[ -n "$ONLY" ] && { FROM=$ONLY; TO=$ONLY; }
LO=$([ -n "$FROM" ] && rank "$FROM" || echo 0); HI=$([ -n "$TO" ] && rank "$TO" || echo $((${#LEGS[@]} - 1)))
export DRILL_RELEASE=$REL; unset DRILL_LIBS_COMPILE    # a leg of the chain always runs its tests
set -a
[ -z "${DRILL_SITE_ENV:-}" ] || . "$DRILL_SITE_ENV" || exit 3
. "${DRILL_ENV_FILE:-$HERE/drill.env}" || exit 3
set +a
[ "$SMOKE" = 0 ] || { KEEP=1; EXTRAS=1; DRILL_LOG_DIR=$DRILL_LOG_DIR/smoke; export DRILL_LOG_DIR DRILL_SMOKE=1; }
mkdir -p "$DRILL_LOG_DIR" "$DRILL_STATE" "${TMPDIR:=$DRILL_BENCH_ROOT/tmp}"; export TMPDIR
JOURNAL=$DRILL_LOG_DIR/chain.journal.tsv; IDX="$(cd "$HERE/.." && pwd -P)"
keyof() { python3 "$HERE/legkeys.py" key "$1"; }
enabled() { case "$1" in extras|events|modules|containment) [ "$EXTRAS" = 1 ] || [ "$ONLY" = "$1" ];; cleanroom|upgrade) [ "$ONLY" = "$1" ];; *) true;; esac; }      # parallel.sh starts the last five by --only

problems=0
for leg in "${LEGS[@]}"; do
  [ -f "$HERE/legs/$leg.sh" ] || { echo "chain: missing drill/legs/$leg.sh" >&2; problems=1; continue; }
  bash -n "$HERE/legs/$leg.sh" || { echo "chain: drill/legs/$leg.sh does not parse" >&2; problems=1; }
done
if [ -d "$DRILL_ROOT/drishti/vendor/drishti-elements" ]; then
  [ "$(ls "$DRILL_ROOT/drishti/vendor/drishti-elements" | wc -l)" = 1 ] || { echo "chain: more than one Elements version vendored: $(ls "$DRILL_ROOT/drishti/vendor/drishti-elements" | tr '\n' ' ')" >&2; problems=1; }
fi
if [ "$DRY" = 1 ]; then
  echo "chain: release $REL, root $DRILL_ROOT, logs $DRILL_LOG_DIR, journal $JOURNAL"
  [ -d "$DRILL_ROOT" ] && python3 "$HERE/legkeys.py" keys 2>&1 | sed 's/^/chain: key /' || echo "chain: note: $DRILL_ROOT does not exist yet (the clones are made before the run)"
  for i in "${!LEGS[@]}"; do
    [ "$i" -ge "$LO" ] && [ "$i" -le "$HI" ] && enabled "${LEGS[$i]}" && echo "chain: leg ${LEGS[$i]}: drill/legs/${LEGS[$i]}.sh$([[ "$HARD_STOP" == *" ${LEGS[$i]} "* ]] && echo ' (a red stops the chain)')"
  done
  [ "$problems" = 0 ] && echo "chain: dry run ok" || echo "chain: dry run found problems"; exit $problems
fi
[ "$problems" = 0 ] || exit 3
[ -d "$DRILL_ROOT" ] || { echo "chain: $DRILL_ROOT does not exist: make the clones of the frozen shas first" >&2; exit 2; }

# a leg after a fix (--only, commits not those of the run it belongs to): what an earlier jar's server kept in the drill's folders must not be read again
for r in "$DRILL_LOG_DIR" "$DRILL_LOG_DIR/.."; do [ "$SMOKE" = 0 ] && [ -f "$r/run.json" ] || continue
  python3 "$HERE/run_id.py" kept "$r" "$DRILL_ROOT" "$DRILL_ROOT" "$DRILL_STATE" "${DRILL_FW_HOME_RUPAKA:-}" "${DRILL_FW_HOME_APP1:-}" "${DRILL_FW_HOME_APP2:-}" "${DRILL_FW_HOME_PROOF:-}" ||
    { echo "chain: REFUSED: engine images or hot files from before the fix: move them away" >&2; exit 4; }; break; done

# disk guard: the other releases' copies go first, then the free space is judged
free_gb() { python3 "$HERE/clean.py" free "${DRILL_DISK_PATH:-$DRILL_BENCH_ROOT}" 2>/dev/null || echo 0; }
[ "$SMOKE" = 1 ] || python3 "$HERE/clean.py" others --release "$REL" | tail -3
f=$(free_gb); echo "$(date '+%F %T') chain start free=${f}GB" >> "$DRILL_LOG_DIR/disk.log"
[ "$f" -ge "${DRILL_START_MIN_FREE_GB:-100}" ] || { echo "chain: REFUSED: ${f} GB free is under ${DRILL_START_MIN_FREE_GB:-100} GB (clean the scratch folder: drill/clean.py)" >&2; exit 28; }
kill_tree() { local c; for c in $(pgrep -P "$1" 2>/dev/null); do kill_tree "$c"; done; kill -TERM "$1" 2>/dev/null; }   # the leg's own PIDs, children first
# the kill times of the drill plan, in minutes (a leg that hangs must not hold the unit to its RuntimeMaxSec)
kill_min() { local v="DRILL_KILL_MIN_$1"; [ -z "${!v:-}" ] || { echo "${!v}"; return; }
  case "$1" in libs) echo 50;; extras) echo 100;; framework) echo 130;; homes) echo 15;; rupaka) echo 20;; app2) echo 30;; on) echo 45;; p1b|ai) echo 10;; cluster) echo 30;; app1) echo 150;; stores) echo 180;; cleanroom) echo 200;; upgrade) echo 90;; events) echo 20;; modules) python3 "$HERE/modules_time.py" kill "$DRILL_ROOT/drishti-modules";; containment) echo 45;; *) echo 0;; esac; }
# free GB a leg must find at its start: DRILL_STOP_FREE_GB plus what it takes while it runs (i11 and the i12 smoke: framework 15, homes 15, app1 20, stores five lakes one after the other, the rest under 10)
need_gb() { local v="DRILL_LEG_FREE_GB_$1" floor=${DRILL_STOP_FREE_GB:-40}
  [ -z "${!v:-}" ] || { echo "${!v}"; return; }
  case "$1" in framework|homes) echo $((floor + 20));; app1) echo $((floor + 25));; stores) echo $((floor + 35));; cleanroom) echo $((floor + 30));; *) echo $((floor + 12));; esac; }
# the desktop indexer stays masked for the whole chain and is restored at the end
# (DRILL_NO_INDEXER_MASK=1: leave the desktop alone, for tests of the chain itself; every systemctl call is time-limited)
sc() { timeout 20 systemctl --user "$@" >/dev/null 2>&1; }
# only what the chain changed is restored: an indexer already masked (or stopped) when the chain started stays so at its end
IDX_WAS_MASKED=0; IDX_WAS_ACTIVE=0
mask_idx() { [ -n "${DRILL_NO_INDEXER_MASK:-}" ] && return 0
  [ "$(timeout 20 systemctl --user is-enabled localsearch-3 2>/dev/null)" = masked-runtime ] && IDX_WAS_MASKED=1
  timeout 20 systemctl --user is-active --quiet localsearch-3 && IDX_WAS_ACTIVE=1
  (( IDX_WAS_MASKED )) || sc mask --runtime localsearch-3; sc stop localsearch-3; }
trap '[ -n "${DRILL_NO_INDEXER_MASK:-}" ] || { (( IDX_WAS_MASKED )) || sc unmask --runtime localsearch-3; (( IDX_WAS_ACTIVE )) && sc start localsearch-3; echo "indexer localsearch-3: $(timeout 20 systemctl --user is-active localsearch-3)"; }' EXIT
mask_idx
[ -e "$DRILL_LOG_DIR/chain-start" ] || touch "$DRILL_LOG_DIR/chain-start"
FAIL=0; TODO=""
inrange() { local i; for i in "${!LEGS[@]}"; do [ "$i" -ge "$LO" ] && [ "$i" -le "$HI" ] && enabled "${LEGS[$i]}" && echo "${LEGS[$i]}"; done; }
if [ "$SMOKE" = 0 ]; then
  # one tool fingerprint for the whole run (every leg's key reads it); the legs to run on a resume
  DRILL_TOOLS_PRINT=${DRILL_TOOLS_PRINT:-$(python3 "$HERE/legkeys.py" tools)}; export DRILL_TOOLS_PRINT
  if [ "$RESUME" = 1 ]; then TODO=$(python3 "$HERE/legkeys.py" plan $(inrange)) || { echo "chain: REFUSED: no plan of the legs to run (drill/legkeys.py plan)" >&2; exit 4; }; fi
fi
# a leg that could not run: its line in the journal and the store; a red that stops the chain on a hard-stop leg or without --keep-going
refused() { local leg=$1 rc=$2 key=$3; printf '%s\t%s\t%s\t%s\t%s\n' "$(date '+%F %T')" "$leg" "$key" "$rc" 0 >> "$JOURNAL"
  [ "$SMOKE" = 1 ] || [ "$key" = - ] || python3 "$HERE/legkeys.py" record "$leg" "$key" "$rc" 0 "$DRILL_LOG_DIR/leg-$leg.log" "$REL $DRILL_LOG_DIR"; FAIL=1
  { [ "$KEEP" = 1 ] && [[ "$HARD_STOP" != *" $leg "* ]]; } || { echo "== leg $leg: the chain stops"; exit 1; }; }
echo "== chain start $(date '+%F %T') release $REL keep-going=$KEEP resume=$RESUME${TODO:+ to run: $TODO}"
python3 "$HERE/clones_lock.py" note "$DRILL_ROOT" "$REL"      # DRILL_ROOT says it holds the drill clones; a leg holds its lock shared (drill/clones_lock.py)
for i in "${!LEGS[@]}"; do
  leg=${LEGS[$i]}; { [ "$i" -ge "$LO" ] && [ "$i" -le "$HI" ] && enabled "$leg"; } || continue
  if [ "$RESUME" = 1 ] && [[ " $TODO " != *" $leg "* ]]; then echo "== leg $leg skipped (green for its key in the evidence store)"; continue; fi
  KEY=smoke
  if [ "$SMOKE" = 0 ]; then
    if ! KEY=$(keyof "$leg" 2> "$DRILL_LOG_DIR/key-$leg.err"); then
      echo "== leg $leg NOT run: its key cannot be computed: $(tail -1 "$DRILL_LOG_DIR/key-$leg.err")" | tee -a "$DRILL_LOG_DIR/leg-$leg.log"; refused "$leg" 3 -; continue
    fi
    if ! python3 "$HERE/legkeys.py" ready "$leg" 2> "$DRILL_LOG_DIR/ready-$leg.err"; then
      echo "== leg $leg NOT run: $(head -1 "$DRILL_LOG_DIR/ready-$leg.err" | sed 's/^legkeys: //')" | tee -a "$DRILL_LOG_DIR/leg-$leg.log" >&2; refused "$leg" 3 "$KEY"; continue
    fi
  fi
  # the room this leg needs before it starts: what it uses (measured) above the floor that would stop it half way
  f=$(free_gb); n=$(need_gb "$leg")
  if [ "$SMOKE" = 0 ] && [ "$f" -lt "$n" ]; then
    echo "== leg $leg NOT run: ${f} GB free, it needs $n GB (make room, then --only $leg)" | tee -a "$DRILL_LOG_DIR/leg-$leg.log"
    echo "$(date '+%F %T') leg $leg refused free=${f}GB needs=${n}GB" >> "$DRILL_LOG_DIR/disk.log"; refused "$leg" 28 "$KEY"; continue
  fi
  # a release that reads these clones as its sources (or the rolling proof moving them) holds the lock alone: no leg starts under it
  exec 7>> "$DRILL_ROOT/DRILL-CLONES.txt"
  if ! flock -s -n 7; then exec 7>&-; echo "== leg $leg NOT run: a release reads the drill clones in $DRILL_ROOT now (it holds DRILL-CLONES.txt): --only $leg once it ended" | tee -a "$DRILL_LOG_DIR/leg-$leg.log"; refused "$leg" 3 "$KEY"; continue; fi
  mask_idx
  # its own stamps go before its first write (a producer stopped half way proves nothing); a state folder of other inputs starts empty
  [ "$SMOKE" = 1 ] || python3 "$HERE/legkeys.py" begin "$leg" "$KEY" || { refused "$leg" 3 "$KEY"; continue; }
  # the framework leg starts from a Maven repository without the framework group of an earlier build (a stale same-version jar would mask the checkout's): only its tests resume,
  # its build and what it installs are made every run
  if [ "$leg" = framework ] && [ "$SMOKE" = 0 ]; then python3 "$HERE/clean.py" fw-installs | tail -2 >> "$DRILL_LOG_DIR/clean.log" 2>&1; fi
  echo "== leg $leg start $(date '+%F %T')"; t0=$(date +%s)
  echo "$(date '+%F %T') leg $leg start free=$(free_gb)GB" >> "$DRILL_LOG_DIR/disk.log"
  stopf="$DRILL_LOG_DIR/disk-stop-$leg.flag"; rm -f "$stopf"; : > "$DRILL_LOG_DIR/leg-start-$leg.mark"
  python3 "$HERE/stages.py" begin "$DRILL_LOG_DIR" "$DRILL_ROOT" "$leg" "$KEY"
  bash "$HERE/legs/$leg.sh" > "$DRILL_LOG_DIR/leg-$leg.log" 2>&1 & lpid=$!
  trap 'echo "chain: interrupted: stopping leg $leg (pid $lpid)" >&2; kill_tree "$lpid"; wait "$lpid" 2>/dev/null; exit 130' INT TERM
  lim=$(kill_min "$leg"); latef="$DRILL_LOG_DIR/late-$leg.flag"; rm -f "$latef"
  ( while sleep "${DRILL_DISK_POLL:-30}"; do g=$(free_gb)
      if [ "$lim" != 0 ] && [ $(( $(date +%s) - t0 )) -ge $(( lim * 60 )) ]; then : > "$latef"; echo "== KILL TIME: leg $leg ran over $lim min: stopping it (pid $lpid)" | tee -a "$DRILL_LOG_DIR/leg-$leg.log"; kill_tree "$lpid"; break; fi
      if [ "$g" -lt "${DRILL_STOP_FREE_GB:-40}" ]; then : > "$stopf"; echo "== DISK GUARD: ${g} GB free is under ${DRILL_STOP_FREE_GB:-40} GB: stopping leg $leg (pid $lpid)" | tee -a "$DRILL_LOG_DIR/leg-$leg.log"; kill_tree "$lpid"; break; fi
    done ) & wd=$!
  wait "$lpid"; rc=$?
  pkill -P "$wd" 2>/dev/null; kill "$wd" 2>/dev/null; wait "$wd" 2>/dev/null; trap - INT TERM; exec 7>&-      # the clones are free again (a process the leg left behind keeps them held)
  [ -e "$stopf" ] && { rc=28; rm -f "$stopf"; }
  [ -e "$latef" ] && { rc=124; rm -f "$latef"; }
  echo "$(date '+%F %T') leg $leg end rc=$rc free=$(free_gb)GB" >> "$DRILL_LOG_DIR/disk.log"
  secs=$(( $(date +%s) - t0 ))
  if [ "$rc" = 0 ]; then bash "$HERE/leg_verdict.sh" "$leg" "$DRILL_LOG_DIR/leg-start-$leg.mark" || rc=1
  else bash "$HERE/leg_verdict.sh" "$leg" "$DRILL_LOG_DIR/leg-start-$leg.mark" >/dev/null || true; fi          # a red leg's skips are written too (skips-<leg>.txt); its rc stays
  # what it read must not have moved while it ran: the key again
  if [ "$SMOKE" = 0 ] && [ "$(keyof "$leg" 2>/dev/null)" != "$KEY" ]; then echo "== leg $leg: its inputs moved while it ran (key $KEY is no longer the key): it proves nothing"; [ "$rc" != 0 ] || rc=1; fi
  # the commits this leg ran on: a drill in stages is judged leg by leg against the final commits (stages.py judge)
  python3 "$HERE/stages.py" end "$DRILL_LOG_DIR" "$DRILL_ROOT" "$leg" "$rc" || { [ "$rc" != 0 ] || rc=1; }
  printf '%s\t%s\t%s\t%s\t%s\n' "$(date '+%F %T')" "$leg" "$KEY" "$rc" "$secs" >> "$JOURNAL"
  [ "$SMOKE" = 1 ] || python3 "$HERE/legkeys.py" record "$leg" "$KEY" "$rc" "$secs" "$DRILL_LOG_DIR/leg-$leg.log" "$REL $DRILL_LOG_DIR"
  python3 "$IDX/quick.py" metric --tier 3 --repository drishti-platform --lane "chain-$leg" --run-s "$secs" --rc "$rc" >/dev/null 2>&1 || true
  echo "== leg $leg end $(date '+%F %T') rc=$rc ${secs}s (log $DRILL_LOG_DIR/leg-$leg.log)"
  # after the rc is recorded: what the leg made and no later leg reads. A RED leg keeps its state (diagnosis, `--only` re-run) while the disk has room
  if [ "$rc" = 0 ] || [ "$(free_gb)" -lt "${DRILL_START_MIN_FREE_GB:-100}" ]; then python3 "$HERE/clean.py" leg "$leg" | tail -4 >> "$DRILL_LOG_DIR/clean.log" 2>&1; fi
  if [ "$rc" != 0 ]; then
    FAIL=1
    if [[ "$HARD_STOP" == *" $leg "* ]]; then echo "== leg $leg FAILED: the chain stops (every later leg builds on it)"; exit 1; fi
    [ "$KEEP" = 1 ] || { echo "== leg $leg FAILED: the chain stops (--keep-going continues)"; exit 1; }
    echo "== leg $leg FAILED (rc recorded, chain continues)"
  fi
done
# the chain is done when this run reaches its last enabled leg and every enabled leg has a green line for its key in the store (the legs may have run in separate invocations, --only)
chain_done() { local i all=(); for i in "${!LEGS[@]}"; do enabled "${LEGS[$i]}" && all+=("${LEGS[$i]}"); done
  python3 "$HERE/legkeys.py" verdict "${all[@]}" >/dev/null 2>&1 || return 1
  for i in "${!LEGS[@]}"; do enabled "${LEGS[$i]}" && last=$i; done; [ "$HI" -ge "$last" ]; }
if [ "$FAIL" = 0 ] && [ "$SMOKE" = 0 ] && chain_done; then python3 "$HERE/clean.py" chain-end | tail -3; fi    # a green whole chain: its Maven repository goes (a red one keeps it for --resume)
echo "$(date '+%F %T') chain end free=$(free_gb)GB failed=$FAIL" >> "$DRILL_LOG_DIR/disk.log"
echo "== chain end $(date '+%F %T') failed=$FAIL"; exit $FAIL
