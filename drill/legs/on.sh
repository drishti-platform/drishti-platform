#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg 3b: the framework's Rupaka-ON console and browser groups (tests marked requires_rupaka_pages, deselected in the OFF world) on the rupaka home copy:
# the hosted rupaka .dmod (packed against THIS exec jar by leg 3) joins modules/ with a first-party list that covers it, the rupaka console part is the plugin folder (APP_TEST_RUPAKA).
LEG=on; . "$(dirname "$(readlink -f "$0")")/lib.sh"; : > "$PL/$LEG.transcript"; RED=0; rm -f "$PL/on-red.tsv"
H=$DRILL_FW_HOME_RUPAKA; R=$DRILL_RUPAKA_HOME; cd "$H" || exit 2
DM=$(ls "$DRILL_RUPAKA_DMOD"/rupaka-*.dmod 2>/dev/null | head -1); [ -f "$DM" ] || { say FAIL "no rupaka .dmod in $DRILL_RUPAKA_DMOD (leg rupaka's pack)"; exit 1; }
# a framework run again (or --resume) rebuilds the exec jar after leg rupaka packed: a .dmod older than the home's jar is packed again against it (the verify refuses the old one)
HJ=$(ls "$H"/lib/drishti-server-*-exec.jar 2>/dev/null | head -1)
if [ -n "$HJ" ] && [ "$HJ" -nt "$DM" ]; then
  say INFO "the home's exec jar is newer than $(basename "$DM"): rupaka packed again against it"
  ( cd "$R" && DRISHTI_FRAMEWORK=$H DRISHTI_HOME=$H DRISHTI_LOCAL_MAVEN_REPO=$DRILL_RUPAKA_M2 python3 tools/app.py --framework "$H" --maven-repo "$DRILL_RUPAKA_M2" --tail "$DRILL_FW_M2" pack ) >> "$PL/$LEG.transcript" 2>&1 ||
    { say FAIL "rupaka pack against the home's jar (see $PL/$LEG.transcript)"; exit 1; }
  DM=$(ls "$DRILL_RUPAKA_DMOD"/rupaka-*.dmod 2>/dev/null | head -1); [ -f "$DM" ] || { say FAIL "no rupaka .dmod after the pack"; exit 1; }
fi
# the home is a COPY of the framework made by leg homes (rsync --delete): what the ON group reads must be in it, never assumed (i10b attempt 4: no config/tables/bi, a stale
# read-only servers state, 21 reds that were the home's, not the product's)
for need in config/tables/bi/region-economics.model.yaml config/tables/bi/world-economics.model.yaml vendor/drishti-elements drishti-console/tests/conftest.py pytest.ini; do
  [ -e "$H/$need" ] || { say FAIL "the Rupaka-ON home lacks $need: leg homes did not copy the whole framework (or the checkout lacks it)"; exit 1; }
done
rm -rf "$H/data/tmp/on-servers" 2>/dev/null; chmod -R u+w "$H/data/tmp" 2>/dev/null; rm -rf "$H/data/tmp/drill" 2>/dev/null     # no state of an earlier ON run: a server registry from before reads as running servers
cp -f "$DM" modules/ && say INFO "dmod $(basename "$DM") sha $(sha256sum "$DM" | cut -c1-16) joins $H/modules"
JAR=$H/$(ls lib/drishti-server-*-exec.jar | head -1); export DRISHTI_HOME=$H
chk "first-party list covers the stock modules and rupaka" java -jar "$JAR" module first-party modules --out modules/first-party.yaml
chk "rupaka dmod verifies against the exec jar" java -jar "$JAR" module verify "modules/$(basename "$DM")" --conformance --first-party modules/first-party.yaml --project "$R/modules/rupaka"
OTHER=$RED     # a red that is no test's: then no red list is written, so no acceptance by test name can cover this run
export DRISHTI_API_HOME=${DRISHTI_API_HOME:?drill.env sets it to the drishti-api of the drill}   # the Python client (read only): its tests skip without it
# the servers folder sits under <home>/data/tmp/drill/servers: tests/snapshots.py turns that path into <test folder>/lane in the page text; any other folder shifts the admin pages that print it (the goldens failed in the ON leg for that alone)
export APP_TEST_RUPAKA=$R DRISHTI_SERVERS_DIR=$H/data/tmp/drill/servers; chmod -R u+w "$DRISHTI_SERVERS_DIR" 2>/dev/null; rm -rf "$DRISHTI_SERVERS_DIR"; mkdir -p "$DRISHTI_SERVERS_DIR"
export DRISHTI_LAKE_HASH=${DRISHTI_LAKE_HASH:-$(cd "$W" && python3 tools/drillkit/lake_cache.py hash)}
export DRILL_SERVER_LAKE_HEAP=
PYT="$DRISHTI_PYTHON -m pytest -q -p no:cacheprovider -rfEs -m"
cd "$H" || exit 2
if smoke; then
  T=$(first_py_test "$H" drishti-console/tests/test_rupaka_studio_browser.py); [ -n "$T" ] || { say FAIL "smoke: no test collected"; exit 1; }
  timeout 10m $DRISHTI_PYTHON -m pytest -q -p no:cacheprovider -rfEs "$T" -n 0 > "$PL/on-smoke.log" 2>&1 && ran_tests "$PL/on-smoke.log" && say OK "smoke: $T" || { say FAIL "smoke: $T"; RED=1; }
  rm -f modules/rupaka-*.dmod; java -jar "$JAR" module first-party modules --out modules/first-party.yaml >/dev/null 2>&1
  exit $RED
