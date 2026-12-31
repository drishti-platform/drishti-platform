#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg 7: the cluster. Three nodes through clusterctl (start cluster) on the proof home copy, a forwarded view and a scatter query answered through a member that does not
# hold the data, then the Net* test group alone under the drill's port flock. Ports 18950/18951/18952, console 17950 (never the owner's stack ports).
LEG=cluster; . "$(dirname "$(readlink -f "$0")")/lib.sh"; : > "$PL/$LEG.transcript"; RED=0
H=$DRILL_FW_HOME_PROOF; E=$ST/envs-cluster; SD=$ST/stack-cluster; DD=$H/data
smoke && export DRILL_SKIP_NET=1      # smoke: the 3-node start and a forwarded view; the Net* group is the full run
rm -rf "$E" "$SD" "$DD/stack" "$DD/delta/demo"; mkdir -p "$E" "$SD"; export DRISHTI_ENVS=$E
cp -a "$W/deploy/stack/." "$SD/"; rm -f "$SD/secrets.env"
# the leg's ports are a COMMAND-LINE override (command line > environment > cluster file): the committed stack copy stays the owner's, nothing is renumbered in a file
# and no persisted node.yaml / peers / dev.ini can carry an owner port into the leg (B07; i10b: members advertised 18480/18791).
PORTS=(--port drishti-main=18950 --port drishti-b=18951 --port drishti-c=18952 --console-port 17950)
for v in $(compgen -e | grep -E '^DRISHTI_STACK_(PORT|CONSOLE_PORT|HOST|SEED_URL)'); do unset "$v"; say INFO "removed from the environment: $v"; done
cd "$H" || exit 2
LAKE=$(shared_lake) || { say FAIL "the shared lake is not built"; exit 1; }
mkdir -p "$DD/delta"; cp -a "$LAKE" "$DD/delta/demo"; say INFO "demo lake copied from $LAKE"
for n in drishti-main drishti-b drishti-c; do mkdir -p "$DD/stack/nodes/$n/data/delta" && cp -a "$LAKE" "$DD/stack/nodes/$n/data/delta/demo" && say INFO "lake on node $n"; done
chk setup python3 tools/drishti.py setup drishti --envs-dir "$E" --home "$H"
( flock -x 9; DRISHTI_MODULES_HOME="$H/modules" python3 tools/drishti.py --settings "$E/dev.ini" start cluster --cluster "$SD/stack.yaml" "${PORTS[@]}" >> "$PL/$LEG.transcript" 2>&1 ) 9> "${DRILL_PORT_LOCK:-$HOME/.cache/drishti-lanes/drill-ports.lock}" || { say FAIL "start cluster rc $?"; RED=1; }
for p in 18950 18951 18952; do wait_up "http://127.0.0.1:$p/actuator/health" 240 && say OK "node $p answers" || { say FAIL "node $p does not answer"; RED=1; }; done
wait_up "http://127.0.0.1:17950/readyz" 120 && say OK "console answers" || { say FAIL "console 17950 does not answer"; RED=1; }
python3 tools/drishti.py --settings "$E/dev.ini" status --cluster "$SD/stack.yaml" "${PORTS[@]}" >> "$PL/$LEG.transcript" 2>&1
export DRISHTI_TOKEN_SECRET=$(sed -n "s/^DRISHTI_TOKEN_SECRET=//p" "$SD/secrets.env" | head -1); mint; export DRISHTI_USER=drishti-dev-admin
H1="$TOKH"
sleep 20     # gossip
m=$(curl -s -m 20 -H "$H1" http://127.0.0.1:18951/api/v1/net/members); say INFO "members via b: $(echo "$m" | head -c 600)"
n=$(echo "$m" | grep -o '"alive"\|"ALIVE"' | wc -l); [ "$n" -ge 3 ] && say OK "3 members alive" || { say FAIL "fewer than 3 members alive ($n)"; RED=1; }
cli() { python3 tools/drishti.py --settings "$E/dev.ini" "$@"; }
SRC=$(curl -s -m 30 -H "$TOKH" http://127.0.0.1:18950/api/v1/pivot/sources | python3 -c "import json,sys;d=json.load(sys.stdin);d=d.get(\"sources\",d) if isinstance(d,dict) else d;x=d[0];print(x if isinstance(x,str) else x.get(\"id\") or x.get(\"name\") or x.get(\"source\"))"); chk "forwarded view: a pivot on $SRC asked of node b" cli pivot run --source "$SRC" --values "count()" --server http://127.0.0.1:18951
chk "forwarded view: the same on node c" cli pivot run --source "$SRC" --values "count()" --server http://127.0.0.1:18952
code=$(curl -s -o "$PL/cluster-scatter.out" -w '%{http_code}' -m 60 -H "$H1" "http://127.0.0.1:18951/api/v1/search?q=economy%20limit%203"); say INFO "scatter query via b -> $code $(head -c 300 "$PL/cluster-scatter.out" | tr '\n' ' ')"
[ "$code" = 200 ] && say OK "scatter query answers" || { say FAIL "scatter query -> $code"; RED=1; }
grep -h "net:to\|net:from" "$DD"/stack/nodes/*/logs/*.log "$DD"/logs/*.log 2>/dev/null | head -5 >> "$PL/$LEG.transcript"
python3 tools/drishti.py --settings "$E/dev.ini" stop cluster --cluster "$SD/stack.yaml" "${PORTS[@]}" >> "$PL/$LEG.transcript" 2>&1
for p in 18950 18951 18952 17950; do curl -s -m 3 -o /dev/null "http://127.0.0.1:$p/" && { say FAIL "port $p still answers after stop"; RED=1; }; done
cp -f "$DD"/stack/nodes/*/logs/*.log "$PL/" 2>/dev/null
n=$(cat "$DD"/stack/nodes/*/logs/*.log 2>/dev/null | grep -c " ERROR "); say INFO "ERROR lines in the node logs: $n"; [ "$n" = 0 ] || { say FAIL "$n ERROR lines"; RED=1; }
rm -rf "$DD/delta/demo"
[ -n "$DRILL_SKIP_NET" ] && { say INFO "Net* group not re-run (attempt 4 scope)"; cp -f "$DD"/stack/nodes/*/logs/*.log "$PL/" 2>/dev/null; exit $RED; }
# the Net* group alone, under the drill's port flock (the framework leg is over: nothing else holds the ports)
cd "$W"
( flock -x 9; ./mvnw -B -o -fae test -pl kernel/drishti-server -am -Dtest='com.ash.drishtiplatform.framework.server.net.*Test' -Dsurefire.failIfNoSpecifiedTests=false -Dmaven.repo.local="$DRISHTI_LOCAL_MAVEN_REPO" -Ddrishti.engines.home="$DRISHTI_ENGINES_HOME" > "$PL/cluster-net-group.log" 2>&1 ) 9> "${DRILL_PORT_LOCK:-$HOME/.cache/drishti-lanes/drill-ports.lock}"
rc=$?; grep -E "Tests run:.*Fail|BUILD" "$PL/cluster-net-group.log" | tail -3 | tee -a "$PL/$LEG.transcript"; [ $rc = 0 ] && say OK "Net* group green" || { say FAIL "Net* group rc $rc"; RED=1; }
exit $RED
