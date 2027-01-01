#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
#
# The release steps of i12 (drill plan section 5). DRY RUN BY DEFAULT: without --execute nothing is tagged, pushed or published anywhere.
#   drill/release-i12.sh --shas FILE [--cut FILE] [--with-wheels] [--out DIR]            the rehearsal, whole, on throwaway clones that have no remote
#   drill/release-i12.sh --shas FILE [--cut FILE] --execute                              the same rehearsal first; only when every step of it passed, the tags, the main branches and the pages.
#                                                                                         Needs GATE_OK=1 OWNER_OK=1 DRILL_GREEN=1 UPGRADE_PROOF_OK=1 FRESH_INSTALL_OK=1 (checked before anything else)
# --shas FILE   the commits to tag, one line a repository: folder repository branch commit [version]  (# comments). Every live repository of platform.yaml and the index.
# --cut FILE    the commits the drill ran on, the same columns. Where a commit moved since, only documents may have changed (*.md *.pdf *.pptx *.png *.svg *.jpg): anything else stops the release.
# No version is written in this script. The i12 row of platform.yaml at the index commit names every tag; each is compared with the version the repository itself carries at its commit (pom, manifest,
# train file or changelog). A tag that exists already is accepted only on exactly that commit (Elements is tagged before the drill); a tag is never moved, nothing is ever forced.
# Order: index tests on the flipped index -> checks -> scratch tags -> product documents -> bundles, checksums, evidence check -> (--execute) tags and main in dependency order, pages, the index last.
# Environment: SRC_ROOT the clones (default DRILL_LANES_ROOT/drill-i12; one of the two must be set); TAG_DATE (default today); PROFILE the organisation README (.github/profile/README.md) for
# the everything zip; RELEASE (default i12: a patch names its own row, e.g. i12.1).
set -euo pipefail
MODE=dry; SHAS=""; CUT=""; WHEELS=0; OUT=""; IX_TAG=${RELEASE:-i12}
while [ $# -gt 0 ]; do case "$1" in
  --dry-run) MODE=dry;; --execute) MODE=exec;; --shas) SHAS=${2:?}; shift;; --cut) CUT=${2:?}; shift;; --with-wheels) WHEELS=1;; --out) OUT=${2:?}; shift;;
  -h|--help) sed -n '5,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0;; *) echo "release: unknown option $1" >&2; exit 3;; esac; shift; done
stop() { echo "STOP: $*"; exit 1; }
if [ $MODE = exec ]; then   # before anything else, so a missing word never costs a rehearsal
  miss=""; for v in GATE_OK OWNER_OK DRILL_GREEN UPGRADE_PROOF_OK FRESH_INSTALL_OK; do [ "${!v:-}" = 1 ] || miss="$miss $v"; done
  [ -z "$miss" ] || stop "--execute needs the release gate, the owner's OK and the proofs; not set:$miss"; WHEELS=1
fi
[ -n "$SHAS" ] && [ -f "$SHAS" ] || { echo "release: --shas FILE is required and must exist" >&2; exit 3; }
[ -z "$CUT" ] || [ -f "$CUT" ] || { echo "release: --cut $CUT does not exist" >&2; exit 3; }
B=${DRILL_BENCH_ROOT:-$HOME/drishti-bench-scratch}; export TMPDIR=${TMPDIR:-$B/tmp} PYTHONDONTWRITEBYTECODE=1; mkdir -p "$TMPDIR"
SRC_ROOT=${SRC_ROOT:-${DRILL_LANES_ROOT:?set SRC_ROOT (the clones) or DRILL_LANES_ROOT}/drill-$IX_TAG}; OUT=${OUT:-$B/release-$IX_TAG-$MODE}; TAG_DATE=${TAG_DATE:-$(date +%F)}
case "$(basename "$OUT")" in *release*) ;; *) stop "--out $OUT: the folder is emptied first, so its name must hold 'release'";; esac
IDX_HOME=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)      # this index checkout (the cut table, cut.py, platform_lib)
PY=${DRISHTI_PYTHON:?DRISHTI_PYTHON is not set: the test interpreter}; G="git -c user.name=ajsinha -c user.email=ajsinha@gmail.com"; ORG=drishti-platform; INDEX=drishti-platform
[ ! -e "$OUT" ] || chmod -R u+w "$OUT"; rm -rf "$OUT"; mkdir -p "$OUT/notes" "$OUT/parent" "$OUT/bundles"; PAR=$OUT/parent; IX=$OUT/ix
step() { echo "== $* ($(date '+%T'))"; }
echo "== release $IX_TAG $MODE $(date '+%F %T') shas $(sha256sum "$SHAS" | cut -c1-16) source $SRC_ROOT out $OUT"

