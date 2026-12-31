#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg events: Drishti Events, the standalone events server and its client (drishti-events/java), clean verify WITH tests on the drill's Maven repository
# (offline; what it needs of the libraries is there after leg libs). Beside the framework leg, after libs. A product of the release train since s15
# (platform.yaml, preflight.CHECKOUTS): no clone in the drill root is red, never a skip.
LEG=events; . "$(dirname "$(readlink -f "$0")")/lib.sh"; : > "$PL/$LEG.transcript"; RED=0
EV=$DRILL_ROOT/drishti-events
[ -d "$EV" ] || { say FAIL "no drishti-events clone in $DRILL_ROOT (the drill's clone list names every checkout of preflight.CHECKOUTS)"; exit 1; }
[ -f "$EV/java/pom.xml" ] || { say FAIL "the drishti-events clone in $DRILL_ROOT has no java/pom.xml"; exit 1; }
say INFO "drishti-events $(git -C "$EV" rev-parse --short HEAD)"
if smoke; then
  T=$(first_java_test "$EV/java"); [ -n "$T" ] || { say FAIL "smoke: no test class in $EV/java"; exit 1; }
  chk "smoke: one test ($T)" bash -c "cd '$EV/java' && ./mvnw -B -o -fae verify -Dtest='$T' -Dsurefire.failIfNoSpecifiedTests=false -Dmaven.repo.local='$DRISHTI_LOCAL_MAVEN_REPO'"
  exit $RED
fi
( cd "$EV/java" && ./mvnw -B -o -fae clean verify -Dmaven.repo.local="$DRISHTI_LOCAL_MAVEN_REPO" ) > "$PL/events-build.log" 2>&1
rc=$?; [ $rc = 0 ] && ran_tests "$PL/events-build.log" && say OK "events server and client: verify with tests" || { say FAIL "events: verify rc $rc or no test ran ($PL/events-build.log)"; RED=1; }
python3 "$(dirname "$(readlink -f "$0")")/../lib_skips.py" "$EV" >> "$PL/$LEG.transcript" 2>&1 || { say FAIL "a skip without its row (drill/lib_skips.py)"; RED=1; }
exit $RED
