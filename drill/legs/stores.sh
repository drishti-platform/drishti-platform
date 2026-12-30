#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg stores (i12 storage T6b): the whole stack on every store. The Delta run is the reference (checksums of every table and date); each other store of DRILL_STORES
# (default iceberg,files,postgres,aerospike) runs through tools/drillkit/store_stack.py with --compare against it: every checksum equal, no tolerance, then
# `pytest -m store_stack` (the contract tests) on that store's lake. One journal line per store (chain.sh records the leg's rc; this leg writes its own line to
# $DRILL_LOG_DIR/stores.tsv: time, store, rc, seconds; store files also leaves the log of a failed lake build in $DRILL_LOG_DIR/files-run). A store that is red makes the leg red; the other stores still run. Docker unusable = red for the database stores.
# Uses the framework checkout of the drill ($W) and its exec jar; no home copy. Ports 18900 up (never the owner's stack ports).
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=stores; RED=0
: "${DRILL_FW_LIB:?DRILL_FW_LIB is not set: the exec jar of the framework leg, which store_stack.py starts from $W/lib}"
: > "$PL/$LEG.transcript"
STORES=${DRILL_STORES:-iceberg,files,postgres,aerospike}
SS=$ST/stores; rm -rf "$SS"; mkdir -p "$SS"; TSV=$DRILL_LOG_DIR/stores.tsv
export DRISHTI_LAKE_HASH; DRISHTI_LAKE_HASH=$(cd "$W" && python3 tools/drillkit/lake_cache.py hash)
PYTEST_ARGS=(); smoke && { STORES=iceberg; PYTEST_ARGS=(--pytest-arg=--maxfail=1); }   # smoke: one store, the contract stops at its first red
one() {   # one STORE [extra args]: runs the stack on the store; its summary.json stays in $SS/<store>
  local s=$1; shift; local t0=$(date +%s) rc=0
  ( cd "$W" && python3 tools/drillkit/store_stack.py run --store "$s" --work "$SS/$s" --port "${DRILL_STORES_PORT:-18900}" "$@" ) >> "$PL/$LEG.transcript" 2>&1 || rc=$?
  printf '%s\t%s\t%s\t%s\n' "$(date '+%F %T')" "$s" "$rc" "$(( $(date +%s) - t0 ))" >> "$TSV"
  if [ "$s" = files ]; then   # the judge reads the log of a failed lake build of store files from the run's own files-run (stages.py files_refused)
    rm -rf "$DRILL_LOG_DIR/files-run"; mkdir -p "$DRILL_LOG_DIR/files-run"
    find "$SS/$s" -name '*.BUILD-failed.log' -exec cp -p {} "$DRILL_LOG_DIR/files-run/" \; 2>/dev/null
  fi
  [ "$rc" = 0 ] && say OK "store $s ($(( $(date +%s) - t0 )) s)" || { say FAIL "store $s (rc $rc; see $SS/$s/logs)"; RED=1; }
  return $rc
}
# the reference: Delta, checksums only (the contract tests on Delta are the framework and application legs')
one delta --no-pytest || { say FAIL "the Delta reference did not run: no store can be compared"; exit 1; }
IFS=, read -ra LIST <<< "$STORES"
for s in "${LIST[@]}"; do
  [ "$s" = delta ] && continue
  one "$s" --compare "$SS/delta" "${PYTEST_ARGS[@]}"
done
python3 - "$SS" <<'PY' >> "$PL/$LEG.transcript" 2>&1
import json, pathlib, sys
for f in sorted(pathlib.Path(sys.argv[1]).glob("*/summary.json")):
    s = json.loads(f.read_text())
    print(f"stores: {s['store']:10} wall_s={s['wall_s']} checksums={s.get('checksums')} compare={s.get('compare')} pytest={s.get('pytest')}")
PY
exit $RED
