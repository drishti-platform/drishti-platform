# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The checks of the upgrade proof (drill/upgrade_proof.sh), asked of the copy's running stack. One line a check; exit 1 when one failed. Secrets are never printed."""
import glob, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
P, E, T0 = (os.environ[k] for k in ("P", "E", "T0")); sys.path[:0] = [P + "/home/tools", P + "/home/tools/launch"]
import clusterctl, devsecrets, doctor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import page_judge
C, S, bad = "http://127.0.0.1:27480", "http://127.0.0.1:28480", []
def chk(name, ok, words=""):
    print(("PASS " if ok else "FAIL ") + name + (": " + str(words) if words != "" else ""), flush=True); ok or bad.append(name)
def get(url, o=None, data=None, **h):
    try:
        req = urllib.request.Request(url, data=data, headers=h)
        with (o or urllib.request.build_opener()).open(req, timeout=300) as r: return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e: return e.code, e.read().decode("utf-8", "replace")
    except OSError as e: return 0, str(e)
def js(b):
    try: return json.loads(b)
    except ValueError: return {}
tok = {"Authorization": "Bearer " + clusterctl.token("drishti-dev-admin", os.environ["DRISHTI_TOKEN_SECRET"], 3000)}
for p in (28480, 28791, 28792): c, _ = get(f"http://127.0.0.1:{p}/actuator/health"); chk(f"node {p} healthy", c == 200, c)
t = open(E + "/h-doctor.log", errors="replace").read(); nums = {int(x.replace(",", "")) for x in re.findall(r"\d{1,3}(?:,\d{3})+", t)}
chk("acceptance: VaR 99% 167,372,692 and ES 97.5% 210,131,972", {167372692, 210131972} <= nums and "DRISHTI_TOKEN_SECRET not set" not in t)
for port in (28480, 28791, 28792):
    c, b = get(f"http://127.0.0.1:{port}/api/v1/engines", **tok); rows = {r["id"]: r for r in js(b).get("engines", [])} if c == 200 else {}
    r = rows.get("market-risk", {}); port == 28480 and chk("the market-risk engine runs", r.get("state") == "running", {k: r.get(k) for k in ("version", "state", "health")} if r else f"HTTP {c}, engines {sorted(rows)}")
    print("     engines on", port, {k: v.get("state") for k, v in rows.items()})
pw = os.environ.get("DRISHTI_SEED_PASSWORD") or devsecrets.DEV["DRISHTI_SEED_PASSWORD"]
o = doctor._opener(); o.open(C + "/login", data=urllib.parse.urlencode({"user": doctor.ACCEPT_USER, "password": pw, "next": "/t"}).encode(), timeout=60).read()
c, b = get(C + "/m/banking/api/var/scope?scope=BANK", o); d = js(b) if c == 200 else {}
chk("VaR answers the administrator through the console, signed in (access default all)", c == 200 and round(d.get("var", 0)) == 167372692 and round(d.get("es", 0)) == 210131972, f"HTTP {c} var {d.get('var')} es {d.get('es')} {'' if c == 200 else b[:200]}")
c, b = get(S + "/api/v1/admin/health", **tok); d = js(b); w = d.get("varAccessWarnings", d.get("details", {}).get("varAccessWarnings") if isinstance(d.get("details"), dict) else None)
chk("Admin Health: varAccessWarnings empty", c == 200 and not w, f"HTTP {c} varAccessWarnings={w!r}")
c, b = get(S + "/api/v1/admin/modules/status", **tok); d = js(b) if c == 200 else []; ms = d.get("modules", d) if isinstance(d, dict) else d
packed = dict(os.path.basename(f)[:-5].rsplit("-", 1) for f in glob.glob(P + "/apps/banking/modules/*.dmod"))   # id -> version of each installed package
chk("every module is on for the administrator", bool(ms) and set(packed) <= {m["id"] for m in ms} and all(m.get("on") for m in ms), [m["id"] + " " + str(m.get("version")) + ("" if m.get("on") else " OFF") for m in ms])
ver = {m["id"]: str(m.get("version")) for m in ms}
chk("the served versions are those of the new packages", bool(packed) and all(ver.get(i) == v for i, v in packed.items()), {"served": ver, "packed": packed})
# one quality result (the rules ship as warn): the trade kind's latest day, checked again on the copy, then read where a person reads it
jh = {**tok, "Content-Type": "application/json"}; kind = "trade"
c, b = get(S + "/api/v1/quality/rules?kind=" + kind, **tok); rules = js(b).get("rules") or []
c2, b2 = get(S + "/api/v1/data/" + kind, **tok); dates = js(b2).get("dates") or []
day = max(dates or [""])
chk("quality: the trade kind has rules and data", c == 200 and c2 == 200 and rules and day, f"HTTP {c}/{c2}, {len(rules)} rules, latest day {day!r}")
c, b = get(S + "/api/v1/quality/run", None, json.dumps({"kind": kind, "date": day}).encode(), **jh)
chk("quality: check again is accepted", c == 200, f"HTTP {c} {b[:200]}")
res = []
for _ in range(60):
    c3, b3 = get(f"{S}/api/v1/quality/results?kind={kind}&date={day}", **tok); res = js(b3).get("results") or []
    if res and js(get(f"{S}/api/v1/quality/state?kind={kind}&date={day}", **tok)[1]).get("state") != "checking": break
    time.sleep(5)
