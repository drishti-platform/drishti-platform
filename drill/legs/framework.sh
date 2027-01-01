#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg framework: the framework's own drill (tools/drill.sh), one run. DRILL_FW_MODE: --full (default), --resume, or words for some parts (--parts=N-java,O-java --resume: there only what has not passed at this commit). The framework drill is the owner of its parts, journal and -rs.
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=framework
# makes: DRILL_FW_M2 DRILL_FW_LIB
# state: DRILL_FW_DRILL_STATE
cd "$W" || exit 2
if smoke; then
  # fresh clones hold no built framework and no lake: both are made once, or the smoke proves nothing beyond this leg (homes copies the install, every later leg starts from it)
  if [ -z "$(compgen -G "$W/lib/drishti-server-*-exec.jar")" ]; then echo "== smoke framework build all $(date '+%F %T')"
    python3 tools/drishti.py build all > "$PL/smoke-framework-build.log" 2>&1 || { echo "== smoke framework build all FAILED ($PL/smoke-framework-build.log)"; exit 1; }; fi
  echo "== smoke framework shared lake $(date '+%F %T')"; shared_lake > "$PL/smoke-framework-lake.log" 2>&1 || { echo "== smoke framework shared lake FAILED ($PL/smoke-framework-lake.log)"; exit 1; }
  RED=0; T=$(first_java_test "$W/kernel/drishti-server"); echo "== smoke framework java $T"
  ./mvnw -B -o -fae test -pl kernel/drishti-server -am -Dtest="$T" -Dsurefire.failIfNoSpecifiedTests=false -Dmaven.repo.local="$DRISHTI_LOCAL_MAVEN_REPO" -Ddrishti.engines.home="$DRISHTI_ENGINES_HOME" > "$PL/smoke-framework-java.log" 2>&1 && ran_tests "$PL/smoke-framework-java.log" || { echo "== smoke framework java FAILED"; RED=1; }
  for d in drishti-console/tests tools/tests; do [ -d "$W/$d" ] || continue; T=$(first_py_test "$W" "$d"); [ -n "$T" ] || { echo "== smoke framework $d: nothing collected"; RED=1; continue; }
    echo "== smoke framework $d $T"; "$DRISHTI_PYTHON" -m pytest -q -rs -p no:cacheprovider "$T" > "$PL/smoke-framework-$(basename "$(dirname "$d")").log" 2>&1 && ran_tests "$PL/smoke-framework-$(basename "$(dirname "$d")").log" || { echo "== smoke framework $d FAILED"; RED=1; }; done
  exit $RED
fi
# the N-tools part checks the API Javadoc (api_docs.py check-java): the framework's modules AND drishti-api's, whose Javadoc the gate's build (-P api-docs) does not make
# (it builds the framework only) and a resume skips the gate: build both first, every mode, with the code of drill_ready.py (one way)
"$DRISHTI_PYTHON" "$(dirname "$(readlink -f "$0")")/../drill_ready.py" --only-api-javadoc --src "$DRILL_ROOT" --out "$PL/api-javadoc" --m2 "$DRISHTI_LOCAL_MAVEN_REPO" > "$PL/api-javadoc.log" 2>&1 || { echo "== api Javadoc build FAILED (see $PL/api-javadoc.log)"; exit 1; }
# the release's known reds of the gate's tools quick checks, with the figures it accepted (drishti tools/drillkit/known_checks.py)
K="$(dirname "$(readlink -f "$0")")/../known-checks-$DRILL_RELEASE.txt"; [ -f "$K" ] && export DRILL_KNOWN_CHECKS="$K"
read -ra MODE <<< "${DRILL_FW_MODE:---full}"
# what passed only on a repeat, or after a page reload, stays green but is kept for the judge (stages.py): the lines this run adds to the drill's flakes.log
F=$DRILL_FW_DRILL_STATE/flakes.log; had=$(cat "$F" 2>/dev/null | wc -l)
[[ "${DRILL_FW_MODE:---full}" != --full ]] || rm -f "$PL/framework-repeats.txt"      # a resumed run adds to what its first run kept
tools/drill.sh "${MODE[@]}" --no-push --keep-going --mask-indexer; rc=$?
[ -f "$F" ] && tail -n "+$((had + 1))" "$F" >> "$PL/framework-repeats.txt"
# the verdict is also the journal's (every test's last line at this commit), never the drill's exit code alone: a test that failed and a run of no test are red
python3 "$(dirname "$(readlink -f "$0")")/../testlog.py" red --journal "$W/data/drill/journal.jsonl" --commit "$(git rev-parse HEAD)" || rc=1
exit $rc
