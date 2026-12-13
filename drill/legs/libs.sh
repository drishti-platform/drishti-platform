#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg libs: the libraries lake -> api -> engines -> risk -> ai, clean install WITH tests into the drill Maven repository (chain.sh stops on a red here: every later leg builds on these).
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=libs; RED=0
for r in drishti-lake drishti-api drishti-engines drishti-risk drishti-ai; do
  X=""; [ "$r" = drishti-ai ] && X="-Ddrishti.api.version=${DRILL_API_VERSION:?DRILL_API_VERSION is not set (the API artefact version the AI library builds against)}"
  echo "== lib $r $(date '+%F %T') commit $(git -C "$DRILL_ROOT/$r" rev-parse --short HEAD)"
  ( cd "$DRILL_ROOT/$r/java" && ./mvnw -B -o clean install $X -Dmaven.repo.local="$DRISHTI_LOCAL_MAVEN_REPO" ) || { echo "== lib $r FAILED"; RED=1; break; }
done
exit $RED
