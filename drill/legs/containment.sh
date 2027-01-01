#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg containment: the containment suite for generated code (drishti-elements tests/containment) in three browsers, over https on two sites in a private
# namespace (its gate set-up, --mode https-ns), against the sandbox behind a server started from the proof home; its self-tests first. One blocking miss is red
# (owner: the code layer then ships absent). A browser leg: parallel.sh starts it once leg `on` has ended and app1 waits for it, never two browser legs at once.
LEG=containment; . "$(dirname "$(readlink -f "$0")")/lib.sh"; : > "$PL/$LEG.transcript"; RED=0
EL=$DRILL_ROOT/drishti-elements; H=$DRILL_FW_HOME_PROOF; E=$ST/envs-containment; DD=$ST/data-containment; P=18960; C=17960
[ -f "$EL/tests/containment/run_containment.py" ] || { say FAIL "no containment suite in $EL (tests/containment/run_containment.py)"; exit 1; }
cd "$EL" || exit 2
chk "suite self-test: cases valid, bundles compile, required cases present" node tools/node_tests.mjs tests/containment
chk "harness verdicts on made-up observations" "$DRISHTI_PYTHON" -m pytest -q -p no:cacheprovider tests/containment/test_containment_harness.py
smoke && exit $RED
start_one "$H" "$E" "$DD" $P $C || { say FAIL "no server from the proof home on $P"; exit 1; }
cd "$EL" || exit 2
B3=chromium,chrome,firefox-release
rm -f "$PL/containment/results.json"      # the folder is reused: a run that ends early must not read an earlier run's green
"$DRISHTI_PYTHON" tests/containment/run_containment.py --target "sandbox:http://127.0.0.1:$P" --browsers $B3 --mode https-ns \
  --out "$PL/containment" > "$PL/containment-run.log" 2>&1; rc=$?
# green needs both: the runner's exit code 0 and the results' verdict (drill/containment_verdict.py); a run of no case (a skeleton target) is NOT RUN, red
WHY=$(python3 "$(dirname "$(readlink -f "$0")")/../containment_verdict.py" "$PL/containment/results.json" $B3); vr=$?
[ $rc = 0 ] && [ $vr = 0 ] && say OK "containment: $WHY ($PL/containment/results.json)" || { say FAIL "containment (runner rc $rc): $WHY ($PL/containment-run.log)"; RED=1; }
stop_one "$H" "$E" "$DD"
exit $RED
