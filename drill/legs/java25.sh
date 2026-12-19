#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg java25 (owner 12-16, i12 carry-in (y)): the Java 25 compatibility pass, once per release. Every library's Java tests run again on JDK 25 (javac target and Java 21 stay the floor
# until i14), beside the Java 21 legs. REPORT-ONLY: the leg ends rc 0 and writes <proof-legs>/java25-report.txt (one line per library, then the failing tests); a red there is
# triaged as i14 preparation, never a release blocker. No JDK 25 (JAVA25_HOME) = "NOT RUNNABLE" in the report (nothing is installed by the leg). DRILL_JAVA25_STRICT=1: rc 1 on any red.
# Maven runs offline against the drill repository the libs leg filled (the `test` goal installs nothing) with JAVA_HOME of JDK 25 for these runs only; drill.env pins every other leg to Java 21.
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=java25; RED=0
J25=${JAVA25_HOME:-/usr/lib/jvm/java-25-openjdk-amd64}; REPORT=$PL/java25-report.txt; : > "$REPORT"
if [ ! -x "$J25/bin/java" ]; then
  echo "java25: NOT RUNNABLE: no JDK 25 at $J25 (set JAVA25_HOME); nothing was run" | tee -a "$REPORT"; exit 0
fi
echo "java25: $("$J25/bin/java" -version 2>&1 | head -1) at $J25" | tee -a "$REPORT"
LIBS="drishti-lake drishti-api drishti-engines drishti-risk drishti-ai"; [ -d "$DRILL_ROOT/drishti-math/java" ] && LIBS="drishti-math $LIBS"
for r in $LIBS; do
  [ -d "$DRILL_ROOT/$r/java" ] || { echo "java25: $r: no checkout, not run" | tee -a "$REPORT"; continue; }
  X=""; [ "$r" = drishti-ai ] && X="-Ddrishti.api.version=${DRILL_API_VERSION:?DRILL_API_VERSION is not set}"
  if smoke; then X="$X -Dtest=$(first_java_test "$DRILL_ROOT/$r/java") -Dsurefire.failIfNoSpecifiedTests=false"; fi
  log=$PL/java25-$r.log; t0=$(date +%s)
  ( cd "$DRILL_ROOT/$r/java" && JAVA_HOME=$J25 PATH="$J25/bin:$PATH" ./mvnw -B -o -fae test $X -Dmaven.repo.local="$DRISHTI_LOCAL_MAVEN_REPO" ) > "$log" 2>&1; rc=$?
  n=$(grep -c -E '<<< (FAILURE|ERROR)!' "$log")
  echo "java25: $r rc=$rc failing=$n $(( $(date +%s) - t0 ))s ($(grep -h -E 'Tests run:.*Skipped' "$log" | tail -1 | sed 's/^\[[A-Z]*\] //'))" | tee -a "$REPORT"
  [ "$rc" = 0 ] || { RED=$((RED + 1)); grep -h -E '<<< (FAILURE|ERROR)!|COMPILATION ERROR|BUILD FAILURE' "$log" | sed "s/^\[ERROR\] /  $r: /" | head -40 >> "$REPORT"; }
done
echo "java25: $RED librar$([ "$RED" = 1 ] && echo y || echo ies) red on JDK 25 (report $REPORT; findings are i14 preparation)" | tee -a "$REPORT"
[ "${DRILL_JAVA25_STRICT:-0}" = 1 ] && [ "$RED" != 0 ] && exit 1
exit 0