chk("quality: a result is there", bool(res), [f"{r.get('rule')} {r.get('state')}" for r in res][:8])
c, b = get(S + "/api/v1/quality/holds?active=true", **tok)
chk("quality: no data hold on the owner's data", c == 200 and js(b).get("count") == 0, f"HTTP {c} {b[:200]}")
c, b = get(f"{C}/quality?kind={kind}&date={day}", o); name = str(res[0].get("rule")) if res else "?"
chk("console: the Data quality page shows the result", c == 200 and name in b and not re.search(r"DRS-\d{4}", b), f"HTTP {c}, rule {name}")
body = json.dumps({"scope": "BANK", "method": "addon", "candidates": [{"tradeId": "C-RATES", "assetClass": "Rates", "notional": 1.0e8, "maturityDate": "2031-09-30", "mtm": 1500000.0}]}).encode()
c, b = get(S + "/api/v1/risk/exposure/what-if", None, body, **{**tok, "Content-Type": "application/json"}); d = js(b)
if "sa_ccr_py" in packed:      # a sample: checked as the installation has it
    chk("exposure what-if addon answers (sa_ccr_py installed)", c == 200 and "incremental" in d, f"HTTP {c} method {d.get('method')} incremental {json.dumps(d.get('incremental'))[:160] if c == 200 else b[:240]}")
else:
    chk("exposure what-if addon is refused with the command that adds sa_ccr_py", c == 503 and d.get("code") == "DRS-1022" and "python tools/drishti.py module add sa_ccr_py" in b, f"HTTP {c} {b[:240]}")
for u in ("/", "/var", "/data", "/bi/catalogue", *(f"/home/{m}" for m in ("sa_cva_py", "sa_ccr_py", "large_exposures_py") if m in packed)):
    c, b = get(C + u, o); ok, errors, warnings = page_judge.read(c, b); chk(f"console {u}", ok, f"HTTP {c}, {len(b)} characters" + "".join("; " + x for x in errors))
    for w in warnings: print(f"WARN console {u}: {w}", flush=True)
for f in sorted(glob.glob(P + "/home/data/logs/server-drishti-*.log") + glob.glob(P + "/home/data/logs/console.log") + glob.glob(P + "/home/data/stack/nodes/*/data/logs/*.log")):
    new = [x for x in open(f, errors="replace") if x[:19] >= T0 and re.match(r"\d{4}-\d\d-\d\dT", x)]; e = [x for x in new if " ERROR " in x]
    chk(f"no error in {os.path.relpath(f, P)} since the start", not e, f"{len(new)} lines, {len(e)} errors {e[0][:220].strip() if e else ''}")
    open(E + "/warn.txt", "a").writelines(x for x in new if " WARN " in x)
# the copy's processes hold no file of the owner's open for writing (the owner's stack is up: its own files change, so this is asked of OUR processes)
owners = [os.path.realpath(x) + os.sep for x in os.environ["OWNERS"].split(":")]; seen, wrote = 0, []
for pf in glob.glob(P + "/home/data/**/run/*.pid", recursive=True):
    todo = re.findall(r"\d+", open(pf).read())[:1]
    while todo:
        pid = todo.pop()
        try:
            for tk in os.listdir(f"/proc/{pid}/task"): todo += open(f"/proc/{pid}/task/{tk}/children").read().split()
            fds = os.listdir(f"/proc/{pid}/fd"); seen += 1
        except OSError: continue
        for fd in fds:
            try:
                path = os.readlink(f"/proc/{pid}/fd/{fd}"); flags = int(re.search(r"flags:\s+(\d+)", open(f"/proc/{pid}/fdinfo/{fd}").read()).group(1), 8)
            except (OSError, AttributeError): continue
            if flags & 3 and any(path.startswith(x) for x in owners): wrote.append(f"{pid} {path}")
chk("the copy's processes write nothing in the owner's folders", seen >= 4 and not wrote, f"{seen} processes, {wrote[:5]}")
sys.exit(1 if bad else 0)
