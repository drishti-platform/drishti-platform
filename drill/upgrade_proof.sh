#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# The upgrade proof: a copy of a stack snapshot upgraded to a new build, started on ports 28480/28791/28792 and console 27480, asked, stopped.
# Run by drill/legs/upgrade.sh: BUILD (the home folder of a clean-room run: its checkouts, built jar, Maven repository), SNAPSHOT (drill/stack_snapshot.sh),
# OUT (the copy, removed first), EVIDENCE (logs and checks). DRISHTI_PYTHON, DRILL_JAVA_HOME from drill.env. The snapshot is only read.
# var.access-default = all is kept, the Events server is not started, every module is on for the administrator.
# The copy holds the stack's secrets: made under umask 077; the build's steps (pack, install) run without them; stdout (the leg's log, which evidence may read) holds
# only the lines of steps.log and the PASS and FAIL lines of checks.log. Under UPGRADE_MEM_GB (24) of available memory it waits up to UPGRADE_MEM_WAIT_S (1200) seconds.
set -u
umask 077
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
: "${BUILD:?}" "${SNAPSHOT:?}" "${OUT:?}" "${EVIDENCE:?}" "${DRISHTI_PYTHON:?}" "${DRILL_JAVA_HOME:?}" "${TMPDIR:?}"
R=$BUILD/IdeaProjects/drishti-platform; NEW=$R/drishti; M2=$BUILD/.m2/repository; P=$OUT; E=$EVIDENCE; PY=$DRISHTI_PYTHON; J=$DRILL_JAVA_HOME
SNAPSHOT=$(cd "$SNAPSHOT" && pwd -P) || exit 2
. "$SNAPSHOT/origin.env" || exit 2      # OWN, ENVDIR, APPDIR: where the snapshot was taken, to rewrite and to refuse
LOG=$E/steps.log; note() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }; end() { note "END: $*"; exit 1; }
ss -ltnH | grep -qE ':(28480|28791|28792|27480) ' && { echo "a port of 28480, 28791, 28792, 27480 is taken"; exit 1; }
# beside app1 and stores the machine may be short for a while: a bounded wait, then red
need=${UPGRADE_MEM_GB:-24}; until_s=$(( $(date +%s) + ${UPGRADE_MEM_WAIT_S:-1200} )); said=""
until [ "$(awk '/^MemAvailable:/{print $2}' "${UPGRADE_MEMINFO:-/proc/meminfo}")" -ge $((need*1024*1024)) ]; do
  [ "$(date +%s)" -lt "$until_s" ] || { echo "less than $need GB of memory available, after waiting"; exit 1; }
  [ -n "$said" ] || echo "waiting for $need GB of available memory ($(date '+%F %T'))"; said=1; sleep "${UPGRADE_MEM_POLL_S:-30}"
done
ls "$R"/drishti-banking/modules/banking/java/banking-service/target/*.jar >/dev/null 2>&1 || { echo "Banking is not built in $R/drishti-banking"; exit 1; }
rm -rf "$P" "$E"; mkdir -p "$E" "$P/envs/stack/distributions" "$P/apps" "$P/dmods" "$P/tmp"; chmod 700 "$P" "$E"
note "START upgrade proof: snapshot $(cat "$SNAPSHOT/ID"), new build $NEW"
rsync -a --exclude .git --exclude /data --exclude /target --exclude /tmp "$NEW/" "$P/home/" && rsync -a "$SNAPSHOT/home/" "$P/home/" && rsync -a "$SNAPSHOT/app/" "$P/apps/banking/" &&
  rsync -a "$SNAPSHOT/envs/" "$P/envs/" || end "the copy failed"
mkdir -p "$P/home/data/run"; for n in "$P"/home/data/stack/nodes/*/data; do [ -d "$n" ] && mkdir -p "$n/run"; done   # the snapshot leaves the run folders out (stack_snapshot.sh); a started stack has them, and a server refuses a data folder without one
chmod -R u+w,go-rwx "$P"
rm -rf "$P"/home/data/net/* "$P"/home/data/stack/nodes/*/data/net/*
adapt() { local f; for f in "$P"/envs/*.ini "$P"/envs/stack/{stack.yaml,member.ini,stack.ini} $(find "$P/envs/stack/nodes" -type f -name '*.yaml'); do sed -i "s#$OWN#$P/home#g;s#$APPDIR#$P/apps/banking#g;s#$ENVDIR#$P/envs#g" "$f"; done; }; adapt
for d in banking risk; do [ -f "$P/apps/banking/distribution/drishti.$d.yaml" ] && ln -sfn "$P/apps/banking/distribution/drishti.$d.yaml" "$P/envs/stack/distributions/drishti.$d.yaml"; done
ln -sfn "$P/home/config/distributions/kernel.yaml" "$P/envs/stack/distributions/kernel.yaml"
# plain: no secret in the environment (the build's steps, whose logs are long); run: the stack's secrets (start, ask, stop)
plain() { env -i HOME="$HOME" USER="${USER:-drill}" PATH="$J/bin:$(dirname "$PY"):/usr/bin:/bin" JAVA_HOME="$J" DRISHTI_JAVA_HOME="$J" LANG=C.UTF-8 TMPDIR="$P/tmp" DRISHTI_ENVS="$P/envs" DRISHTI_PYTHON="$PY" \
  DRISHTI_CONSOLE__PLUGINS__DIRS="$P/apps/banking/console-plugins" DRISHTI_RUPAKA_HOME="$R/drishti-rupaka" PYTHONPATH="$(ls "$P"/home/lib/wheels/*.whl 2>/dev/null | paste -sd:):${DRILL_PYOVERLAY:-}" "$@"; }
run() { plain bash -c 'set -a; . "$0"; set +a; exec "$@"' "$P/envs/stack/secrets.env" "$@"; }
step() { local n=$1; shift; "$@" > "$E/$n.log" 2>&1; local rc=$?; note "$n rc=$rc"; return $rc; }
cd "$P/home" || exit 2
# the upgrade's steps: the old packages out, the new application in, and the Python sample modules the installation already had
mkdir -p "$P/old-modules/app" "$P/old-modules/data-stack"; mv "$P"/apps/banking/modules/*.dmod "$P/old-modules/app/" 2>/dev/null; mv "$P"/home/data/stack/modules/*.dmod "$P/old-modules/data-stack/" 2>/dev/null
APPPY=("$PY" "$R/drishti-banking/tools/app.py" --framework "$P/home" --maven-repo "$M2" --risk-home "$R/drishti-risk" --app-home "$P/apps/banking" --envs "$P/envs")
step d-pack plain "${APPPY[@]}" pack || end "Banking's pack against the copy's jar is red ($E/d-pack.log)"
step d-install plain "${APPPY[@]}" install || end "Banking's install is red ($E/d-install.log)"
adapt; rm -f "$P"/home/data/tmp/resolved/*.json
JAR=$P/home/lib/drishti-server-exec.jar; MODS=(); D=$P/apps/banking/distribution/drishti.banking.yaml
for m in sa_cva_py sa_ccr_py large_exposures_py; do [ -d "$R/drishti-modules/modules/$m" ] && compgen -G "$P/old-modules/*/$m-*.dmod" > /dev/null || continue; MODS+=("$m")
  step "e-pack-$m" plain java -jar "$JAR" module pack "$R/drishti-modules/modules/$m" --out "$P/dmods" || end "module pack $m is red"
