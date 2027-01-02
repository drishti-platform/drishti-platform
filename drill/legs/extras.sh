#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# extras that carry the Elements pack: Rachana `clean verify` (all modules, guards, compatibility regime), the GenUI sample full suite, and the reuse
# proof (reuse/README.md: a consumer built from the released Elements and Rachana packages alone, made from the tags of reuse/pin.json)
LEG=extras; . "$(dirname "$(readlink -f "$0")")/lib.sh"; : > "$PL/$LEG.transcript"; RED=0
IDX=$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd); R=$DRILL_ROOT; M2=$DRILL_WAVE0_M2; HS=$HOME/.cache/drishti-lanes/heavy.sh; export HEAVY_TIMEOUT=100m      # as long as the leg itself may run: heavy.sh never ends a job that the leg still allows
if smoke; then
  F=$(find "$R/drishti-rachana/java" -path '*/src/test/java/*' -name '*Test.java' | sort | head -1); T=$(basename "$F" .java); MOD=${F%%/src/test/*}; MOD=${MOD#"$R/drishti-rachana/java/"}; say INFO "smoke rachana $T ($MOD)"
  ( cd "$R/drishti-rachana/java" && "$HS" ./mvnw -B -o -fae test -pl "$MOD" -am -Dtest="$T" -Dsurefire.failIfNoSpecifiedTests=false -Dmaven.repo.local="$M2" > "$PL/smoke-rachana.log" 2>&1 ) && ran_tests "$PL/smoke-rachana.log" || { say FAIL "smoke rachana"; RED=1; }
  T=$(first_py_test "$R/drishti-genui-sample" .); say INFO "smoke genui $T"
  ( cd "$R/drishti-genui-sample" && "$HS" "$DRISHTI_PYTHON" -m pytest -q -p no:cacheprovider -rfEs "${T:-nothing-collected}" > "$PL/smoke-genui.log" 2>&1 ) && ran_tests "$PL/smoke-genui.log" || { say FAIL "smoke genui"; RED=1; }
  say INFO "smoke reuse proof"; "$HS" python3 "$IDX/reuse/run.py" --from "$R" --work "$ST/reuse" > "$PL/smoke-reuse.log" 2>&1 && grep -Eq "^# pass [1-9]" "$PL/smoke-reuse.log" || { say FAIL "smoke reuse proof"; RED=1; }
  exit $RED
fi
say INFO "rachana clean verify"; ( cd "$R/drishti-rachana/java" && "$HS" ./mvnw -B -o -fae clean verify -Dmaven.repo.local="$M2" > "$PL/rachana-verify.log" 2>&1 ); rc=$?
grep -E "Tests run:.*Fail|BUILD|Reactor Summary" "$PL/rachana-verify.log" | tail -3 | tee -a "$PL/$LEG.transcript"
[ $rc = 0 ] && say OK "rachana clean verify" || { say FAIL "rachana clean verify rc $rc"; RED=1; }
say INFO "genui sample full suite"; ( cd "$R/drishti-genui-sample" && "$HS" "$DRISHTI_PYTHON" -m pytest -q -p no:cacheprovider -rfEs > "$PL/genui-sample.log" 2>&1 ); rc=$?
tail -4 "$PL/genui-sample.log" | tee -a "$PL/$LEG.transcript"
[ $rc = 0 ] && say OK "genui sample suite" || { say FAIL "genui sample suite rc $rc"; RED=1; }
say INFO "reuse proof"; "$HS" python3 "$IDX/reuse/run.py" --from "$R" --work "$ST/reuse" --browser > "$PL/reuse-proof.log" 2>&1; rc=$?
grep -E "^# (pass|fail) |passed|failed" "$PL/reuse-proof.log" | tee -a "$PL/$LEG.transcript"
[ $rc = 0 ] && say OK "reuse proof" || { say FAIL "reuse proof rc $rc"; RED=1; }
exit $RED
