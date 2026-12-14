#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg rupaka: Rupaka hosted: build + install + pack against its home copy's exec jar, then the hosted tests (app.py it). ONE server. Every step runs; the leg's rc is red when any failed.
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=rupaka; RED=0
rm -rf "$DRILL_RUPAKA_M2"; mkdir -p "$(dirname "$DRILL_RUPAKA_M2")"; cp -a "$DRILL_FW_M2" "$DRILL_RUPAKA_M2" || exit 1
( cd "$W" && ./mvnw -B -o -q install -DskipTests -pl :drishti-server -am -Dmaven.repo.local="$DRILL_RUPAKA_M2" -Ddrishti.engines.home="$DRISHTI_ENGINES_HOME" ) || exit 1
cd "$DRILL_RUPAKA_HOME" || exit 2
export DRISHTI_FRAMEWORK=$DRILL_FW_HOME_RUPAKA DRISHTI_HOME=$DRILL_FW_HOME_RUPAKA DRISHTI_LOCAL_MAVEN_REPO=$DRILL_RUPAKA_M2
RA="--framework $DRILL_FW_HOME_RUPAKA --maven-repo $DRILL_RUPAKA_M2 --tail $DRILL_FW_M2 --offline"
step() { local n=$1; shift; echo "== rupaka-$n start $(date '+%F %T')"; "$@"; local rc=$?; echo "== rupaka-$n end $(date '+%F %T') rc=$rc"; [ $rc = 0 ] || RED=1; }
step build python3 tools/app.py $RA build
if smoke; then
  T=$(first_java_test "$DRILL_RUPAKA_HOME/tests/it")
  step pack python3 tools/app.py $RA pack
  echo "== rupaka-it-one $T $(date '+%F %T')"
  python3 tools/app.py $RA it -- -Dtest="$T" -Dit.test="$T" -Dsurefire.failIfNoSpecifiedTests=false -Dfailsafe.failIfNoSpecifiedTests=false -Ddrishti.framework="$DRILL_FW_HOME_RUPAKA" > "$PL/smoke-rupaka-it.log" 2>&1 && ran_tests "$PL/smoke-rupaka-it.log" || { echo "== rupaka-it-one FAILED (no test ran, or one failed): $PL/smoke-rupaka-it.log"; RED=1; }
  exit $RED
fi
step install mvn -B -Drevision=$(sed -n "s/^-Drevision=//p" .mvn/maven.config) -s "$DRILL_FW_HOME_RUPAKA/sdk/settings.xml" -Dmaven.repo.local="$DRILL_RUPAKA_M2" -Ddrishti.framework="$DRILL_FW_HOME_RUPAKA" -Dmaven.repo.local.tail="$DRILL_FW_M2" -o install -DskipTests -pl :drishti-rupaka -am
step pack python3 tools/app.py $RA pack
step it python3 tools/app.py $RA it -- -Ddrishti.framework="$DRILL_FW_HOME_RUPAKA" -Drupaka.migrator.corpus="$W:$DRILL_APP1_HOME:$DRILL_RUPAKA_HOME/modules/rupaka/java/rupaka-service/src/test/resources/bi/boards-2.3-reports"
exit $RED
