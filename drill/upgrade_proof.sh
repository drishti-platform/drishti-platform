#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# The upgrade proof: a copy of a stack snapshot upgraded to a new build, started on ports 28480/28791/28792 and console 27480, asked, stopped.
# Run by drill/legs/upgrade.sh: BUILD (the home folder of a clean-room run: its checkouts, built jar, Maven repository), SNAPSHOT (drill/stack_snapshot.sh),
# OUT (the copy, removed first), EVIDENCE (logs and checks). DRISHTI_PYTHON, DRILL_JAVA_HOME from drill.env. The snapshot is only read.
# var.access-default = all is kept, the Events server is not started, every module is on for the administrator.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
: "${BUILD:?}" "${SNAPSHOT:?}" "${OUT:?}" "${EVIDENCE:?}" "${DRISHTI_PYTHON:?}" "${DRILL_JAVA_HOME:?}" "${TMPDIR:?}"
R=$BUILD/IdeaProjects/drishti-platform; NEW=$R/drishti; M2=$BUILD/.m2/repository; P=$OUT; E=$EVIDENCE; PY=$DRISHTI_PYTHON; J=$DRILL_JAVA_HOME
SNAPSHOT=$(cd "$SNAPSHOT" && pwd -P) || exit 2
. "$SNAPSHOT/origin.env" || exit 2      # OWN, ENVDIR, APPDIR: where the snapshot was taken, to rewrite and to refuse
LOG=$E/steps.log; note() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }; end() { note "END: $*"; exit 1; }
ss -ltnH | grep -qE ':(28480|28791|28792|27480) ' && { echo "a port of 28480, 28791, 28792, 27480 is taken"; exit 1; }
[ "$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" -ge $((24*1024*1024)) ] || { echo "less than 24 GB of memory available"; exit 1; }
ls "$R"/drishti-banking/modules/banking/java/banking-service/target/*.jar >/dev/null 2>&1 || { echo "Banking is not built in $R/drishti-banking"; exit 1; }
rm -rf "$P" "$E"; mkdir -p "$E" "$P/envs/stack/distributions" "$P/apps" "$P/dmods" "$P/tmp"
note "START upgrade proof: snapshot $(cat "$SNAPSHOT/ID"), new build $NEW"
rsync -a --exclude .git --exclude /data --exclude /target --exclude /tmp "$NEW/" "$P/home/" && rsync -a "$SNAPSHOT/home/" "$P/home/" && rsync -a "$SNAPSHOT/app/" "$P/apps/banking/" &&
  rsync -a "$SNAPSHOT/envs/" "$P/envs/" || end "the copy failed"
chmod -R u+w "$P"; chmod 600 "$P/envs/banking.ini" "$P/envs/stack/secrets.env"
sed -i 's/18480/28480/;s/18791/28791/;s/18792/28792/;s/17480/27480/' "$P/envs/stack/stack.yaml"
rm -rf "$P"/home/data/net/* "$P"/home/data/stack/nodes/*/data/net/*
adapt() { local f; for f in "$P"/envs/*.ini "$P"/envs/stack/{stack.yaml,member.ini,stack.ini} $(find "$P/envs/stack/nodes" -type f -name '*.yaml'); do sed -i "s#$OWN#$P/home#g;s#$APPDIR#$P/apps/banking#g;s#$ENVDIR#$P/envs#g" "$f"; done; }; adapt
for d in banking risk; do [ -f "$P/apps/banking/distribution/drishti.$d.yaml" ] && ln -sfn "$P/apps/banking/distribution/drishti.$d.yaml" "$P/envs/stack/distributions/drishti.$d.yaml"; done
ln -sfn "$P/home/config/distributions/kernel.yaml" "$P/envs/stack/distributions/kernel.yaml"
run() { env -i HOME="$HOME" USER="${USER:-drill}" PATH="$J/bin:$(dirname "$PY"):/usr/bin:/bin" JAVA_HOME="$J" DRISHTI_JAVA_HOME="$J" LANG=C.UTF-8 TMPDIR="$P/tmp" DRISHTI_ENVS="$P/envs" DRISHTI_PYTHON="$PY" \
  DRISHTI_CONSOLE__PLUGINS__DIRS="$P/apps/banking/console-plugins" DRISHTI_RUPAKA_HOME="$R/drishti-rupaka" PYTHONPATH="$(ls "$P"/home/lib/wheels/*.whl 2>/dev/null | paste -sd:):${DRILL_PYOVERLAY:-}" \
  bash -c 'set -a; . "$0"; set +a; exec "$@"' "$P/envs/stack/secrets.env" "$@"; }
step() { local n=$1; shift; "$@" > "$E/$n.log" 2>&1; local rc=$?; note "$n rc=$rc"; return $rc; }
cd "$P/home" || exit 2
# the upgrade's steps: the old packages out, the new application and the Python modules in
mkdir -p "$P/old-modules/app" "$P/old-modules/data-stack"; mv "$P"/apps/banking/modules/*.dmod "$P/old-modules/app/" 2>/dev/null; mv "$P"/home/data/stack/modules/*.dmod "$P/old-modules/data-stack/" 2>/dev/null
APPPY=("$PY" "$R/drishti-banking/tools/app.py" --framework "$P/home" --maven-repo "$M2" --risk-home "$R/drishti-risk" --app-home "$P/apps/banking" --envs "$P/envs")
step d-pack run "${APPPY[@]}" pack || end "Banking's pack against the copy's jar is red ($E/d-pack.log)"
step d-install run "${APPPY[@]}" install || end "Banking's install is red ($E/d-install.log)"
adapt; rm -f "$P"/home/data/tmp/resolved/*.json
JAR=$P/home/lib/drishti-server-exec.jar; MODS=(); D=$P/apps/banking/distribution/drishti.banking.yaml
for m in sa_cva_py sa_ccr_py large_exposures_py; do [ -d "$R/drishti-modules/modules/$m" ] || continue; MODS+=("$m")
  step "e-pack-$m" run java -jar "$JAR" module pack "$R/drishti-modules/modules/$m" --out "$P/dmods" || end "module pack $m is red"
done
if [ ${#MODS[@]} -gt 0 ]; then step e-install-python-modules run java -jar "$JAR" module install "$P/dmods" --into "$P/apps/banking/modules" || end "module install of the Python modules is red"; fi
for m in "${MODS[@]}"; do grep -q "^- id: $m\$" "$D" || sed -i "/^lenses:/i - id: $m\n  required: false" "$D"; done
grep -q '^drishti.module.banking.var.access-default' "$P/envs/banking.ini" || printf '\ndrishti.module.banking.var.access-default = all\n' >> "$P/envs/banking.ini"
# the copy must name no folder of the stack it was taken from
OWNRE="($OWN|$ENVDIR|$APPDIR|~/drishti-(envs|apps))([/\"' ,:]|\$)"
grep -rlIE "$OWNRE" "$P/envs" "$P/apps/banking/distribution" "$P/home/config" 2>/dev/null | while IFS= read -r f; do grep -vE '^\s*[#;]' "$f" | grep -qE "$OWNRE" && echo "$f"; done > "$E/names-owner.txt"
[ ! -s "$E/names-owner.txt" ] || end "the copy's settings name the snapshot's own folders, nothing started ($E/names-owner.txt)"
T0=$(date +%FT%T); S=(tools/drishti.py --settings "$P/envs/base.ini,$P/envs/banking.ini,$P/envs/stack-dist.ini"); C=(--cluster "$P/envs/stack/stack.yaml")
stop_copy() { step j-stop run "$PY" "${S[@]}" stop cluster "${C[@]}"; }
trap 'stop_copy; exit 1' INT TERM
step g-start run "$PY" "${S[@]}" start cluster "${C[@]}"; src=$?
step h-doctor run "$PY" "${S[@]}" doctor --acceptance --console http://127.0.0.1:27480 --server http://127.0.0.1:28480 --wait 300; drc=$?
step i-status run "$PY" "${S[@]}" status "${C[@]}"
run env P="$P" E="$E" T0="$T0" OWNERS="$OWN:$ENVDIR:$APPDIR" "$PY" "$HERE/upgrade_checks.py" > "$E/checks.log" 2>&1; crc=$?
run env PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}" "$PY" "$HERE/upgrade_var_page.py" http://127.0.0.1:27480 drishti-dev-admin "$E/var-page.png" >> "$E/checks.log" 2>&1 || crc=1
stop_copy; sleep 3; ss -ltnH | grep -qE ':(28480|28791|28792|27480) ' && echo "FAIL a port of the copy is still open" >> "$E/checks.log"
cat "$E/checks.log"; f=$(grep -c '^FAIL' "$E/checks.log")
note "END upgrade proof start rc=$src, doctor rc=$drc, checks rc=$crc: $(grep -c '^PASS' "$E/checks.log") passed, $f failed"
[ "$src" = 0 ] && [ "$drc" = 0 ] && [ "$crc" = 0 ] && [ "$f" = 0 ]
