#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# Maven never asks a public repository from here (owner rule): offline unless the caller sets MAVEN_ARGS itself
export MAVEN_ARGS="${MAVEN_ARGS--o}"
# The machine-wide gate for heavy jobs (Maven builds and tests, browser suites). Versioned here; installed as ~/.cache/drishti-lanes/heavy.sh (cp, then `cmp`).
# Usage: ~/.cache/drishti-lanes/heavy.sh <command...>   (blocks until a slot is free)
#
# Slots: HEAVY_SLOTS, else the first number in $HEAVY_HOME/heavy-slots, else 3; 2 while a drill runs (only HEAVY_DURING_DRILL jobs get here then).
# Fair queue (test-kit review 2026-12-15, B03: a batch runner starved for hours behind lane jobs that polled for a free slot at random): a job takes a ticket
# P-<ns>-<pid> and only the OLDEST live ticket of the best priority (HEAVY_PRIORITY 1..9, default 5; the batch runner uses 1) looks for a slot.
# Re-entrant (B03: drill.sh started inside a heavy.sh job waited for, and was refused by, its own slot): a heavy.sh call whose ancestor is a heavy.sh job that
# holds a slot runs its command at once under that slot (HEAVY_SLOT_HELD names the holder's PID; it counts only while that PID is an ancestor).
# Slot owner: heavy-<n>.owner holds "<pid> <epoch> <command>" while a job holds slot n (drill_preflight ignores the slots of the drill's own ancestors).
# Disk guard (owner 2026-12-15, the last drill filled the disk): a job does not START under HEAVY_MIN_FREE_GB (default 100) and is STOPPED (TERM to its own
# process group through timeout, by PID) when free space falls under HEAVY_STOP_FREE_GB (default 40); rc 28 both ways. `df` is logged at start and end.
# Every job is capped at HEAVY_TIMEOUT (default 30m; a longer job sets HEAVY_TIMEOUT with a reason); rc 124 = timed out.
# Drill gate: while a drill or rehearsal unit runs (any release: i9d-drill, i10-rehearsal, drishti-drill ... one glob list) or $HEAVY_HOME/batch-hold exists, lane
# jobs wait; HEAVY_DURING_DRILL=1 overrides (the batch runner and the lead only; the batch runner removes the hold file at its end).
# HEAVY_QUICK=1 runs a short targeted check in its own slot "q" at once, capped at 5 minutes.
HEAVY_HOME="${HEAVY_HOME:-$HOME/.cache/drishti-lanes}"
D="$HEAVY_HOME/locks"; Q="$HEAVY_HOME/queue"; mkdir -p "$D" "$Q"
say() { echo "[heavy.sh] $*" >&2; }
free_gb() { df -BG --output=avail "${HEAVY_DISK_PATH:-$HOME/drishti-bench-scratch}" 2>/dev/null | tail -1 | tr -dc '0-9' || echo 0; }
# the holder of the slot this process runs under: an ancestor that is a heavy.sh job
held_by_ancestor() {
  local h=${HEAVY_SLOT_HELD:-} p=$$
  [ -n "$h" ] && [ -d "/proc/$h" ] || return 1
  while [ "$p" -gt 1 ] 2>/dev/null; do [ "$p" = "$h" ] && return 0; p=$(sed 's/.*) //' "/proc/$p/stat" 2>/dev/null | awk '{print $2}') || return 1; [ -n "$p" ] || return 1; done
  return 1
}
if held_by_ancestor; then
  exec timeout --kill-after=60 "${HEAVY_TIMEOUT:-30m}" "$@"
fi
drill_running() { [ -e "$HEAVY_HOME/batch-hold" ] || [ -n "$(systemctl --user list-units --state=active --plain --no-legend 'i[0-9]*-drill*' 'i[0-9]*-rehearsal*' 'drishti-drill*' 'drishti-rehearsal*' 2>/dev/null)" ]; }
while [ -z "${HEAVY_DURING_DRILL:-}" ] && drill_running; do
  say "a drill is running: waiting $(date +%T): $*"; sleep 60
