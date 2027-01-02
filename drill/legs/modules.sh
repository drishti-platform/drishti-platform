#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg modules: the module catalogue (drishti-modules) against the release's own framework, the proof home of leg homes: the Python module kit (the repository's
# own tests, tools/ and every module's tests/, the server ones against the home) and the conformance of every catalogue module (tools/conformance.py: validate,
# pack, C1 to C18, in its own staged copy) through the heavy gate, and every
# door of each module (--doors) on one kit stack of this leg's own: a server and console from the proof home on ports 18970/17970 with the demo profile, its
# own settings, data and modules folders under the drill's state; each module's doors are
# opened with its test data loaded into that data folder. The doors tables are kept in the leg's log folder (doors/doors-<module>.json). Whether every shipped kit certificate names the host's engine API is gate0's row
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
# the kit stack of --doors: conformance.py installs each module into MH and restarts the stack that $E/dev.ini names
E=$ST/envs-modules; DD=$ST/data-modules; MH=$ST/modules-doors; P=18970; C=17970
rm -rf "$E" "$DD" "$MH" "$PL/doors"; mkdir -p "$E" "$DD" "$MH" "$PL/doors"; cp "$H"/modules/*.dmod "$H/modules/first-party.yaml" "$MH/" || { say FAIL "the kit stack's modules folder could not be made"; exit 1; }   # the packages and their list, as an operator's folder holds: a module's source folder copied out of the home names files by paths into the home
ports_free $P $C || exit 1
LAKE=$(shared_lake) || { say FAIL "the shared lake is not built"; exit 1; }
( cd "$H" && python3 tools/drishti.py setup drishti --envs-dir "$E" --home "$H" --data-dir "$DD" >> "$PL/$LEG.transcript" 2>&1 ) || { say FAIL "setup of the kit stack"; exit 1; }
sed -i "s#^drishti.modules.home=.*#drishti.modules.home=$MH#" "$E/dev.ini"
{ cat "$H/config/profiles/demo.ini"; printf '\n[kit]\nserver.port=%s\nconsole.server.port=%s\n' $P $C; } >> "$E/dev.ini"
# its limit follows the catalogue (drill/modules_time.py, as the leg's kill time and the rolling slot do); -u writes each row as it comes, so a run
# stopped at its limit still shows every module it reached
T="$(dirname "$(readlink -f "$0")")/../modules_time.py"; N=$(python3 "$T" modules "$M"); LIMIT=$(python3 "$T" limit "$M")
[ -n "$LIMIT" ] || { say FAIL "the pass's limit cannot be computed ($T)"; exit 1; }
say INFO "conformance and doors of $N modules, limit ${LIMIT} min"
DRISHTI_ENVS=$E DRISHTI_MODULES_HOME=$MH DRISHTI_DELTA_ROOT=$LAKE HEAVY_DURING_DRILL=1 HEAVY_TIMEOUT=${LIMIT}m "${XDG_CACHE_HOME:-$HOME/.cache}/drishti-lanes/heavy.sh" "$DRISHTI_PYTHON" -u tools/conformance.py --home "$H" --m2 "$DRISHTI_LOCAL_MAVEN_REPO" \
  --doors --settings "$E/dev.ini" --modules-home "$MH" --data-dir "$DD" --server "http://127.0.0.1:$P" --console "http://127.0.0.1:$C" --keep > "$PL/modules-conformance.log" 2>&1; rc=$?
( cd "$H" && DRISHTI_ENVS=$E python3 tools/drishti.py --settings "$E/dev.ini" stop all >> "$PL/$LEG.transcript" 2>&1 )
STAGE=$(sed -n 's/^staged copy: //p' "$PL/modules-conformance.log" | tail -1)
if [ -n "$STAGE" ] && [ -d "$STAGE" ]; then cp "$STAGE"/doors-*.json "$PL/doors/" 2>/dev/null; rm -rf "$STAGE"; fi
compgen -G "$PL/doors/doors-*.json" >/dev/null || { say FAIL "no doors table was written ($PL/modules-conformance.log)"; RED=1; }
[ $rc = 0 ] && say OK "conformance and doors of every catalogue module" || { say FAIL "conformance rc $rc ($PL/modules-conformance.log: $(tail -1 "$PL/modules-conformance.log"))"; RED=1; }
exit $RED
