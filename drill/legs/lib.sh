# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# sourced by the legs of drill/chain.sh (p1b, on, ai, cluster, extras); chain.sh has sourced drill/drill.env with every variable exported. Never touches ~/drishti-envs: every leg has its own settings folder (DRISHTI_ENVS + --envs-dir).
case "$-" in *e*) ;; esac
: "${DRILL_BENCH_ROOT:?run the legs through drill/chain.sh (it loads drill/drill.env)}" "${DRILL_ROOT:?DRILL_ROOT is not set}" "${DRILL_FW_M2:?DRILL_FW_M2 is not set: a leg copies it, and cp -a of an empty name copies the root folder}"
B=$DRILL_BENCH_ROOT; D=$DRILL_LOG_DIR; PL=$D/proof-legs; ST=$DRILL_STATE; mkdir -p "$PL" "$ST" "$TMPDIR"
W=$DRILL_ROOT/drishti
export DRISHTI_TOKEN_SECRET=drishti-dev-only-token-secret-change-me-0123456789    # the DEV secret (doctor needs it to run the application check)
export DRISHTI_SESSION_SECRET=drishti-dev-only-session-secret-change-me-0123456789
say() { echo "[$1] $(date +%T) ${*:2}" | tee -a "$PL/$LEG.transcript"; }
chk() { local what=$1; shift; if "$@" >> "$PL/$LEG.transcript" 2>&1; then say OK "$what"; else say FAIL "$what (rc $?)"; RED=1; fi; }
# the shared demo lake of the drill (built by the framework leg's gate; the hash is the one of the drill checkout)
shared_lake() { ( cd "$W" && export DRISHTI_LAKE_HASH=${DRISHTI_LAKE_HASH:-$(python3 tools/drillkit/lake_cache.py hash)} && python3 tools/drillkit/lake_cache.py shared ); }
wait_up() { local url=$1 n=${2:-180}; for _ in $(seq "$n"); do curl -s -o /dev/null -m 3 "$url" && return 0; sleep 2; done; return 1; }
# one server + console from a home copy: start_one HOME ENVS DATA PORT CPORT [extra start args]; stop_one ENVS DATA
start_one() { local H=$1 E=$2 DD=$3 P=$4 C=$5; shift 5; rm -rf "$E" "$DD"; mkdir -p "$E" "$DD"; export DRISHTI_ENVS=$E; ( cd "$H" || exit 2
  LAKE=$(shared_lake) || { say FAIL "the shared lake is not built"; exit 1; }
  python3 tools/drishti.py setup drishti --envs-dir "$E" --home "$H" --data-dir "$DD" >> "$PL/$LEG.transcript" 2>&1 || { say FAIL "setup"; exit 1; }
  DRISHTI_DELTA_ROOT="$LAKE" python3 tools/drishti.py --settings "$E/dev.ini" start all --demo --background --home "$H" --data-dir "$DD" --server-port "$P" --console-port "$C" "$@" >> "$PL/$LEG.transcript" 2>&1 ) || return 1
  wait_up "http://127.0.0.1:$P/actuator/health" 240; }
stop_one() { ( cd "$1" && DRISHTI_ENVS=$2 python3 tools/drishti.py --settings "$2/dev.ini" stop all --data-dir "$3" >> "$PL/$LEG.transcript" 2>&1 ); }
errors() { cat "$1"/logs/*.log 2>/dev/null | grep -c " ERROR "; }
# a dev-admin bearer token (HS256, the dev secret): export DRISHTI_TOKEN for the CLI and TOKH for curl
mint() { export DRISHTI_TOKEN=$(cd "$W" && python3 -c "import sys;sys.path.insert(0,'tools/launch');import clusterctl,os;print(clusterctl.token('drishti-dev-admin',os.environ['DRISHTI_TOKEN_SECRET'],3000))"); TOKH="Authorization: Bearer $DRISHTI_TOKEN"; }
# --- smoke (chain.sh --smoke exports DRILL_SMOKE=1): every leg runs, each part with ONE test; a part that ran no test is red, never a skip
smoke() { [ "${DRILL_SMOKE:-0}" = 1 ]; }
first_java_test() { find "$1" -path '*/src/test/java/*' -name '*Test.java' 2>/dev/null | sort | head -1 | sed 's#.*/##; s#\.java$##'; }
first_py_test() { local d=$1; shift; ( cd "$d" && "$DRISHTI_PYTHON" -m pytest --co -q -p no:cacheprovider "$@" 2>/dev/null | grep '::' | head -1 ); }
ran_tests() { grep -Eq "Tests run: [1-9]|[1-9][0-9]* passed" "$1"; }      # a log that shows at least one test passed