declare -A SHA BR VER CUTSHA TAG KIND
read_shas() { local dir repo branch sha ver _; while read -r dir repo branch sha ver _; do case "${dir:-}" in ""|"#"*) continue;; esac; [ "$dir" != drishti-engines ] || dir=drishti-platform-engines; echo "$dir $branch $sha ${ver:--}"; done < "$1"; }
while read -r d b s v; do [[ "$s" =~ ^[0-9a-f]{40}$ ]] || stop "$SHAS: $d has no full commit id"; SHA[$d]=$s; BR[$d]=$b; VER[$d]=$v; done < <(read_shas "$SHAS")
[ -z "$CUT" ] || while read -r d b s v; do CUTSHA[$d]=$s; done < <(read_shas "$CUT")
src() { local c=$SRC_ROOT/$1; [ -d "$c" ] || [ "$1" != drishti-platform-engines ] || c=$SRC_ROOT/drishti-engines; [ -d "$c" ] || stop "no clone $c" >&2; echo "$c"; }
[ -n "${SHA[$INDEX]:-}" ] || stop "$SHAS has no line for the index ($INDEX)"
# a rerun after the index was tagged and pushed: the index tag sits on the release's own index commit, whose parent is the listed index commit and whose
# subject is IX_SUBJECT (release/plan.py INDEX_SUBJECT). The run goes on from that commit, with its publish day, and makes no second index commit.
IXC=$(src $INDEX); IX_SUBJECT="Index: $IX_TAG released; COMPATIBILITY and README regenerated"; IX_DONE=""
had=$(git -C "$IXC" ls-remote origin "refs/tags/$IX_TAG^{}" | cut -c1-40); [ -n "$had" ] || had=$(git -C "$IXC" ls-remote origin "refs/tags/$IX_TAG" | cut -c1-40)
if [ -n "$had" ] && [ "$had" != "${SHA[$INDEX]}" ]; then
  git -C "$IXC" cat-file -e "$had^{commit}" 2>/dev/null || git -C "$IXC" fetch -q origin "refs/tags/$IX_TAG:refs/tags/$IX_TAG" || stop "the index tag $IX_TAG cannot be fetched"
  if [ "$(git -C "$IXC" rev-parse -q --verify "$had^1")" = "${SHA[$INDEX]}" ] && [ "$(git -C "$IXC" log -1 --format=%s "$had")" = "$IX_SUBJECT" ]; then
    IX_DONE=$had; TAG_DATE=$(git -C "$IXC" show "$had:platform.yaml" | "$PY" -c 'import re, sys; t = sys.stdin.read(); m = re.search(rf"(?m)^  {re.escape(sys.argv[1])}:\n(?:    .*\n)*?    date: (\S+)", t); print(m.group(1) if m else "")' "$IX_TAG")
    [ -n "$TAG_DATE" ] || stop "the index commit ${had:0:10} of $IX_TAG names no date in its release row"
    echo "== the index tag $IX_TAG is on the release's own index commit ${had:0:10} (parent ${SHA[$INDEX]:0:10}, date $TAG_DATE): the release goes on from it"; fi; fi

