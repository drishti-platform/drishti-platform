#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# The release drill chain (i11 test plan, sections 1, 4 and 7): every leg in order, one journal line per leg, resumable. Versioned here, generic for every release.
#
#   drill/chain.sh --release i11 [--keep-going] [--resume] [--from LEG] [--to LEG] [--only LEG] [--with-extras] [--smoke] [--dry]
#
# Run it as ONE systemd unit (heavy.sh holds lane jobs back while a unit named drishti-drill or drishti-rehearsal runs):
#   systemd-run --user --unit=drishti-drill --collect -p RuntimeMaxSec=6h bash -lc "DRILL_SITE_ENV=<site.env> <index>/drill/chain.sh --release i11 --keep-going > <log> 2>&1"
#
# Legs, in order (each is drill/legs/<leg>.sh; its output goes to <DRILL_LOG_DIR>/leg-<leg>.log):
#   libs       the libraries, clean install with tests                                 a red stops the chain (everything downstream builds on it)
#   framework  the framework's own drill (tools/drill.sh --full, or DRILL_FW_MODE=--resume)
#   homes      the home copies of the one install, every .dmod verified                  a red stops the chain
#   p1b        the Rupaka-OFF proof          rupaka   Rupaka build, pack, hosted tests    on   the Rupaka-ON console and browser groups
#   app1       the first application (Banking)   app2   the second application (Genomics)   ai   AI with and without its jar   cluster   three nodes + the Net* group
#   extras     (only with --with-extras or --only extras) Rachana clean verify and the GenUI sample suite
#
# --keep-going   a red leg does not stop the chain (the lead writes the diagnosis table after the last leg; nobody fixes mid-run); libs and homes still stop it
# --smoke        every leg, ONE test per part (each leg's own DRILL_SMOKE branch; a part that ran no test is red): implies --keep-going and --with-extras; journal and logs go to <DRILL_LOG_DIR>/smoke
#                (the release journal is not touched); a quick proof that the chain, its environment and every leg still work (the B2 batch, the rehearsal's first look)
# --resume       a leg whose last journal line has rc 0 on the SAME sha set is skipped, unless a leg before it ran again in this run
# --from/--to/--only   run a range of legs;  --dry   check the environment, the leg files and the order, run nothing
# Journal: <DRILL_LOG_DIR>/chain.journal.tsv, one tab-separated line per leg run: time, leg, sha-set digest, rc, seconds. Every run also appends a tier 3 line to the
# metrics file through quick.py metric. Settings: DRILL_SITE_ENV (a file that sets the site's roots, the interpreter and the application checkouts) is sourced first, then
# drill/drill.env (or DRILL_ENV_FILE); both under `set -a`. Command line > environment > file > default.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
LEGS=(libs framework homes p1b rupaka on app1 app2 ai cluster extras)
HARD_STOP=" libs homes "
SMOKE=0; KEEP=0; RESUME=0; DRY=0; FROM=""; TO=""; ONLY=""; EXTRAS=0; REL="${DRILL_RELEASE:-}"
usage() { sed -n '4,27p' "$0" | sed 's/^# \{0,1\}//'; }
while [ $# -gt 0 ]; do
  case "$1" in
    --release) REL=${2:?--release needs a name (i11)}; shift;; --release=*) REL=${1#*=};;
    --keep-going) KEEP=1;; --smoke) SMOKE=1;; --resume) RESUME=1;; --dry|--dry-run) DRY=1;; --with-extras) EXTRAS=1;;
    --from) FROM=${2:?}; shift;; --to) TO=${2:?}; shift;; --only) ONLY=${2:?}; shift;;
    -h|--help) usage; exit 0;; *) echo "chain: unknown option $1" >&2; usage >&2; exit 3;;
  esac; shift