done
if [ ${#MODS[@]} -gt 0 ]; then step e-install-python-modules plain java -jar "$JAR" module install "$P/dmods" --into "$P/apps/banking/modules" || end "module install of the Python modules is red"; fi
for m in "${MODS[@]}"; do grep -q "^- id: $m\$" "$D" || sed -i "/^lenses:/i - id: $m\n  required: false" "$D"; done
grep -q '^drishti.module.banking.var.access-default' "$P/envs/banking.ini" || printf '\ndrishti.module.banking.var.access-default = all\n' >> "$P/envs/banking.ini"
# the copy must name no folder of the stack it was taken from
OWNRE="($OWN|$ENVDIR|$APPDIR|~/drishti-(envs|apps))([/\"' ,:]|\$)"
grep -rlIE "$OWNRE" "$P/envs" "$P/apps/banking/distribution" "$P/home/config" 2>/dev/null | while IFS= read -r f; do grep -vE '^\s*[#;]' "$f" | grep -qE "$OWNRE" && echo "$f"; done > "$E/names-owner.txt"
[ ! -s "$E/names-owner.txt" ] || end "the copy's settings name the snapshot's own folders, nothing started ($E/names-owner.txt)"
# the ports move to 28xxx in every settings file; then nothing that came from the snapshot may still name one of the old ones
"$PY" -B "$HERE/upgrade_ports.py" "$P" > "$E/ports.txt" 2>&1 || end "the copy still names a port of the stack it was taken from, nothing started ($E/ports.txt)"
T0=$(date +%FT%T); S=(tools/drishti.py --settings "$P/envs/base.ini,$P/envs/banking.ini,$P/envs/stack-dist.ini"); C=(--cluster "$P/envs/stack/stack.yaml")
stop_copy() { step j-stop run "$PY" "${S[@]}" stop cluster "${C[@]}"; }
trap 'stop_copy; exit 1' INT TERM
step g-start run "$PY" "${S[@]}" start cluster "${C[@]}"; src=$?
step h-doctor run "$PY" "${S[@]}" doctor --acceptance --console http://127.0.0.1:27480 --server http://127.0.0.1:28480 --wait 300; drc=$?
step h-doors run "$PY" "${S[@]}" doors --console http://127.0.0.1:27480 --server http://127.0.0.1:28480 --json "$E/doors-upgrade.json"; orc=$?
step i-status run "$PY" "${S[@]}" status "${C[@]}"
run env P="$P" E="$E" T0="$T0" OWNERS="$OWN:$ENVDIR:$APPDIR" "$PY" "$HERE/upgrade_checks.py" > "$E/checks.log" 2>&1; crc=$?
run env PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}" "$PY" "$HERE/upgrade_var_page.py" http://127.0.0.1:27480 drishti-dev-admin "$E/var-page.png" >> "$E/checks.log" 2>&1 || crc=1
stop_copy; sleep 3; ss -ltnH | grep -qE ':(28480|28791|28792|27480) ' && echo "FAIL a port of the copy is still open" >> "$E/checks.log"
grep -E '^(PASS|WARN|FAIL)' "$E/checks.log"; f=$(grep -c '^FAIL' "$E/checks.log")
note "END upgrade proof start rc=$src, doctor rc=$drc, doors rc=$orc, checks rc=$crc: $(grep -c '^PASS' "$E/checks.log") passed, $f failed, $(grep -c '^WARN' "$E/checks.log") warned"
[ "$src" = 0 ] && [ "$drc" = 0 ] && [ "$orc" = 0 ] && [ "$crc" = 0 ] && [ "$f" = 0 ]