# ---------------------------------------------------------------- 1. the index, released: its own tests come first
step "1. the index with the $IX_TAG row released: tables, then its whole test set"
scratch() { git clone -q --local --no-checkout "$1" "$2"; git -C "$2" remote remove origin; git -C "$2" checkout -q --detach "$3" || stop "$1 does not hold $3"; }
scratch "$(src $INDEX)" "$IX" "${SHA[$INDEX]}"
"$PY" - "$IX/platform.yaml" "$IX_TAG" "$TAG_DATE" <<'P' || stop "the index cannot be flipped"
import re, sys
path, rel, date = sys.argv[1:]
t = open(path, encoding="utf-8").read()
m = re.search(rf"(?m)^  {re.escape(rel)}:\n(?:    .*\n)+", t[t.index("\nreleases:"):])
if not m: sys.exit(f"platform.yaml has no release row {rel}: write it (status: pending, every live repository) before the cut")
row = m.group(0)
if not re.search(r"(?m)^    status: pending$", row): sys.exit(f"the row {rel} is not 'status: pending'")
new = re.sub(r"(?m)^    status: pending$", "    status: released", row)
new, n = re.subn(r"(?m)^    date: .*$", f"    date: {date}", new)
if not n: new = new.replace("    status: released\n", f"    status: released\n    date: {date}\n", 1)
t = t.replace(row, new, 1)
tags = set(re.findall(r"(?m)^    [a-z]+: (v\S+)$", row))
def app(m):                       # an application release that this row pins and that is still pending
    return m.group(0).replace("status: pending", "status: released", 1) if re.search(r"(?m)^        module: (\S+)$", m.group(0)).group(1) in tags else m.group(0)
t = re.sub(r"(?m)^      [0-9][^\n:]*:\n        status: pending\n(?:        .*\n)*?        module: \S+\n", app, t)
open(path, "w", encoding="utf-8").write(t)
P
"$PY" - "$IX" "$IX_TAG" > "$OUT/pins.txt" <<'P' || stop "the $IX_TAG row is not complete (above)"
import sys
sys.path.insert(0, sys.argv[1])
import platform_lib as pl
try:
    cfg = pl.load()
    for p in pl.pinned(cfg, sys.argv[2]): print(p["repo"], p["ref"], p["kind"])
    for p in pl.pinned(cfg, sys.argv[2]):
        if p["kind"] == "application" and not any(r["module"] == p["ref"] and r["status"] == "released" for r in cfg["applications"][p["app"]]["releases"].values()):
            sys.exit(f"applications: {p['app']} has no release with module {p['ref']}")
except pl.PlatformError as e: sys.exit(str(e))
P
while read -r d t k; do TAG[$d]=$t; KIND[$d]=$k; done < "$OUT/pins.txt"
[ $MODE = dry ] || "$PY" "$IX/check_release.py" --organisation || stop "platform.yaml does not list the organisation's repositories as they are on GitHub: the everything zip would lack one"
( cd "$IX" && "$PY" make_compatibility.py && "$PY" make_compatibility.py --check && "$PY" make_start_here.py --check ) || stop "the index's generated files"
( cd "$IX" && "$PY" -m pytest -q -p no:cacheprovider tests ) > "$OUT/index-tests.log" 2>&1 || { tail -15 "$OUT/index-tests.log"; stop "the index tests are red on the released index ($OUT/index-tests.log)"; }
tail -1 "$OUT/index-tests.log"
grep -q "Current release: $IX_TAG" "$IX/README.md" || stop "README.md does not name $IX_TAG as the current release (is its row the first?)"

# dependency order of the tags; a pinned repository that is missing here stops the release. Drishti Events before the framework, which pins its client
ORDER=(drishti-tools drishti-math drishti-api drishti-rachana drishti-lake drishti-ai drishti-platform-engines drishti-risk drishti-elements drishti-events DOCS drishti drishti-rupaka drishti-banking drishti-genomics drishti-modules
       drishti-genui-sample drishti-publication)
