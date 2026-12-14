#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg app2: the second application (Genomics): build, install, start test, integration tests, Python tests. Every step runs; the leg's rc is red when any failed.
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=app2; RED=0
cd "$DRILL_APP2_HOME" || exit 2
export DRISHTI_FRAMEWORK=$DRILL_FW_HOME_APP2 DRISHTI_HOME=$DRILL_FW_HOME_APP2 DRISHTI_LOCAL_MAVEN_REPO=$DRILL_APP2_M2; unset JAVA_TOOL_OPTIONS
GV=-Ddrishti.framework.version=$(basename "$(ls "$DRILL_FW_HOME_APP2"/lib/drishti-server-*-exec.jar | head -1)" | sed -n 's/^drishti-server-\(.*\)-exec\.jar$/\1/p')     # the copied m2's module-parent placeholder is "unset-run-the-sdk-build" without it
[ -d "$DRILL_APP2_M2/com" ] || { mkdir -p "$DRILL_APP2_M2"; cp -a "$DRILL_FW_M2/." "$DRILL_APP2_M2/"; }
mkdir -p "$DRILL_APP2_STATE/app" "$DRILL_APP2_STATE/envs"; export DRISHTI_ENGINES_BUILD="$DRILL_APP2_ENGINE_BUILD" DRISHTI_APP_HOME=$DRILL_APP2_STATE/app DRISHTI_ENVS=$DRILL_APP2_STATE/envs
step() { local n=$1; shift; echo "== app2-$n start $(date '+%F %T')"; "$@"; local rc=$?; echo "== app2-$n end $(date '+%F %T') rc=$rc"; [ $rc = 0 ] || RED=1; }
if smoke; then
  step install python3 tools/app.py install --app-home "$DRILL_APP2_STATE/app" --envs "$DRILL_APP2_STATE/envs" --engines-build "$DRILL_APP2_ENGINE_BUILD"
  step start timeout 5m "$DRISHTI_PYTHON" -m pytest -q -rs -p no:cacheprovider tests/test_start.py
  T=$(first_py_test . tests/loaders tests/tools tests/console tests/framework); step python timeout 10m "$DRISHTI_PYTHON" -m pytest -q -rs -p no:cacheprovider "${T:?no python test collected}"
  exit $RED
fi
step build timeout "$DRILL_APP2_TIMEOUT" python3 tools/fw.py mvn -Dmaven.repo.local.tail="$DRILL_FW_M2" $GV clean verify
step install python3 tools/app.py install --app-home "$DRILL_APP2_STATE/app" --envs "$DRILL_APP2_STATE/envs" --engines-build "$DRILL_APP2_ENGINE_BUILD"
step start timeout 5m "$DRISHTI_PYTHON" -m pytest -q -rs -p no:cacheprovider tests/test_start.py
REV=$(sed -n 's/.*-Drevision=\([^ ]*\).*/\1/p' .mvn/maven.config | head -1)
step it timeout "$DRILL_APP2_TIMEOUT" mvn -f tests/it/pom.xml -s "$DRISHTI_FRAMEWORK/sdk/settings.xml" -Drevision="$REV" $GV -Ddrishti.framework="$DRISHTI_FRAMEWORK" -Ddrishti.python="$DRISHTI_PYTHON" -Dmaven.repo.local="$DRILL_APP2_M2" -Dmaven.repo.local.tail="$DRILL_FW_M2" clean verify
step python timeout 10m "$DRISHTI_PYTHON" -m pytest -q -rs -p no:cacheprovider tests/loaders tests/tools tests/console tests/framework
exit $RED