done

# run CMD under the disk guard and the timeout; the caller holds its slot. $1 = timeout.
run_guarded() {
  local limit=$1 rc stop="$HEAVY_HOME/disk-stop-$$.flag"; shift
  local free; free=$(free_gb); free=${free:-0}
  if [ "$free" -lt "${HEAVY_MIN_FREE_GB:-100}" ]; then say "REFUSED: ${free} GB free is under ${HEAVY_MIN_FREE_GB:-100} GB (clean the scratch folder first): $*"; return 28; fi
  say "df at start: ${free} GB free: $*"
  rm -f "$stop"
  timeout --kill-after=60 "$limit" "$@" <&0 & local tpid=$!
  ( while sleep "${HEAVY_DISK_POLL:-30}"; do f=$(free_gb); f=${f:-0}
      if [ "$f" -lt "${HEAVY_STOP_FREE_GB:-40}" ]; then : > "$stop"; say "DISK GUARD: ${f} GB free is under ${HEAVY_STOP_FREE_GB:-40} GB: stopping job pid $tpid ($*)"; kill -TERM "$tpid" 2>/dev/null; break; fi
    done ) & local wpid=$!
  trap 'kill -TERM "$tpid" 2>/dev/null' TERM INT
  wait "$tpid"; rc=$?
  # a TERM to this script interrupts the first wait: wait again for the job to end
  while kill -0 "$tpid" 2>/dev/null; do wait "$tpid"; rc=$?; done
  pkill -P "$wpid" 2>/dev/null; kill "$wpid" 2>/dev/null; wait "$wpid" 2>/dev/null; trap - TERM INT   # its sleep child holds the caller's pipes open
  say "df at end: $(free_gb) GB free (rc $rc)"
  [ -e "$stop" ] && { rm -f "$stop"; return 28; }
  [ $rc -eq 124 ] && say "TIMED OUT after $limit: $*"
  return $rc
}

if [ -n "${HEAVY_QUICK:-}" ]; then
  exec {fd}>>"$D/heavy-q.lock"; flock "$fd"
  say "quick slot $(date +%T): $*"
  HEAVY_SLOT_HELD=$$ run_guarded 5m "$@"; rc=$?; [ $rc -eq 124 ] && say "QUICK job over 5 min (not quick): $*"
  flock -u "$fd"; exit $rc
fi

SLOTS="${HEAVY_SLOTS:-$(sed -n 's/^\([0-9][0-9]*\).*/\1/p;T;q' "$HEAVY_HOME/heavy-slots" 2>/dev/null)}"; SLOTS="${SLOTS:-3}"
drill_running && [ "$SLOTS" -gt 2 ] && SLOTS=2
TICKET="$Q/${HEAVY_PRIORITY:-5}-$(date +%s%N)-$$"; echo "$$ $*" > "$TICKET"
trap 'rm -f "$TICKET"' EXIT
head_of_queue() {   # the oldest live ticket of the best priority is this one (tickets of dead PIDs are removed)
  local t
  for t in $(ls "$Q" 2>/dev/null | sort); do
    if kill -0 "${t##*-}" 2>/dev/null; then [ "$Q/$t" = "$TICKET" ]; return; fi
    rm -f "$Q/$t"
  done; return 1
}
while :; do
  if head_of_queue; then
    for s in $(seq 1 "$SLOTS"); do
      exec {fd}>>"$D/heavy-$s.lock"
      if flock -n "$fd"; then
        rm -f "$TICKET"
        echo "$$ $(date +%s) $*" > "$D/heavy-$s.owner"
        say "slot $s taken $(date +%T): $*"
        HEAVY_SLOT_HELD=$$ run_guarded "${HEAVY_TIMEOUT:-30m}" "$@"; rc=$?
        rm -f "$D/heavy-$s.owner"; flock -u "$fd"; exit $rc
      fi
      exec {fd}>&-
    done
  fi
  sleep "${HEAVY_POLL:-5}"
done