REPOS=(); for d in "${ORDER[@]}"; do [ "$d" = DOCS ] || { [ -n "${TAG[$d]:-}" ] && REPOS+=("$d"); } || true; done
[ ${#REPOS[@]} = ${#TAG[@]} ] || stop "platform.yaml pins a repository this script has no place for: $(cut -d' ' -f1 "$OUT/pins.txt" | tr '\n' ' ')"

# ---------------------------------------------------------------- 2. checks on the real clones (fetch and ls-remote only)
step "2. every commit, version, tag and main branch"
remote_sha() { git -C "$1" ls-remote origin "$2" | cut -c1-40; }
DONE=" "
for d in "${REPOS[@]}" "$INDEX"; do
  s=${SHA[$d]:-}; [ -n "$s" ] || stop "$SHAS has no line for $d"; c=$(src "$d") || exit 1; t=${TAG[$d]:-$IX_TAG}
  git -C "$c" fetch -q origin || stop "$d: fetch failed"
  git -C "$c" cat-file -e "$s^{commit}" 2>/dev/null || stop "$d: no commit $s"
  own=""; [ "$d" != "$INDEX" ] || own=$IX_DONE      # the index of a release that goes on: its own index commit is on GitHub already
  h=$(remote_sha "$c" "refs/heads/${BR[$d]}"); [ "$h" = "$s" ] || { [ -n "$own" ] && [ "$h" = "$own" ]; } || stop "$d: $s is not the head of ${BR[$d]} on GitHub"
  # a repository with no main on GitHub yet (its first release) gets main created by the push of step 5: nothing to fast-forward
  [ -z "$(remote_sha "$c" refs/heads/main)" ] || git -C "$c" merge-base --is-ancestor origin/main "${own:-$s}" || stop "$d: main does not fast-forward to ${s:0:10}"
  if [ -n "$CUT" ]; then k=${CUTSHA[$d]:-}; [ -n "$k" ] || stop "$CUT has no line for $d"
    if [ "$k" != "$s" ]; then git -C "$c" merge-base --is-ancestor "$k" "$s" || stop "$d: ${s:0:10} does not follow the drill's ${k:0:10}"
      other=$(git -C "$c" diff --name-only "$k" "$s" | grep -vE '\.(md|pdf|pptx|png|svg|jpg)$' || true)
      # the index's platform.yaml may carry the publish day of the release row and nothing else (drill/cut.py redate; platform_lib.publish_date_only)
      [ "$d$other" != "${INDEX}platform.yaml" ] || ! "$PY" -c 'import subprocess as s, sys; sys.path.insert(0, sys.argv[1]); import platform_lib as p; g = lambda r: s.run(["git", "-C", sys.argv[2], "show", r + ":platform.yaml"], capture_output=True, text=True).stdout; sys.exit(0 if p.publish_date_only(g(sys.argv[3]), g(sys.argv[4]), sys.argv[5]) else 1)' "$IDX_HOME" "$c" "$k" "$s" "$IX_TAG" || other=""
      [ -z "$other" ] || stop "$d: more than documents changed since the drill: $(echo $other | cut -c1-300)"; fi; fi
  had=$(remote_sha "$c" "refs/tags/$t^{}"); [ -n "$had" ] || had=$(remote_sha "$c" "refs/tags/$t")
  if [ -n "$had" ]; then
    if [ "$d" = "$INDEX" ]; then [ -n "$own" ] && [ "$had" = "$own" ] || stop "the index tag $t exists on ${had:0:10}, which is not the release's own index commit on ${s:0:10}: the release was cut already"
    else [ "$had" = "$s" ] || stop "$d: tag $t exists on ${had:0:10}, not on ${s:0:10} (a tag is never moved: give the product its next version)"; fi; DONE="$DONE$d "; fi
  [ "$d" = "$INDEX" ] || [ "${KIND[$d]}" = catalogue ] || [ "${KIND[$d]}" = publication ] || "$PY" - "$c" "$s" "$d" "$t" "${VER[$d]}" "$OUT/notes/$d.md" <<'P' || stop "$d"
import json, re, subprocess, sys
c, sha, d, tag, listed, out = sys.argv[1:]
def show(p):
    r = subprocess.run(["git", "-C", c, "show", f"{sha}:{p}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""
log = show("CHANGELOG.md")
def pom(p):
    m = re.search(r"<version>([^<]+)</version>", re.sub(r"<parent>.*?</parent>", "", show(p), flags=re.S))
    return m.group(1) if m else ""
def manifest(p):
    m = re.search(r"(?m)^version: (\S+)", show(p))
    return m.group(1) if m else ""
ver = {"drishti": lambda: (re.search(r"-Drevision=(\S+)", show(".mvn/maven.config")) or ["", ""])[1],
       "drishti-elements": lambda: json.loads(show("elements/drishti_train.json") or "{}").get("elements", ""),
       "drishti-banking": lambda: manifest("modules/banking/module.yaml"), "drishti-rupaka": lambda: manifest("modules/rupaka/module.yaml"), "drishti-genomics": lambda: pom("pom.xml"),
       "drishti-genui-sample": lambda: (re.search(r"(?m)^## ([0-9][0-9.]*)", log) or ["", ""])[1]}.get(d, lambda: pom("java/pom.xml"))()
want = tag[1:].replace(".i_", ".i") if d == "drishti" else tag[1:]
if ver != want and not (d == "drishti" and want.startswith(ver + ".")): sys.exit(f"{d}: the tag {tag} of platform.yaml does not match the version the repository carries at {sha[:10]}: {ver or 'none found'}")
if listed not in ("-", ver): sys.exit(f"{d}: the commit list says {listed}, the repository {ver}")
if "SNAPSHOT" in ver or "-dev" in ver: sys.exit(f"{d}: {ver} is a development version")
name = re.escape(want)
def section(text, level, pat):
    ls = text.splitlines(); i = next((n for n, l in enumerate(ls) if l.startswith(level) and re.search(pat, l)), None)
    if i is None: return ""
    j = next((n for n in range(i + 1, len(ls)) if ls[n].startswith(level)), len(ls))
    return "\n".join(ls[i:j]).strip() + "\n"
body = section(show("RELEASE_NOTES.md"), "# ", rf"(?<![0-9.]){name}(?![0-9.]): release notes") or section(log, "## ", rf"^## v?{name}(?![0-9.]*[0-9])")
if not body: sys.exit(f"{d}: neither RELEASE_NOTES.md nor CHANGELOG.md has a section for {ver} at {sha[:10]}")
if re.search(r"\b(TODO|TBD|FIXME)\b", body): sys.exit(f"{d}: the notes of {ver} hold a TODO")
open(out, "w", encoding="utf-8").write(body)
P
  echo "  . $d $t ${s:0:10}$([[ "$DONE" == *" $d "* ]] && echo ' (tagged already, on this commit)')"
done
# a release cut at sprint start: every dated line on the publish day before any tag (drill/cut.py dates --final; the release page prints the date)
# (a rehearsal's dry run, RELEASE_DATES_REHEARSED=1 without --execute, proved them on redated scratch copies before this script: release/steps.py dry_run)
if [ "${RELEASE_DATES_REHEARSED:-}" = 1 ] && [ "$MODE" != exec ]; then echo "  dates: proven on redated copies by the rehearsal (cut.py rehearse); checked for real at the publication"
else [ ! -f "$IDX_HOME/drill/cut-$IX_TAG.toml" ] || "$PY" "$IDX_HOME/drill/cut.py" dates --final --table "$IDX_HOME/drill/cut-$IX_TAG.toml" --parent "$SRC_ROOT" || stop "the release's dated lines are not all on one publish day (cut.py redate --date DAY --commit)"
fi

# ---------------------------------------------------------------- 3. throwaway clones with the tags, the product documents
step "3. throwaway clones with the release's tags (no remote: nothing can be pushed from them)"
for d in "${REPOS[@]}"; do scratch "$(src "$d")" "$PAR/$d" "${SHA[$d]}"; git -C "$PAR/$d" tag -l "${TAG[$d]}" | grep -q . || $G -C "$PAR/$d" tag -a "${TAG[$d]}" -m "$IX_TAG" "${SHA[$d]}"
  [ "$(git -C "$PAR/$d" rev-parse "${TAG[$d]}^{commit}")" = "${SHA[$d]}" ] || stop "$d: the clone holds a local tag ${TAG[$d]} on another commit"; done
( cd "$PAR/drishti" && [ -f tools/docs/product_docs.py ] && "$PY" tools/docs/product_docs.py --check ) || stop "product_docs.py --check (the framework names the Rachana and Elements documents at their tags)"
if [ -n "$IX_DONE" ]; then      # the release goes on: the index commit on GitHub must be exactly what this run regenerated
  git -C "$IX" fetch -q "$IXC" "refs/tags/$IX_TAG:refs/tags/$IX_TAG" || stop "the index tag $IX_TAG is not in $IXC"
  git -C "$IX" diff --quiet "$IX_DONE" -- || stop "the index commit ${IX_DONE:0:10} of $IX_TAG differs from what this run regenerates: $(git -C "$IX" diff --name-only "$IX_DONE" -- | head -5 | tr '\n' ' ')"
  git -C "$IX" checkout -q -f --detach "$IX_DONE"
else $G -C "$IX" commit -q -a -m "$IX_SUBJECT"; $G -C "$IX" tag -a "$IX_TAG" -m "$IX_TAG" HEAD; fi

# ---------------------------------------------------------------- 4. the bundles and what is in them
step "4. bundles"
( cd "$IX" && "$PY" make_bundle.py --release "$IX_TAG" --parent "$PAR" --out "$OUT/bundles" && "$PY" make_bundle.py --release "$IX_TAG" --applications --parent "$PAR" --out "$OUT/bundles" && "$PY" make_bundle.py --release "$IX_TAG" --everything ${PROFILE:+--profile "$PROFILE"} --parent "$PAR" --out "$OUT/bundles" ) || stop "bundles"
[ $WHEELS = 0 ] || ( cd "$IX" && "$PY" make_wheels.py --release "$IX_TAG" --parent "$PAR" --out "$OUT/bundles" ) || stop "wheels (each of Drishti's own wheels must equal its pin in drishti/lib)"
"$PY" "$IX/evidence_check.py" "$OUT/bundles" "$OUT/notes" || stop "a bundle holds an environment or a secret"
"$PY" - "$OUT/bundles" <<'P' || stop "a source zip has checksum differences, a lane path or a missing file (named above)"
import hashlib, re, sys, zipfile
from pathlib import Path
bad = 0
for p in sorted(Path(sys.argv[1]).glob("*-source.zip")):
    with zipfile.ZipFile(p) as z:
        names = {n for n in z.namelist() if not n.endswith("/")}
        sums = dict(reversed(l.split("  ", 1)) for l in z.read("SHA-256SUMS").decode().splitlines())
        wrong = [n for n, h in sums.items() if n not in names or hashlib.sha256(z.read(n)).hexdigest() != h] + sorted(names - set(sums) - {"SHA-256SUMS"})
        lanes = [n for n in names if re.search(r"\.(md|yaml|yml|txt|json|py|sh|ini|xml|pin)$", n) and b"IdeaProjects/drishti" + b"-lanes" in z.read(n)]
        gone = [n for n in ("START_HERE_LINUX.md", "START_HERE_WINDOWS.md", "build_all.py", "platform.yaml") if n not in names]
    print(f"  . {p.name}: {len(names)} files, {len(wrong)} checksum differences, {len(lanes)} with a lane path{': ' + ', '.join(lanes[:4]) if lanes else ''}{'; missing ' + ', '.join(gone) if gone else ''}")
    bad += bool(wrong or lanes or gone)
sys.exit(1 if bad else 0)
P
( cd "$OUT/bundles" && sha256sum -- *.zip ) | tee "$OUT/bundles.sha256"
if [ $MODE = dry ]; then
  step "5. what --execute would do"
  for d in "${ORDER[@]}"; do [ "$d" != DOCS ] && [ -n "${TAG[$d]:-}" ] || continue; echo "  . $d: $([[ "$DONE" == *" $d "* ]] && echo "tag ${TAG[$d]} is there" || echo "push tag ${TAG[$d]}"), main to ${SHA[$d]:0:10}$([ "${KIND[$d]}" = framework ] || [ "${KIND[$d]}" = application ] && echo ", release page")"; done
  mapfile -t FILES < <(cd "$OUT/bundles" && ls -- *.zip; echo RELEASE.yaml; echo SHA256SUMS.txt)
  echo "  . the release page's ${#FILES[@]} files: ${FILES[*]}"
  echo "  . $INDEX: main to the flip commit, tag $IX_TAG, then publish_release.py and check_release.py"
  echo "done: dry run, nothing was tagged, pushed or published. Bundles: $OUT/bundles. Next: the fresh start, python3 drill/fresh_start.py --zip $OUT/bundles/drishti-everything-$IX_TAG-source.zip --work <empty folder> --m2-seed <Maven repository> --python <Python 3.13 with the libraries> --java-home <JDK 25> (its exit 0 is FRESH_INSTALL_OK)"
  exit 0
fi

# ---------------------------------------------------------------- 5. --execute only: the pushes, from the same clones the rehearsal checked
step "5. tags and main branches (fast-forwards; GitHub refuses anything else)"
do_it() { echo "+ $*"; "$@" || stop "failed: $*"; }
url() { git -C "$(src "$1")" remote get-url origin; }
for d in "${REPOS[@]}"; do
  [[ "$DONE" == *" $d "* ]] || do_it git -C "$PAR/$d" push "$(url "$d")" "refs/tags/${TAG[$d]}"
  do_it git -C "$PAR/$d" push "$(url "$d")" "${SHA[$d]}:refs/heads/main"
  case "${KIND[$d]}" in framework|application) gh release view "${TAG[$d]}" -R "$ORG/$d" >/dev/null 2>&1 || do_it gh release create "${TAG[$d]}" -R "$ORG/$d" --title "$d ${TAG[$d]#v}" --notes-file "$OUT/notes/$d.md" --verify-tag;; esac
  [ "$(remote_sha "$(src "$d")" "refs/tags/${TAG[$d]}^{}")" = "${SHA[$d]}" ] || stop "$d: the tag on GitHub is not on ${SHA[$d]:0:10}"
done
step "6. the index last"
do_it git -C "$IX" push "$(url $INDEX)" HEAD:refs/heads/main
do_it git -C "$IX" push "$(url $INDEX)" "refs/tags/$IX_TAG"
( cd "$IX" && do_it "$PY" publish_release.py --release "$IX_TAG" --assets "$OUT/bundles" --work "$OUT/publish" ${KNOWN_LIMITATIONS:+--known-limitations "$KNOWN_LIMITATIONS"} --execute ) || exit 1      # standard titles, footers, SHA256SUMS.txt, the index page, then check_release.py
echo "done: $IX_TAG released, the organisation page written (publish_profile.py). Next: after-publish (python -m release after-publish), the mirror (clone_all.py --mirror), the owner's stack, the clean-up"
