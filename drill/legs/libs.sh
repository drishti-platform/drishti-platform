#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg libs: the libraries math (from i11: the checkout is in the drill root) -> lake -> api -> engines -> risk -> ai, clean install WITH tests into the drill Maven repository (chain.sh stops on a red here: every later leg builds on these). Then (i12 B5) the Lake containers part and the parity kit on PostgreSQL and Aerospike in Docker: Docker unusable = this leg RED.
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=libs; RED=0
# Tools and Rachana, which every library reads, are in the drill's Maven repository already: drill/wave0.py builds them from the drill's clones (preflight.py checks it).
LIBS="drishti-lake drishti-api drishti-engines drishti-risk drishti-ai"; [ -d "$DRILL_ROOT/drishti-math/java" ] && LIBS="drishti-math $LIBS"   # the framework's compute module builds against the math jars
# DRILL_LIBS_COMPILE=1 (wave0.py --compile-libs, never chain.sh): every library compiled with its tests and installed, no test run, no container: a proof of the set-up, not a leg result
NT=""; [ "${DRILL_LIBS_COMPILE:-0}" = 1 ] && NT=-DskipTests
if smoke; then
  for r in $LIBS; do
    X=""; [ "$r" = drishti-ai ] && X="-Ddrishti.api.version=${DRILL_API_VERSION:?DRILL_API_VERSION is not set}"
    T=$(first_java_test "$DRILL_ROOT/$r/java"); [ -n "$T" ] || { echo "== smoke lib $r: no test class found"; RED=1; continue; }
    echo "== smoke lib $r test $T $(date '+%F %T')"
    ( cd "$DRILL_ROOT/$r/java" && ./mvnw -B -o install -Dtest="$T" -Dsurefire.failIfNoSpecifiedTests=false $X -Dmaven.repo.local="$DRISHTI_LOCAL_MAVEN_REPO" ) > "$PL/smoke-lib-$r.log" 2>&1 && ran_tests "$PL/smoke-lib-$r.log" || { echo "== smoke lib $r FAILED"; RED=1; break; }
  done
  exit $RED
fi
# Drishti Risk's equivalence tests read the reference data in the old framework layout (data/testdata, modules/banking); it lives in the first application's checkout now: a folder of links
REF=$ST/risk-reference; rm -rf "$REF"; mkdir -p "$REF/data/testdata" "$REF/modules"
for k in market-risk counterparty-risk; do ln -s "$DRILL_APP1_HOME/testdata/$k" "$REF/data/testdata/$k"; done; ln -s "$DRILL_APP1_HOME/modules/banking" "$REF/modules/banking"
for r in $LIBS; do
  X=""; [ "$r" = drishti-ai ] && X="-Ddrishti.api.version=${DRILL_API_VERSION:?DRILL_API_VERSION is not set (the API artefact version the AI library builds against)}"
  [ "$r" = drishti-risk ] && X="-Drisk.reference.dir=$REF"
  echo "== lib $r $(date '+%F %T') commit $(git -C "$DRILL_ROOT/$r" rev-parse --short HEAD)"
  ( cd "$DRILL_ROOT/$r/java" && ./mvnw -B -o clean install $NT $X -Dmaven.repo.local="$DRISHTI_LOCAL_MAVEN_REPO" ) || { echo "== lib $r FAILED"; RED=1; break; }
done
[ "$RED" = 0 ] || exit $RED
[ -z "$NT" ] || { echo "== libs compiled, no test run: $LIBS"; exit 0; }
# the containers legs (i12 B5): PostgreSQL and Aerospike run the Lake's own containers part and the parity kit on their pinned images. Docker unusable = RED, never a skip
# (tools/ci/check.py --containers and tools/tck/tck.py --containers both fail in words when the daemon is not usable). The Lake is built above (--skip-build).
# A green run of this part on the SAME Lake commit is not run again (counted.tsv, drill/side.sh): the line names the log that is the record.
if counted=$(bash "$(dirname "$(readlink -f "$0")")/../side.sh" --counted lake-containers); then echo "== lake containers counted: $counted"
elif [ -d "$DRILL_ROOT/drishti-lake/tools/ci" ]; then
  echo "== lake containers $(date '+%F %T')"
  ( cd "$DRILL_ROOT/drishti-lake" && python3 tools/ci/check.py --skip-build --containers ) > "$PL/lake-containers-check.log" 2>&1 || { echo "== lake containers check FAILED (see $PL/lake-containers-check.log)"; RED=1; }
  ( cd "$DRILL_ROOT/drishti-lake" && python3 tools/tck/tck.py --containers --stores postgres,aerospike --out "$PL/lake-containers-kit.jsonl" ) > "$PL/lake-containers-kit.log" 2>&1 || { echo "== lake containers kit FAILED (see $PL/lake-containers-kit.log)"; RED=1; }
fi
exit $RED