done
[ -n "$REL" ] || { echo "chain: --release (or DRILL_RELEASE) is required, e.g. --release i11" >&2; exit 3; }
rank() { local i; for i in "${!LEGS[@]}"; do [ "${LEGS[$i]}" = "$1" ] && { echo "$i"; return; }; done; echo -1; }
for n in "$FROM" "$TO" "$ONLY"; do [ -z "$n" ] || [ "$(rank "$n")" -ge 0 ] || { echo "chain: no leg $n (legs: ${LEGS[*]})" >&2; exit 3; }; done
[ -n "$ONLY" ] && { FROM=$ONLY; TO=$ONLY; }
LO=$([ -n "$FROM" ] && rank "$FROM" || echo 0); HI=$([ -n "$TO" ] && rank "$TO" || echo $((${#LEGS[@]} - 1)))
export DRILL_RELEASE=$REL
set -a
[ -z "${DRILL_SITE_ENV:-}" ] || . "$DRILL_SITE_ENV" || exit 3
. "${DRILL_ENV_FILE:-$HERE/drill.env}" || exit 3
set +a
[ "$SMOKE" = 0 ] || { KEEP=1; EXTRAS=1; DRILL_LOG_DIR=$DRILL_LOG_DIR/smoke; export DRILL_LOG_DIR DRILL_SMOKE=1; }
mkdir -p "$DRILL_LOG_DIR" "$DRILL_STATE" "${TMPDIR:=$DRILL_BENCH_ROOT/tmp}"; export TMPDIR
JOURNAL=$DRILL_LOG_DIR/chain.journal.tsv; IDX="$(cd "$HERE/.." && pwd -P)"
sha_set() { local d; for d in "$DRILL_ROOT"/*/; do [ -e "$d/.git" ] && echo "$(basename "$d") $(git -C "$d" rev-parse HEAD 2>/dev/null)"; done | sort | sha1sum | cut -c1-12; }
last_rc() { [ -f "$JOURNAL" ] && awk -F'\t' -v l="$1" -v s="$2" '$2==l && $3==s {rc=$4} END {print rc}' "$JOURNAL"; }
enabled() { [ "$1" != extras ] || [ "$EXTRAS" = 1 ] || [ "$ONLY" = extras ]; }

problems=0
for leg in "${LEGS[@]}"; do
  [ -f "$HERE/legs/$leg.sh" ] || { echo "chain: missing drill/legs/$leg.sh" >&2; problems=1; continue; }
  bash -n "$HERE/legs/$leg.sh" || { echo "chain: drill/legs/$leg.sh does not parse" >&2; problems=1; }
done
if [ -d "$DRILL_ROOT/drishti/vendor/drishti-elements" ]; then
  [ "$(ls "$DRILL_ROOT/drishti/vendor/drishti-elements" | wc -l)" = 1 ] || { echo "chain: more than one Elements version vendored: $(ls "$DRILL_ROOT/drishti/vendor/drishti-elements" | tr '\n' ' ')" >&2; problems=1; }
fi
if [ "$DRY" = 1 ]; then
  echo "chain: release $REL, root $DRILL_ROOT, logs $DRILL_LOG_DIR, journal $JOURNAL"
  [ -d "$DRILL_ROOT" ] && echo "chain: sha set $(sha_set)" || echo "chain: note: $DRILL_ROOT does not exist yet (the clones are made before the run)"
  for i in "${!LEGS[@]}"; do
    [ "$i" -ge "$LO" ] && [ "$i" -le "$HI" ] && enabled "${LEGS[$i]}" && echo "chain: leg ${LEGS[$i]}: drill/legs/${LEGS[$i]}.sh$([[ "$HARD_STOP" == *" ${LEGS[$i]} "* ]] && echo ' (a red stops the chain)')"
  done
  [ "$problems" = 0 ] && echo "chain: dry run ok" || echo "chain: dry run found problems"; exit $problems
fi
[ "$problems" = 0 ] || exit 3
[ -d "$DRILL_ROOT" ] || { echo "chain: $DRILL_ROOT does not exist: make the clones of the frozen shas first" >&2; exit 2; }

# the desktop indexer stays masked for the whole chain and is restored at the end
# (DRILL_NO_INDEXER_MASK=1: leave the desktop alone, for tests of the chain itself; every systemctl call is time-limited)
sc() { timeout 20 systemctl --user "$@" >/dev/null 2>&1; }
mask_idx() { [ -n "${DRILL_NO_INDEXER_MASK:-}" ] || { sc mask --runtime localsearch-3; sc stop localsearch-3; }; }
trap '[ -n "${DRILL_NO_INDEXER_MASK:-}" ] || { sc unmask --runtime localsearch-3; sc start localsearch-3; echo "indexer localsearch-3: $(timeout 20 systemctl --user is-active localsearch-3)"; }' EXIT
mask_idx
[ -e "$DRILL_LOG_DIR/chain-start" ] || touch "$DRILL_LOG_DIR/chain-start"
FAIL=0; RERAN=0; SHAS=$(sha_set)
echo "== chain start $(date '+%F %T') release $REL sha set $SHAS keep-going=$KEEP resume=$RESUME"
for i in "${!LEGS[@]}"; do
  leg=${LEGS[$i]}; { [ "$i" -ge "$LO" ] && [ "$i" -le "$HI" ] && enabled "$leg"; } || continue
  if [ "$RESUME" = 1 ] && [ "$RERAN" = 0 ] && [ "$(last_rc "$leg" "$SHAS")" = 0 ]; then echo "== leg $leg skipped (rc 0 on sha set $SHAS in the journal)"; continue; fi
  RERAN=1; mask_idx
  echo "== leg $leg start $(date '+%F %T')"; t0=$(date +%s)
  bash "$HERE/legs/$leg.sh" > "$DRILL_LOG_DIR/leg-$leg.log" 2>&1; rc=$?
  secs=$(( $(date +%s) - t0 ))
  printf '%s\t%s\t%s\t%s\t%s\n' "$(date '+%F %T')" "$leg" "$SHAS" "$rc" "$secs" >> "$JOURNAL"
  python3 "$IDX/quick.py" metric --tier 3 --repository drishti-platform --lane "chain-$leg" --run-s "$secs" --rc "$rc" >/dev/null 2>&1 || true
  echo "== leg $leg end $(date '+%F %T') rc=$rc ${secs}s (log $DRILL_LOG_DIR/leg-$leg.log)"
  if [ "$rc" != 0 ]; then
    FAIL=1
    if [[ "$HARD_STOP" == *" $leg "* ]]; then echo "== leg $leg FAILED: the chain stops (every later leg builds on it)"; exit 1; fi
    [ "$KEEP" = 1 ] || { echo "== leg $leg FAILED: the chain stops (--keep-going continues)"; exit 1; }
    echo "== leg $leg FAILED (rc recorded, chain continues)"
  fi
done
echo "== chain end $(date '+%F %T') failed=$FAIL"; exit $FAIL
