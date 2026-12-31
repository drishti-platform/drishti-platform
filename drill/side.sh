#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# The side parts of the release drill: each belongs to ONE repository and no leg runs it. A part with a green run on the commit the drill
# clone holds is COUNTED, not run again; a part whose repository moved runs. Sourced environment: DRILL_SITE_ENV, then drill/drill.env (as chain.sh).
#   drill/side.sh --release i12 [--plan]                 every part: "counted ..." or "run ..."; without --plan the parts to run are run, one after another, through heavy.sh
#   drill/side.sh --release i12 --only PART              one part (run even when counted)
#   drill/side.sh --counted PART                         for a leg (environment already loaded): prints the record and rc 0 when the part is counted, else rc 1
#   drill/side.sh --deferred PART                        for a leg: prints the reason and rc 0 when drill/deferred.tsv puts the part off for DRILL_RELEASE or DRILL_ROOM_RELEASE
# A deferred part is not run with the others (--only PART still runs it) and no verdict waits for it.
# Counted results: DRILL_COUNTED (drill.env: logs/<release>/counted.tsv), tab-separated: part, commit (10 characters or more), rc, log file. Only rc 0, a commit that is the clone's HEAD and a
# log that exists and is not empty count. A part run here appends its own line. A run on an EARLIER commit counts only when the line has two more fields, the commit that ran and the one
# file that changed since: git must name exactly that file between the two commits (a release step that writes one record after the proof), nothing more and nothing less.
#   elements         drishti-elements   tools/run_tests.py, then the census (0 differences)
#   engines-python   drishti-engines    the Python worker's tests and the capacity planner copy (reads DRISHTI_HOME)
#   lake-containers  drishti-lake       the PostgreSQL and Aerospike containers part and the parity kit (over 25 minutes under load: in no leg; not counted, it runs alone, after the drill)
#   api-pins         drishti-api        the API's build against the Rachana and Lake versions this release ships
# Beside a running drill (its systemd unit is active) a part waits: until the unit's app1 leg has written `== app1-console start` (by then the framework leg's pre-flight, which refuses a
# held heavy slot and a foreign JVM, is long past, and app1's load guard too) and until the load is under DRILL_SIDE_MAX_LOAD (default 12). When the drill ends, what is left runs at once.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"; PARTS=(elements engines-python lake-containers api-pins)
repo_of() { case "$1" in elements) echo drishti-elements;; engines-python) echo drishti-engines;; lake-containers) echo drishti-lake;; api-pins) echo drishti-api;; *) return 1;; esac; }
counted() {   # PART: the record, or rc 1
  local f=$DRILL_COUNTED head p c rc log; head=$(git -C "$DRILL_ROOT/$(repo_of "$1")" rev-parse HEAD 2>/dev/null) || return 1; [ -f "$f" ] || return 1
  while IFS=$'\t' read -r p c rc log ran file _; do
    [ "$p" = "$1" ] && [ "$rc" = 0 ] && [ ${#c} -ge 10 ] && [ "${head#"$c"}" != "$head" ] && [ -s "$log" ] || continue
    [ -n "${ran:-}" ] || { echo "$1 rc 0 on ${c:0:10}, log $log"; return 0; }
    [ ${#ran} -ge 10 ] && [ -n "${file:-}" ] && [ "$(git -C "$DRILL_ROOT/$(repo_of "$1")" diff --name-only "$ran" "$head" 2>/dev/null)" = "$file" ] \
      && { echo "$1 rc 0 on ${ran:0:10}, log $log; ${c:0:10} differs from it in $file alone"; return 0; }
  done < "$f"; return 1; }
deferred() { python3 "$HERE/deferred.py" "$1" "${DRILL_RELEASE:-}" "${DRILL_ROOM_RELEASE:-}"; }
[ "${1:-}" != --deferred ] || { deferred "${2:?--deferred needs a part}"; exit; }
[ "${1:-}" != --counted ] || { counted "${2:?--counted needs a part}"; exit; }
REL="${DRILL_RELEASE:-}"; PLAN=0; ONLY=""
while [ $# -gt 0 ]; do case "$1" in --release) REL=${2:?}; shift;; --plan) PLAN=1;; --only) ONLY=${2:?}; shift;; *) echo "side: unknown option $1" >&2; exit 3;; esac; shift; done
[ -n "$REL" ] || { echo "side: --release is required" >&2; exit 3; }
[ -z "$ONLY" ] || repo_of "$ONLY" >/dev/null || { echo "side: no part $ONLY (parts: ${PARTS[*]})" >&2; exit 3; }
export DRILL_RELEASE=$REL; set -a; . "${DRILL_SITE_ENV:?DRILL_SITE_ENV is not set}" || exit 3; . "${DRILL_ENV_FILE:-$HERE/drill.env}" || exit 3; set +a
D=$DRILL_LOG_DIR/side; HV=${XDG_CACHE_HOME}/drishti-lanes/heavy.sh; export HEAVY_TIMEOUT=100m; M="-Dmaven.repo.local=$DRISHTI_LOCAL_MAVEN_REPO"; R=$DRILL_ROOT; RED=0
pom() { sed -n "s/.*<$2>\(.*\)<\/$2>.*/\1/p" "$R/$1" | head -1; }
do_part() { case "$1" in
  elements) ( cd "$R/drishti-elements" && env -u DRISHTI_RACHANA_HOME "$HV" "$DRISHTI_PYTHON" tools/run_tests.py -n 4 && "$DRISHTI_PYTHON" tools/elements/census.py check );;
  engines-python) ( cd "$R/drishti-engines" && DRISHTI_HOME=$R/drishti DRISHTI_WORKER_LIB=$R/drishti-api/java/engine-host/src/main/resources/com/ash/drishtiplatform/api/engine/host/process \
      "$HV" "$DRISHTI_PYTHON" -m pytest -q -rs -p no:cacheprovider python/worker/tests tools/test_capacity_planner_copy.py );;
  lake-containers) ( cd "$R/drishti-lake" && "$HV" python3 tools/ci/check.py --skip-build --containers && "$HV" python3 tools/tck/tck.py --containers --stores postgres,aerospike --out "$D/lake-containers-kit.jsonl" );;
  api-pins) local x=$TMPDIR/api-pins-$REL rc; rm -rf "$x"; mkdir -p "$x"; git -C "$R/drishti-api" archive HEAD | tar -x -C "$x"      # a copy: the property override changes no file of the clone
    ( cd "$x/java" && "$HV" ./mvnw -B -o -fae clean verify -Drachana.api.version="$(pom drishti/pom.xml drishti.rachana.version)" -Drachana.version="$(pom drishti/pom.xml drishti.rachana.version)" \
      -Dlake.version="$(pom drishti/pom.xml drishti.lake.version)" "$M" ); rc=$?; rm -rf "$x"; return $rc;;
esac; }
UNITS=${DRILL_UNITS:-"drishti-drill* drishti-rehearsal* i[0-9]*-drill* i[0-9]*-rehearsal*"}       # the unit names heavy.sh holds jobs back for
drill_on() { local u; set -f; u=$(systemctl --user list-units --state=active --plain --no-legend $UNITS 2>/dev/null); set +f; [ -n "$u" ]; }
app1_console() { local f m=$DRILL_LOG_DIR/parallel-start.mark; for f in "$DRILL_LOG_DIR/apps/leg-app1.log" "$DRILL_LOG_DIR/leg-app1.log"; do
  [ -f "$f" ] && { [ ! -e "$m" ] || [ "$f" -nt "$m" ]; } && grep -q '^== app1-console start' "$f" && return 0; done; return 1; }
load_ok() { awk -v m="${DRILL_SIDE_MAX_LOAD:-12}" '{exit !($1 < m)}' "${DRILL_LOADAVG:-/proc/loadavg}"; }
wait_turn() { local why last=""; while drill_on; do
    if [ "$1" = lake-containers ]; then why="it runs alone on the machine, after the drill"; elif ! app1_console; then why="app1 has not started its console part"; elif ! load_ok; then why="the load is not under ${DRILL_SIDE_MAX_LOAD:-12}"; else return 0; fi
    [ "$why" = "$last" ] || echo "== side $1 waits: $why ($(date '+%F %T'))"; last=$why; sleep "${DRILL_SIDE_POLL:-30}"; done; }
[ "$PLAN" = 1 ] || mkdir -p "$D" "$(dirname "$DRILL_COUNTED")"
for p in "${PARTS[@]}"; do
  [ -z "$ONLY" ] || [ "$ONLY" = "$p" ] || continue
  head=$(git -C "$R/$(repo_of "$p")" rev-parse HEAD 2>/dev/null) || { echo "== side $p: NO CHECKOUT $R/$(repo_of "$p")"; RED=1; continue; }
  if [ -z "$ONLY" ] && c=$(counted "$p"); then echo "== side counted: $c"; continue; fi
  if [ -z "$ONLY" ] && why=$(deferred "$p"); then echo "== side deferred: $p ($why)"; continue; fi
  [ "$PLAN" = 0 ] || { echo "== side run: $p on ${head:0:10}"; continue; }
  wait_turn "$p"
  echo "== side $p start $(date '+%F %T')"; do_part "$p" > "$D/$p.log" 2>&1; rc=$?
  printf '%s\t%s\t%s\t%s\n' "$p" "$head" "$rc" "$D/$p.log" >> "$DRILL_COUNTED"
  echo "== side $p end $(date '+%F %T') rc=$rc (log $D/$p.log)"; [ "$rc" = 0 ] || RED=1
done
exit $RED
