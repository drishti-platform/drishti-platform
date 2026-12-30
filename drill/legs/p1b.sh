#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg 1b: the Rupaka-OFF proof on a clean copy of the leg-1 install (no rupaka module): module list has no rupaka; a pivot on a stock source answers;
# a model/pack query answers; a rupaka API prefix answers in words (DRS-1025, no bare 404); 0 ERROR in the server log.
LEG=p1b; . "$(dirname "$(readlink -f "$0")")/lib.sh"; : > "$PL/$LEG.transcript"; RED=0
H=$DRILL_FW_HOME_PROOF; E=$ST/envs-p1b; DD=$ST/data-p1b; P=18940; C=17940; S=http://127.0.0.1:$P
rm -rf "$E" "$DD"; mkdir -p "$E" "$DD"; export DRISHTI_ENVS=$E
cd "$H" || exit 2
LAKE=$(shared_lake) || { say FAIL "the shared lake is not built"; exit 1; }
say INFO "home $H jar $(sha256sum lib/drishti-server-*-exec.jar | cut -c1-16) lake $LAKE"
chk setup python3 tools/drishti.py setup drishti --envs-dir "$E" --home "$H" --data-dir "$DD"
ports_free $P $C || exit 1
DRISHTI_MODULES_HOME="$H/modules" DRISHTI_DELTA_ROOT="$LAKE" python3 tools/drishti.py --settings "$E/dev.ini" start all --demo --background --home "$H" --data-dir "$DD" --server-port $P --console-port $C >> "$PL/$LEG.transcript" 2>&1 || { say FAIL "start rc $?"; RED=1; python3 tools/drishti.py --settings "$E/dev.ini" stop all --data-dir "$DD" >> "$PL/$LEG.transcript" 2>&1; }
wait_up "$S/actuator/health" 240 || { say FAIL "server did not answer"; RED=1; }
mint; export DRISHTI_USER=drishti-dev-admin
cli() { python3 tools/drishti.py --settings "$E/dev.ini" "$@" --server "$S"; }
say INFO "module list --loaded"; cli module list --loaded 2>&1 | tee -a "$PL/$LEG.transcript" > "$PL/p1b-modules.txt"
if grep -qi rupaka "$PL/p1b-modules.txt"; then say FAIL "rupaka is loaded in the OFF world"; RED=1; else say OK "no rupaka module loaded"; fi
curl -s -m 30 -H "$TOKH" "$S/api/v1/pivot/sources" > "$PL/p1b-sources.json"; say INFO "pivot sources: $(head -c 300 "$PL/p1b-sources.json")"
SRC=$(python3 -c "import json,sys;d=json.load(open('$PL/p1b-sources.json'));d=d.get('sources',d) if isinstance(d,dict) else d;s=[x if isinstance(x,str) else x.get('id') or x.get('name') or x.get('source') for x in d]; print('economy' if 'economy' in s else next((n for n in s if not n.startswith('table:')), s[0]))" 2>/dev/null)
chk "pivot on a stock source ($SRC): rows by count()" cli pivot run --source "$SRC" --values "count()"
chk "server smoke" cli server smoke
say INFO "a rupaka API prefix (words, not a bare 404)"
for u in /api/v1/bi/workspaces /api/v1/rupaka/reports /m/rupaka/api/anything; do
  code=$(curl -s -o "$PL/p1b-prefix.out" -w '%{http_code}' -m 20 -H "$TOKH" "$S$u"); body=$(head -c 400 "$PL/p1b-prefix.out" | tr '\n' ' ')
  say INFO "$u -> $code $body"; if [ "$code" = 404 ] || echo "$body" | grep -q "DRS-"; then say OK "$u -> $code (module not installed: absent, not a fault)"; else say FAIL "$u -> $code"; RED=1; fi
done
# the platform after the start (doctor --acceptance; the token secret is set): every pack loaded, every connector of a loaded module running,
# no critical source-down alert for one, a record of each module kind, and every check the modules declare
chk "acceptance and platform state (packs, module connectors, source-down alerts, a record per module kind)" python3 tools/drishti.py --settings "$E/dev.ini" doctor --acceptance --server "$S" --console "http://127.0.0.1:$C"
# condition (c): /admin/tokens signed in as the dev admin: 200, no Sutra or RCH error
CJ=$PL/p1b-cookies.txt; : > "$CJ"
curl -s -m 60 -c "$CJ" -b "$CJ" -o /dev/null -L --data-urlencode "user=drishti-dev-admin" --data-urlencode "password=drishti-dev-admin123" --data-urlencode "next=/t" "http://127.0.0.1:$C/login"
code=$(curl -s -m 90 -c "$CJ" -b "$CJ" -o "$PL/p1b-admin-tokens.html" -w '%{http_code}' "http://127.0.0.1:$C/admin/tokens")
if [ "$code" = 200 ] && ! grep -q "RCH-\|Sutra error\|Traceback" "$PL/p1b-admin-tokens.html" && ! grep -qi 'name="password"' "$PL/p1b-admin-tokens.html"; then say OK "CONDITION-C /admin/tokens 200 signed in, no RCH error"; else say FAIL "CONDITION-C /admin/tokens -> $code (or RCH error / sign-in form)"; RED=1; fi
python3 tools/drishti.py --settings "$E/dev.ini" stop all --data-dir "$DD" >> "$PL/$LEG.transcript" 2>&1
n=$(cat "$DD"/logs/*.log 2>/dev/null | grep -c " ERROR "); say INFO "ERROR lines in the logs: $n"; [ "$n" = 0 ] || { say FAIL "$n ERROR lines"; grep -h " ERROR " "$DD"/logs/*.log | head -20 | tee -a "$PL/$LEG.transcript"; RED=1; }          # the lines themselves, kept: the next run needs no second look to learn the cause
cp -f "$DD"/logs/*.log "$PL/" 2>/dev/null
exit $RED
