#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg app1: the first application (Banking): tools/drill.py parts preflight..install, then two sides at once (release process R7): start, goldens and it in out/, and
# install, lake, console and browser in out/ui with an application home, settings folder and lake cache of its own; then the timing part alone, in out/.
# Banking's drill.py runs one at a time per out folder (its lock and journal there); stages.py and leg_verdict.sh read both.
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=app1; RED=0
# state: DRILL_APP1_STATE DRILL_APP1_M2
: "${DRILL_FW_M2:?DRILL_FW_M2 is not set: this leg copies it, and cp -a of an empty name copies the root folder}"
clean_building() { local d f; for d in "$@"; do [ -d "$d" ] || continue; for f in "$d"/*.building; do [ -d "$f" ] && { echo "removing stale lake build $f"; rm -rf -- "$f"; }; done; done; return 0; }
clean_building "$DRILL_APP1_LAKE_CACHE"      # its own cache only: the shared one has readers and builders (a builder removes a stale one itself, under its lock)
cd "$DRILL_APP1_HOME" || exit 2
# a release runs without the three Python risk samples (Banking works without them): their tests are left out and tests/it packs none; drill/samples.sh runs them nightly
export PYTEST_ADDOPTS='-m "not sample"'
export MAVEN_ARGS="${MAVEN_ARGS--o} -Ddrishti.samples=false"
export DRISHTI_LAKE_HASH; DRISHTI_LAKE_HASH=$(cd "$W" && python3 tools/drillkit/lake_cache.py hash)
export DRISHTI_RUPAKA_HOME=$DRILL_RUPAKA_HOME DRISHTI_FRAMEWORK=$DRILL_FW_HOME_APP1 DRISHTI_HOME=$DRILL_FW_HOME_APP1 DRISHTI_LOCAL_MAVEN_REPO=$DRILL_APP1_M2 DRISHTI_LAKE_CACHE=$DRILL_APP1_LAKE_CACHE
export DRISHTI_APP_HOME=$DRILL_APP1_STATE/app DRISHTI_ENVS=$DRILL_APP1_STATE/envs APP_TEST_APP_HOME=$DRILL_APP1_STATE/app; mkdir -p "$DRISHTI_APP_HOME" "$DRISHTI_ENVS" "$DRILL_APP1_STATE/out" "$DRILL_APP1_M2"
[ -d "$DRILL_APP1_M2/com" ] || cp -a "$DRILL_FW_M2/." "$DRILL_APP1_M2/"
SM=""; smoke && SM=1
D0="tools/drill.py --framework $DRILL_FW_HOME_APP1 --maven-repo $DRILL_APP1_M2 --tail $DRILL_RUPAKA_M2 ${DRILL_APP1_ARGS:-}"
D1="$D0 --out $DRILL_APP1_STATE/out"; DU="$D0 --out $DRILL_APP1_STATE/out/ui"
# the one shared lake of the console and browser tests, built (or found) before them: a build takes minutes, and a test's set-up may take five.
# Their own conftest names it (the application's business date and test data), so it is the lake they ask for
lake() { echo "== app1-lake start $(date '+%F %T')"; ( cd tests/console && "$DRISHTI_PYTHON" -c 'import conftest, var_stack; print(var_stack.shared_cache_folder())' ) || { echo "== app1-lake FAILED"; return 1; }; }
# drill.py refuses to start above the core count, and the load average still holds the legs that just ended: wait for it, DRILL_APP1_LOAD_WAITS times 10 s (30 minutes);
# a load that stays up is a red with its reason, never a start anyway
low_load() { local _ l; for _ in $(seq "${DRILL_APP1_LOAD_WAITS:-180}"); do l=$(cut -d' ' -f1 "${DRILL_LOADAVG:-/proc/loadavg}"); [ "${l%%.*}" -ge "$(nproc)" ] || return 0; sleep 10; done
  echo "== app1 LOAD: the load average stayed at $l, at or above the $(nproc) cores, for $(( ${DRILL_APP1_LOAD_WAITS:-180} * 10 / 60 )) minutes: $1 NOT started (rc recorded; go on with DRILL_APP1_ARGS=--resume once the machine is quiet)"; return 1; }
low_load "the leg" || exit 1
if [ -n "$SM" ]; then
  echo "== app1-smoke start $(date '+%F %T')"; python3 $D1 --resume --parts preflight,build,pack,install || RED=1
  export APP_TEST_RUPAKA=$DRILL_RUPAKA_HOME
  lake || RED=1
  T=$(first_py_test "$DRILL_APP1_HOME" tests/console); [ -n "$T" ] && { "$DRISHTI_PYTHON" -m pytest -q -rs -p no:cacheprovider "$T" > "$DRILL_APP1_STATE/out/smoke-console.log" 2>&1 && ran_tests "$DRILL_APP1_STATE/out/smoke-console.log" || { echo "== app1 smoke console test FAILED"; RED=1; }; } || { echo "== app1 smoke: no console test collected"; RED=1; }
  exit $RED
fi
echo "== app1-java start $(date '+%F %T')"; rm -f "$PL/app1-known-red.tsv"
# the build runs the unit tests of every module to the end (a red one does not hold back the next module); app1_reds.py then decides from the reports: only tests of the classes named in it may be red
MAVEN_ARGS="${MAVEN_ARGS:-} -Dmaven.test.failure.ignore=true" python3 $D1 --parts preflight,build && python3 "$(dirname "$(readlink -f "$0")")/../app1_reds.py" "$DRILL_APP1_HOME" "$PL/app1-known-red.tsv" \
  && low_load "pack and install" && python3 $D1 --parts pack,install || { RED=1; echo "== app1-java FAILED"; }
# both sides need the installed package: without it the leg ends here, and says so (a red of one side does not end the other)
ls "$DRISHTI_APP_HOME"/modules/banking-*.dmod > /dev/null 2>&1 || { echo "== app1 ENDS HERE: the package is not installed (pack and install did not run or failed), so goldens, it, lake, console and browser were NOT RUN. Go on with DRILL_APP1_ARGS=--resume"; exit 1; }
export APP_TEST_RUPAKA=$DRILL_RUPAKA_HOME DRISHTI_FIGURES_OUT="$DRILL_APP1_STATE/out/figures"          # the figures file (before-and-after tool) runs with only the output folder set: it writes the figures, no baseline to compare
# the Java side beside the UI side (one installed package each); this leg waits for both, and a stop of the leg ends them with its process tree
# the judge reads the integration tests' reports from the leg's own out folder: the build's target folder is removed after the leg (clean.py)
keep_reports() { local from=$DRILL_APP1_HOME/tests/it/target/surefire-reports to=$DRILL_APP1_STATE/out/it-reports; [ -d "$from" ] || return 0
  rm -rf -- "$to"; mkdir -p "$to"; find "$from" -maxdepth 1 -name 'TEST-*.xml' -exec cp -p -t "$to" {} +; }   # -p: the judge reads when each was written
( echo "== app1-it start $(date '+%F %T')"; rc=0; python3 $D1 --parts start,goldens,it || rc=1; keep_reports || rc=1
  [ "$rc" = 0 ] || { echo "== app1-it FAILED (rc recorded)"; exit 1; } ) & PJ=$!
# the UI side shares nothing it writes with the Java side: its own application home (the package installed again there), settings folder and lake cache
( UI=$DRILL_APP1_STATE/ui; mkdir -p "$DRILL_APP1_STATE/out/ui" "$UI/app" "$UI/envs" "$UI/lake-cache"; clean_building "$UI/lake-cache"
  export DRISHTI_APP_HOME=$UI/app APP_TEST_APP_HOME=$UI/app DRISHTI_ENVS=$UI/envs DRISHTI_LAKE_CACHE=$UI/lake-cache
  low_load "the UI side's install" || exit 1
  python3 $DU --parts install || { echo "== app1-ui install FAILED"; exit 1; }
  export DRISHTI_MODULES_HOME=$UI/app/modules   # the lake is built with the application's installed modules, not the clone of the domain modules (drill.env)
  lake || exit 1
  low_load "the console side" || exit 1
  echo "== app1-console start $(date '+%F %T')"; timeout "$DRILL_APP1_CONSOLE_TIMEOUT" python3 $DU --parts console,browser || { echo "== app1-console FAILED (rc recorded)"; exit 1; } ) || RED=1
wait "$PJ" || RED=1
# the timing group asserts time: alone, after both sides, on a quiet machine (Banking's timing part; its reports apart from the integration tests')
echo "== app1-timing start $(date '+%F %T')"; { low_load "the timing part" && python3 $D1 --parts timing; } || { RED=1; echo "== app1-timing FAILED (rc recorded)"; }
exit $RED
