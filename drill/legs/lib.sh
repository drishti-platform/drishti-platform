# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# sourced by the legs of drill/chain.sh (p1b, on, ai, cluster, extras); chain.sh has sourced drill/drill.env with every variable exported. Never touches ~/drishti-envs: every leg has its own settings folder (DRISHTI_ENVS + --envs-dir).
case "$-" in *e*) ;; esac
: "${DRILL_BENCH_ROOT:?run the legs through drill/chain.sh (it loads drill/drill.env)}" "${DRILL_ROOT:?DRILL_ROOT is not set}"
B=$DRILL_BENCH_ROOT; D=$DRILL_LOG_DIR; PL=$D/proof-legs; ST=$DRILL_STATE; mkdir -p "$PL" "$ST" "$TMPDIR"
W=$DRILL_ROOT/drishti
export DRISHTI_TOKEN_SECRET=drishti-dev-only-token-secret-change-me-0123456789    # the DEV secret (doctor needs it to run the application check)
export DRISHTI_SESSION_SECRET=drishti-dev-only-session-secret-change-me-0123456789
# the caller's settings overrides (DRISHTI_<SECTION>__<KEY>, e.g. DRISHTI_CONSOLE__PLUGINS__DIRS of an installed application) are not a leg's: a leg's
# settings come from its own settings file. B07: an i10b console plugin named here crashed every console of the chain.
for _v in $(compgen -e | grep -E '^DRISHTI_[A-Z0-9_]*__'); do unset "$_v"; echo "leg: removed from the environment: $_v"; done; unset _v
say() { echo "[$1] $(date +%T) ${*:2}" | tee -a "$PL/$LEG.transcript"; }
chk() { local what=$1; shift; if "$@" >> "$PL/$LEG.transcript" 2>&1; then say OK "$what"; else say FAIL "$what (rc $?)"; RED=1; fi; }
# the shared demo lake of the drill (built by the framework leg's gate; the hash is the one of the drill checkout)
shared_lake() { ( cd "$W" && export DRISHTI_LAKE_HASH=${DRISHTI_LAKE_HASH:-$(python3 tools/drillkit/lake_cache.py hash)} && python3 tools/drillkit/lake_cache.py shared ); }
wait_up() { local url=$1 n=${2:-180}; for _ in $(seq "$n"); do curl -s -o /dev/null -m 3 "$url" && return 0; sleep 2; done; return 1; }
# ports_free PORT...: 0 when nobody listens; else a FAIL naming the listening PIDs (stop them by exact PID; a leg never kills)
ports_free() { local p pids; for p in "$@"; do pids=$(ss -ltnpH "( sport = :$p )" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u | tr '\n' ' ')
  if ss -ltnH "( sport = :$p )" 2>/dev/null | grep -q .; then say FAIL "port $p is in use (pid ${pids:-unknown}): stop it by PID first"; return 1; fi; done; }
# one server + console from a home copy: start_one HOME ENVS DATA PORT CPORT [extra start args]; stop_one ENVS DATA
start_one() { local H=$1 E=$2 DD=$3 P=$4 C=$5; shift 5; ports_free "$P" "$C" || return 1; rm -rf "$E" "$DD"; mkdir -p "$E" "$DD"; export DRISHTI_ENVS=$E; ( cd "$H" || exit 2
  LAKE=$(shared_lake) || { say FAIL "the shared lake is not built"; exit 1; }
  python3 tools/drishti.py setup drishti --envs-dir "$E" --home "$H" --data-dir "$DD" >> "$PL/$LEG.transcript" 2>&1 || { say FAIL "setup"; exit 1; }
  DRISHTI_MODULES_HOME="$H/modules" DRISHTI_DELTA_ROOT="$LAKE" python3 tools/drishti.py --settings "$E/dev.ini" start all --demo --background --home "$H" --data-dir "$DD" --server-port "$P" --console-port "$C" "$@" >> "$PL/$LEG.transcript" 2>&1 ) || { stop_one "$H" "$E" "$DD"; return 1; }
  wait_up "http://127.0.0.1:$P/actuator/health" 240 || { stop_one "$H" "$E" "$DD"; return 1; }; }
