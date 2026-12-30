#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg homes: the home copies (rupaka, app1, app2, proof) of the ONE install: sdk built against the framework jar, then a full copy of the checkout; every .dmod is verified against the jar.
# Each home gets a git folder of its own at the checkout's commit (objects borrowed from the checkout, index from HEAD, nothing checked out), so the
# checks that ask git (tracked files, the documents' links, the release tags) read the home as the commit it is a copy of. The lake cache of a home goes with the old copy.
# The sdk build cleans the modules it builds: the API Javadoc of the checkout is kept aside and put back (lib.sh keep_apidocs), never wiped.
. "$(dirname "$(readlink -f "$0")")/lib.sh"; LEG=homes; RED=0
# makes: DRILL_FW_HOME_RUPAKA DRILL_FW_HOME_APP1 DRILL_FW_HOME_APP2 DRILL_FW_HOME_PROOF
cd "$W" || exit 2
JAR=$(ls "$DRILL_FW_LIB"/drishti-server-*-exec.jar 2>/dev/null | head -1); FWK=$DRILL_FW_LIB/leg-keys/framework.key      # the framework leg's jar and its key (drill/legkeys.py)
if smoke; then [ -n "$JAR" ] || { echo "no exec jar in $W/lib: home copies NOT made"; exit 1; }      # a smoke run checks a built set: its jar predates the chain
else [ -n "$JAR" ] && [ -f "$FWK" ] && ! [ "$JAR" -nt "$FWK" ] || { echo "no exec jar in $DRILL_FW_LIB that the framework leg of the current key made (its stamp $FWK, the jar not newer): home copies NOT made"; exit 1; }; fi
keep_apidocs "$ST/homes-apidocs" || { echo "the API Javadoc could not be kept aside ($ST/homes-apidocs)"; exit 1; }
python3 tools/drishti.py build sdk --framework; rc=$?
put_apidocs "$ST/homes-apidocs" || { echo "the API Javadoc could not be put back from $ST/homes-apidocs"; exit 1; }
[ $rc = 0 ] || exit 1
SHA=$(git -C "$W" rev-parse HEAD) || exit 1
[ -n "${DRILL_APP1_LAKE_CACHE:-}" ] && rm -rf "$DRILL_APP1_LAKE_CACHE"      # built from the old app1 home: never reused by the new copy
for h in "$DRILL_FW_HOME_RUPAKA" "$DRILL_FW_HOME_APP1" "$DRILL_FW_HOME_APP2" "$DRILL_FW_HOME_PROOF"; do
  mkdir -p "$h"; rsync -a --delete --exclude .git --exclude 'data/tmp' --exclude 'drishti-console/.venv' "$W/" "$h/" || exit 1
  home_git "$h" "$W" "$SHA" || { echo "home $h: no git folder at $SHA"; exit 1; }
  sed -i "s#file://$W/sdk/repo#file://$h/sdk/repo#" "$h/sdk/settings.xml" || exit 1      # the clone's sdk is removed after a green leg (clean.py): each home's settings name its own repo
done
for h in "$DRILL_FW_HOME_RUPAKA" "$DRILL_FW_HOME_APP1" "$DRILL_FW_HOME_APP2" "$DRILL_FW_HOME_PROOF"; do
  echo "home $h jar $(sha256sum "$h"/lib/drishti-server-*-exec.jar | cut -c1-16)"
  for d in "$h"/modules/*.dmod; do python3 tools/drishti.py module verify "$d" --jar "$(ls "$h"/lib/drishti-server-*-exec.jar | head -1)" --first-party "$h/modules/first-party.yaml" >/dev/null 2>&1 || { echo "VERIFY FAILED: $d"; RED=1; }; done
done
exit $RED
