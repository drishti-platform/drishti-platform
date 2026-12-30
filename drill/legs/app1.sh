#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg app1: the first application (Banking): tools/drill.py parts preflight..install, then two sides at once (release process R7): start, goldens and it in out/, the
# lake, console and browser in out/ui. Banking's drill.py runs one at a time per out folder (its lock and journal there); stages.py and leg_verdict.sh read both.
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=app1; RED=0
# state: DRILL_APP1_STATE DRILL_APP1_M2
: "${DRILL_FW_M2:?DRILL_FW_M2 is not set: this leg copies it, and cp -a of an empty name copies the root folder}"
clean_building() { local d f; for d in "$@"; do [ -d "$d" ] || continue; for f in "$d"/*.building; do [ -d "$f" ] && { echo "removing stale lake build $f"; rm -rf -- "$f"; }; done; done; return 0; }
clean_building "$DRISHTI_LAKE_CACHE" "$DRILL_APP1_LAKE_CACHE"
cd "$DRILL_APP1_HOME" || exit 2
export DRISHTI_LAKE_HASH; DRISHTI_LAKE_HASH=$(cd "$W" && python3 tools/drillkit/lake_cache.py hash)
export DRISHTI_RUPAKA_HOME=$DRILL_RUPAKA_HOME DRISHTI_FRAMEWORK=$DRILL_FW_HOME_APP1 DRISHTI_HOME=$DRILL_FW_HOME_APP1 DRISHTI_LOCAL_MAVEN_REPO=$DRILL_APP1_M2 DRISHTI_LAKE_CACHE=$DRILL_APP1_LAKE_CACHE
export DRISHTI_APP_HOME=$DRILL_APP1_STATE/app DRISHTI_ENVS=$DRILL_APP1_STATE/envs APP_TEST_APP_HOME=$DRILL_APP1_STATE/app; mkdir -p "$DRISHTI_APP_HOME" "$DRISHTI_ENVS" "$DRILL_APP1_STATE/out" "$DRILL_APP1_M2"
[ -d "$DRILL_APP1_M2/com" ] || cp -a "$DRILL_FW_M2/." "$DRILL_APP1_M2/"
SM=""; smoke && SM=1
D0="tools/drill.py --framework $DRILL_FW_HOME_APP1 --maven-repo $DRILL_APP1_M2 --tail $DRILL_RUPAKA_M2 ${DRILL_APP1_ARGS:-}"
D1="$D0 --out $DRILL_APP1_STATE/out"; DU="$D0 --out $DRILL_APP1_STATE/out/ui"
# the one shared lake of the console and browser tests, built (or found) before them: a build takes minutes, and a test's set-up may take five.
# Their own conftest names it (the application's business date and test data), so it is the lake they ask for
lake() { echo "== app1-lake start $(date '+%F %T')"; ( cd tests/console && "$DRISHTI_PYTHON" -c 'import conftest, var_stack; print(var_stack.shared_cache_folder())' ) || { echo "== app1-lake FAILED"; RED=1; }; }
# drill.py refuses to start above the core count, and the load average still holds the legs that just ended: wait for it (at most 10 minutes; then drill.py judges)
low_load() { local _; for _ in $(seq "${DRILL_APP1_LOAD_WAITS:-60}"); do [ "$(cut -d. -f1 "${DRILL_LOADAVG:-/proc/loadavg}")" -ge "$(nproc)" ] || break; sleep 10; done; }
low_load
if [ -n "$SM" ]; then
  echo "== app1-smoke start $(date '+%F %T')"; python3 $D1 --resume --parts preflight,build,pack,install || RED=1
  export APP_TEST_RUPAKA=$DRILL_RUPAKA_HOME
  lake
  T=$(first_py_test "$DRILL_APP1_HOME" tests/console); [ -n "$T" ] && { "$DRISHTI_PYTHON" -m pytest -q -rs -p no:cacheprovider "$T" > "$DRILL_APP1_STATE/out/smoke-console.log" 2>&1 && ran_tests "$DRILL_APP1_STATE/out/smoke-console.log" || { echo "== app1 smoke console test FAILED"; RED=1; }; } || { echo "== app1 smoke: no console test collected"; RED=1; }
  exit $RED
fi
echo "== app1-java start $(date '+%F %T')"; rm -f "$PL/app1-known-red.tsv"
# the build runs the unit tests of every module to the end (a red one does not hold back the next module); app1_reds.py then decides from the reports: only tests of the classes named in it may be red
MAVEN_ARGS="${MAVEN_ARGS:-} -Dmaven.test.failure.ignore=true" python3 $D1 --parts preflight,build && python3 "$(dirname "$(readlink -f "$0")")/../app1_reds.py" "$DRILL_APP1_HOME" "$PL/app1-known-red.tsv" \
  && low_load && python3 $D1 --parts pack,install || { RED=1; echo "== app1-java FAILED"; }
# both sides need the installed package: without it the leg ends here, and says so (a red of one side does not end the other)
ls "$DRISHTI_APP_HOME"/modules/banking-*.dmod > /dev/null 2>&1 || { echo "== app1 ENDS HERE: the package is not installed (pack and install did not run or failed), so goldens, it, lake, console and browser were NOT RUN. Go on with DRILL_APP1_ARGS=--resume"; exit 1; }
export APP_TEST_RUPAKA=$DRILL_RUPAKA_HOME DRISHTI_FIGURES_OUT="$DRILL_APP1_STATE/out/figures"          # the figures file (before-and-after tool) runs with only the output folder set: it writes the figures, no baseline to compare
mkdir -p "$DRILL_APP1_STATE/out/ui"
# the Java side beside the lake, console and browser (one lake, one installed package); this leg waits for it, and a stop of the leg ends it with the leg's process tree
( echo "== app1-it start $(date '+%F %T')"; python3 $D1 --parts start,goldens,it || { echo "== app1-it FAILED (rc recorded)"; exit 1; } ) & PJ=$!
lake
echo "== app1-console start $(date '+%F %T')"; timeout "$DRILL_APP1_CONSOLE_TIMEOUT" python3 $DU --parts console,browser || { RED=1; echo "== app1-console FAILED (rc recorded)"; }
wait "$PJ" || RED=1
exit $RED