stop_one() { ( cd "$1" && DRISHTI_ENVS=$2 python3 tools/drishti.py --settings "$2/dev.ini" stop all --data-dir "$3" >> "$PL/$LEG.transcript" 2>&1 ); }
errors() { cat "$1"/logs/*.log 2>/dev/null | grep -c " ERROR "; }
# a dev-admin bearer token (HS256, the dev secret): export DRISHTI_TOKEN for the CLI and TOKH for curl
mint() { export DRISHTI_TOKEN=$(cd "$W" && python3 -c "import sys;sys.path.insert(0,'tools/launch');import clusterctl,os;print(clusterctl.token('drishti-dev-admin',os.environ['DRISHTI_TOKEN_SECRET'],3000))"); TOKH="Authorization: Bearer $DRISHTI_TOKEN"; }
# --- smoke (chain.sh --smoke exports DRILL_SMOKE=1): every leg runs, each part with ONE test; a part that ran no test is red, never a skip
smoke() { [ "${DRILL_SMOKE:-0}" = 1 ]; }
first_java_test() { find "$1" -path '*/src/test/java/*' -name '*Test.java' 2>/dev/null | sort | while read -r f; do grep -q 'containers' "$f" || echo "$f"; done | head -1 | sed 's#.*/##; s#\.java$##'; }   # a containers-tagged test is not run in the default profile
first_py_test() { local d=$1 o t; shift; o=$( cd "$d" && "$DRISHTI_PYTHON" -m pytest --co -q -p no:cacheprovider "$@" 2>&1 ); t=$(grep '::' <<< "$o" | grep -v '^ERROR' | head -1)
  [ -n "$t" ] && echo "$t" || { echo "no test collected in $d $*, pytest says:" >&2; tail -5 <<< "$o" | cut -c1-600 >&2; }; }      # the reason goes to the leg's log
ran_tests() { grep -Eq "Tests run: [1-9]|[1-9][0-9]* passed" "$1"; }      # a log that shows at least one test passed
# home_git HOME CHECKOUT SHA: HOME/.git at SHA with the checkout's objects borrowed (alternates) and the index read from the commit; the files stay as copied.
# The checkout's tags come too (refs only: the objects are borrowed), so a test that asks for a release tag (the upgrade counts ask for v2.9.11.i_2_3) finds it
home_git() { local h=$1 w=$2 sha=$3; rm -rf "$h/.git"; git -c init.defaultBranch=home init -q "$h" || return 1
  echo "$(git -C "$w" rev-parse --path-format=absolute --git-common-dir)/objects" > "$h/.git/objects/info/alternates" || return 1
  git -C "$h" fetch -q --no-tags "$w" 'refs/tags/*:refs/tags/*' || return 1
  git -C "$h" update-ref HEAD "$sha" && git -C "$h" reset -q && [ "$(git -C "$h" rev-parse HEAD)" = "$sha" ]; }
# keep_apidocs DIR / put_apidocs DIR: the API Javadoc of the checkout (<module>/target/reports/apidocs, read by the framework's N-tools part: tools/api_docs.py
# check-java) moved aside under DIR and back, around a build that cleans the modules it builds (build sdk --framework), so a rerun of that part finds it
keep_apidocs() { local k=$1 d; rm -rf "$k"; mkdir -p "$k" || return 1; ( cd "$W" && find . \( -path ./data -o -path ./.git \) -prune -o -type d -path '*/target/reports/apidocs' -print -prune ) > "$k/list" || return 1
  while IFS= read -r d; do mkdir -p "$k/$(dirname "$d")" && mv "$W/$d" "$k/$d" || return 1; done < "$k/list"; }
put_apidocs() { local k=$1 d; [ -f "$k/list" ] || return 0; while IFS= read -r d; do [ -d "$k/$d" ] || continue; mkdir -p "$W/$(dirname "$d")"; rm -rf "${W:?}/$d"; mv "$k/$d" "$W/$d" || return 1; done < "$k/list"; rm -rf "$k"; }
