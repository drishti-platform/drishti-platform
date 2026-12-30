#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg modules: the module catalogue (drishti-modules) against the release's own framework, the proof home of leg homes: the Python module kit (the repository's
# own tests, tools/ and every module's tests/, the server ones against the home) and the conformance of every catalogue module (tools/conformance.py: validate,
# pack, C1 to C18, in its own staged copy) through the heavy gate. Whether every shipped kit certificate names the host's engine API is gate0's row
# module-certificates, before any leg. In S14 only the clean room found the module kit's faults: this leg reads them first.
LEG=modules; . "$(dirname "$(readlink -f "$0")")/lib.sh"; : > "$PL/$LEG.transcript"; RED=0
H=$DRILL_FW_HOME_PROOF; M=$DRILL_ROOT/drishti-modules
[ -f "$M/catalogue.yaml" ] || { say FAIL "no drishti-modules checkout in $DRILL_ROOT"; exit 1; }
JAR=$(ls "$H"/lib/drishti-server-*-exec.jar 2>/dev/null | head -1); [ -n "$JAR" ] || { say FAIL "no server jar in the proof home $H (leg homes)"; exit 1; }
say INFO "drishti-modules $(git -C "$M" rev-parse --short HEAD) home $H jar $(sha256sum "$JAR" | cut -c1-16)"
cd "$M" || exit 2
if smoke; then
  T=$(first_py_test "$M" tools); [ -n "$T" ] || { say FAIL "smoke: no test collected in $M/tools"; exit 1; }
  chk "smoke: one test of the module kit ($T)" env DRISHTI_HOME="$H" "$DRISHTI_PYTHON" -m pytest -q -p no:cacheprovider "$T"
  exit $RED
fi
DRISHTI_HOME="$H" "$DRISHTI_PYTHON" -m pytest -q -p no:cacheprovider > "$PL/modules-kit.log" 2>&1; rc=$?
[ $rc = 0 ] && ran_tests "$PL/modules-kit.log" && say OK "the Python module kit: $(tail -1 "$PL/modules-kit.log")" || { say FAIL "the module kit: rc $rc ($PL/modules-kit.log: $(tail -1 "$PL/modules-kit.log"))"; RED=1; }
HEAVY_DURING_DRILL=1 HEAVY_TIMEOUT=40m "${XDG_CACHE_HOME:-$HOME/.cache}/drishti-lanes/heavy.sh" "$DRISHTI_PYTHON" tools/conformance.py --home "$H" --m2 "$DRISHTI_LOCAL_MAVEN_REPO" > "$PL/modules-conformance.log" 2>&1; rc=$?
[ $rc = 0 ] && say OK "conformance of every catalogue module" || { say FAIL "conformance rc $rc ($PL/modules-conformance.log: $(tail -1 "$PL/modules-conformance.log"))"; RED=1; }
exit $RED
