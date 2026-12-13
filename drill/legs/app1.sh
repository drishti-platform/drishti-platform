#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg app1: the first application (Banking): tools/drill.py parts preflight..it, then console and browser. Its own journal (--resume) and -rs live in drill.py.
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=app1; RED=0
clean_building() { local d f; for d in "$@"; do [ -d "$d" ] || continue; for f in "$d"/*.building; do [ -d "$f" ] && { echo "removing stale lake build $f"; rm -rf -- "$f"; }; done; done; return 0; }
clean_building "$DRISHTI_LAKE_CACHE" "$DRILL_APP1_LAKE_CACHE"
cd "$DRILL_APP1_HOME" || exit 2
export DRISHTI_LAKE_HASH; DRISHTI_LAKE_HASH=$(cd "$W" && python3 tools/drillkit/lake_cache.py hash)
export DRISHTI_RUPAKA_HOME=$DRILL_RUPAKA_HOME DRISHTI_FRAMEWORK=$DRILL_FW_HOME_APP1 DRISHTI_HOME=$DRILL_FW_HOME_APP1 DRISHTI_LOCAL_MAVEN_REPO=$DRILL_APP1_M2 DRISHTI_LAKE_CACHE=$DRILL_APP1_LAKE_CACHE
export DRISHTI_APP_HOME=$DRILL_APP1_STATE/app DRISHTI_ENVS=$DRILL_APP1_STATE/envs APP_TEST_APP_HOME=$DRILL_APP1_STATE/app; mkdir -p "$DRISHTI_APP_HOME" "$DRISHTI_ENVS" "$DRILL_APP1_STATE/out" "$DRILL_APP1_M2"
[ -d "$DRILL_APP1_M2/com" ] || cp -a "$DRILL_FW_M2/." "$DRILL_APP1_M2/"
D1="tools/drill.py --framework $DRILL_FW_HOME_APP1 --maven-repo $DRILL_APP1_M2 --tail $DRILL_RUPAKA_M2 --out $DRILL_APP1_STATE/out ${DRILL_APP1_ARGS:-}"
echo "== app1-java start $(date '+%F %T')"; python3 $D1 --parts preflight,build,pack,install,start,goldens,it || { RED=1; echo "== app1-java FAILED (rc recorded; the console part still runs)"; }
export APP_TEST_RUPAKA=$DRILL_RUPAKA_HOME
echo "== app1-console start $(date '+%F %T')"; timeout "$DRILL_APP1_CONSOLE_TIMEOUT" python3 $D1 --parts console,browser || { RED=1; echo "== app1-console FAILED (rc recorded)"; }
exit $RED
