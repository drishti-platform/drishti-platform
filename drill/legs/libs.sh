#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg libs: the libraries math (from i11: the checkout is in the drill root) -> lake -> api -> engines -> risk -> ai, clean install WITH tests into the drill Maven repository (chain.sh stops on a red here: every later leg builds on these).
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=libs; RED=0
LIBS="drishti-lake drishti-api drishti-engines drishti-risk drishti-ai"; [ -d "$DRILL_ROOT/drishti-math/java" ] && LIBS="drishti-math $LIBS"   # the framework's compute module builds against the math jars
if smoke; then
  for r in $LIBS; do
    X=""; [ "$r" = drishti-ai ] && X="-Ddrishti.api.version=${DRILL_API_VERSION:?DRILL_API_VERSION is not set}"
    T=$(first_java_test "$DRILL_ROOT/$r/java"); [ -n "$T" ] || { echo "== smoke lib $r: no test class found"; RED=1; continue; }
    echo "== smoke lib $r test $T $(date '+%F %T')"
    ( cd "$DRILL_ROOT/$r/java" && ./mvnw -B -o install -Dtest="$T" -Dsurefire.failIfNoSpecifiedTests=false $X -Dmaven.repo.local="$DRISHTI_LOCAL_MAVEN_REPO" ) > "$PL/smoke-lib-$r.log" 2>&1 && ran_tests "$PL/smoke-lib-$r.log" || { echo "== smoke lib $r FAILED"; RED=1; break; }
  done
  exit $RED
fi
for r in $LIBS; do
  X=""; [ "$r" = drishti-ai ] && X="-Ddrishti.api.version=${DRILL_API_VERSION:?DRILL_API_VERSION is not set (the API artefact version the AI library builds against)}"
  echo "== lib $r $(date '+%F %T') commit $(git -C "$DRILL_ROOT/$r" rev-parse --short HEAD)"
  ( cd "$DRILL_ROOT/$r/java" && ./mvnw -B -o clean install $X -Dmaven.repo.local="$DRISHTI_LOCAL_MAVEN_REPO" ) || { echo "== lib $r FAILED"; RED=1; break; }
done
exit $RED
