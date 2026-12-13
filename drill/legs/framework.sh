#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg framework: the framework's own drill (tools/drill.sh), one run. DRILL_FW_MODE: --full (default) or --resume. The framework drill is the owner of its parts, journal and -rs.
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=framework
cd "$W" || exit 2
exec tools/drill.sh "${DRILL_FW_MODE:---full}" --no-push --keep-going --mask-indexer