fi
say INFO "ON group: console + browser tests that need the rupaka pages, -n 4 --dist loadfile, not serial"
rm -f "$PL/on-main.xml" "$PL/on-studio.xml" "$PL/on-snapshots.xml" "$PL/on-serial.xml"
timeout 40m $PYT "requires_rupaka_pages and not needs_module_packs and not needs_banking_packs and not serial" drishti-console/tests -n 4 --dist loadfile --junitxml "$PL/on-main.xml" > "$PL/on-main.log" 2>&1; rc1=$?; tail -5 "$PL/on-main.log" | tee -a "$PL/$LEG.transcript"
# condition (d): test_rupaka_studio_browser.py must run (and be green) in this leg: it is a requires_rupaka_pages file; run it on its own as well
say INFO "CONDITION-D test_rupaka_studio_browser.py alone"
timeout 25m $DRISHTI_PYTHON -m pytest -q -p no:cacheprovider -rfEs drishti-console/tests/test_rupaka_studio_browser.py -n 0 --junitxml "$PL/on-studio.xml" > "$PL/on-studio.log" 2>&1; rcs=$?; tail -4 "$PL/on-studio.log" | tee -a "$PL/$LEG.transcript"
# the flake handling of the other legs: each red test once more, file by file, each file alone with one worker (on_reds.py again; logs and reports in $AG)
AG=$PL/on-again; rm -rf "$AG"; mkdir -p "$AG"
if [ $rc1 = 1 ] || [ $rcs = 1 ]; then say INFO "red tests once more, file by file, each file alone (logs in $AG)"
  python3 "$(dirname "$(readlink -f "$0")")/../on_reds.py" again "$AG" "$DRISHTI_PYTHON" "$PL/on-main.xml" "$PL/on-studio.xml" 2>&1 | tee -a "$PL/$LEG.transcript"; fi
# both runs came to their own end (0, or 1: a test is red), and no test is red but the one known issue, with its own words, or a flake that passed alone (on_reds.py)
python3 "$(dirname "$(readlink -f "$0")")/../on_reds.py" "$PL/on-known-red.tsv" "$PL/on-main.xml" "$PL/on-studio.xml" --again "$AG" >> "$PL/$LEG.transcript" 2>&1; rck=$?; tail -20 "$PL/$LEG.transcript" | grep -E "^(==|   (STOP|KNOWN|known|FLAKY)) "
if [ $rc1 -le 1 ] && [ $rcs -le 1 ] && [ $rck = 0 ]; then say OK "main group (rc $rc1) and CONDITION-D test_rupaka_studio_browser.py (rc $rcs): no red but the known one"
else say FAIL "main group rc $rc1, CONDITION-D test_rupaka_studio_browser.py rc $rcs, on_reds.py rc $rck"; RED=1; fi
# the admin visual goldens are drawn with the rupaka module installed (skipped in E-pristine, tools/skips-known.txt): a pristine-phase file, not a requires_rupaka_pages one, so the marker group above never collects it; it runs here on its own, first on a fresh server
say INFO "ON group: test_snapshots_admin_browser.py alone (the admin goldens need the rupaka pages)"
timeout 25m $DRISHTI_PYTHON -m pytest -q -p no:cacheprovider -rfEs drishti-console/tests/test_snapshots_admin_browser.py -n 0 --junitxml "$PL/on-snapshots.xml" > "$PL/on-snapshots.log" 2>&1; rcn=$?; tail -4 "$PL/on-snapshots.log" | tee -a "$PL/$LEG.transcript"
[ $rcn = 0 ] && say OK "test_snapshots_admin_browser.py green" || { say FAIL "test_snapshots_admin_browser.py rc $rcn"; RED=1; }
say INFO "ON group: serial tests, one worker"
timeout 20m $PYT "requires_rupaka_pages and not needs_module_packs and not needs_banking_packs and serial" drishti-console/tests -n 0 --junitxml "$PL/on-serial.xml" > "$PL/on-serial.log" 2>&1; rc2=$?; tail -5 "$PL/on-serial.log" | tee -a "$PL/$LEG.transcript"
# skips: at most 1 (the Arrow benchmark, DRISHTI_ARROW_BENCH=1); any more is a stale path or a missing artefact, a red
SK=$(cat "$PL/on-main.log" "$PL/on-serial.log" "$PL/on-studio.log" "$PL/on-snapshots.log" 2>/dev/null | grep -E "^SKIPPED \[[0-9]+\] " | sed -E "s/^SKIPPED \[[0-9]+\] ([^ ]+):.*/\1/" | sort -u | wc -l)   # distinct skipped tests (one location counted once across the groups)
[ "${SK:-0}" -le 1 ] || { say FAIL "ON group skipped $SK tests (at most 1 allowed)"; RED=1; }
{ [ $rc2 = 0 ] || [ $rc2 = 5 ]; } || { say FAIL "ON serial rc $rc2"; RED=1; }
[ $RED = 1 ] && [ $OTHER = 0 ] && [ "${SK:-0}" -le 1 ] && python3 "$(dirname "$(readlink -f "$0")")/../on_reds.py" reds "$PL/on-red.tsv" --again "$AG" \
  "$rc1:$PL/on-main.xml" "$rcs:$PL/on-studio.xml" "$rcn:$PL/on-snapshots.xml" "$rc2:$PL/on-serial.xml"
rm -f modules/rupaka-*.dmod; java -jar "$JAR" module first-party modules --out modules/first-party.yaml >/dev/null 2>&1
exit $RED
