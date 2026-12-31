#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg libs: the libraries math (from i11: the checkout is in the drill root) -> the Events client (the server compiles against it) -> lake -> api -> engines -> risk -> ai, clean install WITH tests into the drill Maven repository (chain.sh stops on a red here: every later leg builds on these). The Lake's containers part is counted or owed, never run here.
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=libs; RED=0
# makes: DRISHTI_LOCAL_MAVEN_REPO
# Tools and Rachana, which every library reads, are in the drill's Maven repository already: drill/wave0.py builds them from the drill's clones (preflight.py checks it; the
# repository carries wave0's key, chain.sh checks it before this leg: drill/legkeys.py ready)
: "${DRILL_WAVE0_M2:?DRILL_WAVE0_M2 is not set: the Maven repository wave0 filled with Tools and Rachana}"
LIBS="drishti-events drishti-lake drishti-api drishti-engines drishti-risk drishti-ai"; [ -d "$DRILL_ROOT/drishti-math/java" ] && LIBS="drishti-math $LIBS"   # the framework's compute module builds against the math jars
# DRILL_LIBS_COMPILE=1 (wave0.py --compile-libs, never chain.sh): every library compiled with its tests and installed, no test run, no container: a proof of the set-up, not a leg result
NT=""; [ "${DRILL_LIBS_COMPILE:-0}" = 1 ] && NT="-DskipTests -DskipITs"
# part R: a library's build folder and the modules this leg builds of it. Of Drishti Events only the client (and its parent): leg events builds, tests and judges the whole repository
part() { D=$DRILL_ROOT/$1/java; T_DIR=$D; P=(); [ "$1" != drishti-events ] || { T_DIR=$D/events-client; P=(-pl events-client -am); }; }
if smoke; then
  for r in $LIBS; do
    part "$r"
    X=""; [ "$r" = drishti-ai ] && X="-Ddrishti.api.version=${DRILL_API_VERSION:?DRILL_API_VERSION is not set}"
    T=$(first_java_test "$T_DIR"); [ -n "$T" ] || { echo "== smoke lib $r: no test class found"; RED=1; continue; }
    echo "== smoke lib $r test $T $(date '+%F %T')"
    ( cd "$D" && ./mvnw -B -o -fae install "${P[@]}" -Dtest="$T" -DskipITs -Dsurefire.failIfNoSpecifiedTests=false $X -Dmaven.repo.local="$DRISHTI_LOCAL_MAVEN_REPO" ) > "$PL/smoke-lib-$r.log" 2>&1 && ran_tests "$PL/smoke-lib-$r.log" || { echo "== smoke lib $r FAILED"; RED=1; break; }
  done
  exit $RED
fi
# Drishti Risk's equivalence tests read the reference data in the old framework layout (data/testdata, modules/banking); it lives in the first application's checkout now: a folder of links
REF=$ST/risk-reference; rm -rf "$REF"; mkdir -p "$REF/data/testdata" "$REF/modules"
for k in market-risk counterparty-risk; do ln -s "$DRILL_APP1_HOME/testdata/$k" "$REF/data/testdata/$k"; done; ln -s "$DRILL_APP1_HOME/modules/banking" "$REF/modules/banking"
for r in $LIBS; do
  part "$r"
  X=""; [ "$r" = drishti-ai ] && X="-Ddrishti.api.version=${DRILL_API_VERSION:?DRILL_API_VERSION is not set (the API artefact version the AI library builds against)}"
  [ "$r" = drishti-risk ] && X="-Drisk.reference.dir=$REF"
  echo "== lib $r $(date '+%F %T') commit $(git -C "$DRILL_ROOT/$r" rev-parse --short HEAD)"
  ( cd "$D" && ./mvnw -B -o -fae clean install $NT $X "${P[@]}" -Dmaven.repo.local="$DRISHTI_LOCAL_MAVEN_REPO" ) || { echo "== lib $r FAILED"; RED=1; break; }
  # a test that lacks its data folder skips, and the build stays green: every skip is on the list or the leg is red (the other libraries still run)
  [ -n "$NT" ] || [ "$r" = drishti-events ] || python3 "$(dirname "$(readlink -f "$0")")/../lib_skips.py" "$DRILL_ROOT/$r" || RED=1
done
[ "$RED" = 0 ] || exit $RED
[ -z "$NT" ] || { echo "== libs compiled, no test run: $LIBS"; exit 0; }
# the Lake's containers part and the parity kit on PostgreSQL and Aerospike (i12 B5) take longer under load than this leg may: they are a side part (drill/side.sh, lake-containers).
# A green run counts (counted.tsv); without one this leg says DEFERRED (drill/deferred.tsv names this release), else OWED, and parallel.sh's verdict stays red until it is there.
if counted=$(bash "$(dirname "$(readlink -f "$0")")/../side.sh" --counted lake-containers); then echo "== lake containers counted, not run in this leg: $counted"
elif why=$(bash "$(dirname "$(readlink -f "$0")")/../side.sh" --deferred lake-containers); then echo "== lake containers DEFERRED ($why)"
else echo "== lake containers OWED: no green run counts for this Lake commit: drill/side.sh --release $DRILL_RELEASE --only lake-containers, alone on the machine (up to 100 minutes)"; fi
exit $RED
