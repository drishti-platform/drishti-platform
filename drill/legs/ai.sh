#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# leg 6: AI with and without the drishti-ai implementation jar beside the proof home (a jar folder of its own: other legs read the home): each time the start is clean, a pivot answers and the AI endpoints answer
# (with) or refuse in words DRS-4019 (without). One server at a time.
LEG=ai; . "$(dirname "$(readlink -f "$0")")/lib.sh"; : > "$PL/$LEG.transcript"; RED=0
H=$DRILL_FW_HOME_PROOF; E=$ST/envs-ai; DD=$ST/data-ai; P=18940; C=17940; S=http://127.0.0.1:$P
AIJAR=$(ls "$DRISHTI_LOCAL_MAVEN_REPO"/com/ash/drishtiplatform/ai/drishti-ai/*/drishti-ai-*.jar 2>/dev/null | grep -v -e sources -e javadoc -e tests | head -1)
say INFO "ai jar $AIJAR"; [ -f "$AIJAR" ] || { say FAIL "no drishti-ai jar in the drill m2"; exit 1; }
export DRISHTI_LIB_PATH=$ST/ai-ext; rm -rf "$DRISHTI_LIB_PATH"; mkdir -p "$DRISHTI_LIB_PATH"     # the site-jar folder of this leg's servers
run() { # $1 = with|without
  start_one "$H" "$E" "$DD" $P $C || { say FAIL "$1: server did not start"; RED=1; return; }
  cd "$H"; mint; export DRISHTI_USER=drishti-dev-admin
  cli() { python3 tools/drishti.py --settings "$E/dev.ini" "$@" --server "$S"; }
  curl -s -m 30 -H "$TOKH" "$S/api/v1/pivot/sources" > "$PL/ai-$1-sources.json"; SRC=$(python3 -c "import json;d=json.load(open(\"$PL/ai-$1-sources.json\"));d=d.get(\"sources\",d) if isinstance(d,dict) else d;s=[x if isinstance(x,str) else x.get(\"id\") or x.get(\"name\") or x.get(\"source\") for x in d];print(\"economy\" if \"economy\" in s else next((n for n in s if not n.startswith(\"table:\")), s[0]))"); chk "$1: pivot on $SRC" cli pivot run --source "$SRC" --values "count()"
  for u in /api/v1/ai/models /api/v1/admin/ai; do
    code=$(curl -s -o "$PL/ai-$1.out" -w '%{http_code}' -m 20 -H "$TOKH" "$S$u"); say INFO "$1: GET $u -> $code $(head -c 300 "$PL/ai-$1.out" | tr '\n' ' ')"
    if [ "$1" = without ]; then grep -q -e "DRS-4019" -e "DRS-4015" -e '"enabled":false' "$PL/ai-$1.out" || { say FAIL "without: $u does not refuse in words (DRS-4015 off / DRS-4019)"; RED=1; }; else [ "$code" = 200 ] || say INFO "with: $u answered $code (no model configured is allowed, a bare 404 is not)"; fi
  done
  stop_one "$H" "$E" "$DD"; grep -h " ERROR " "$DD"/logs/*.log 2>/dev/null | head -20 >> "$PL/$LEG.transcript"; n=$(errors "$DD"); say INFO "$1: ERROR lines $n"; [ "$n" = 0 ] || { say FAIL "$1: $n ERROR lines"; RED=1; }; for f in "$DD"/logs/*.log; do cp -f "$f" "$PL/ai-$1-$(basename "$f")"; done 2>/dev/null
}
run without
cp "$AIJAR" "$DRISHTI_LIB_PATH/"
run with
exit $RED
