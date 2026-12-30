#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# A read-only copy of an installed stack, the input of the upgrade proof (drill/legs/upgrade.sh). Run by hand, OUTSIDE the drill unit (which cannot read the stack).
#   drill/stack_snapshot.sh --framework DIR --envs DIR --app DIR --out DIR
# Writes <out>/<id>/{home/data, home/config (untracked files only), envs, app, origin.env, ID} and points <out>/current at it. Process state, logs and the servers
# the console learned are not copied. It holds the stack's secrets: the folder is 0700; keep it in the bench scratch. An --out inside a git tree is refused.
set -euo pipefail
FW=""; ENVS=""; APP=""; OUT=""
while [ $# -gt 0 ]; do case "$1" in --framework) FW=${2:?};; --envs) ENVS=${2:?};; --app) APP=${2:?};; --out) OUT=${2:?};; *) echo "stack_snapshot: unknown option $1" >&2; exit 3;; esac; shift 2; done
[ -d "$FW" ] && [ -d "$ENVS" ] && [ -d "$APP" ] && [ -n "$OUT" ] || { echo "stack_snapshot: --framework, --envs, --app and --out are required folders" >&2; exit 3; }
FW=$(cd "$FW" && pwd -P); ENVS=$(cd "$ENVS" && pwd -P); APP=$(cd "$APP" && pwd -P)
# the copy holds secrets: never under a work tree or a .git folder, where a commit could take it
at=$(realpath -m "$OUT"); while [ ! -d "$at" ]; do at=$(dirname "$at"); done
! env -u GIT_DIR -u GIT_WORK_TREE git -C "$at" rev-parse --git-dir >/dev/null 2>&1 || { echo "stack_snapshot: REFUSED: --out $OUT is inside a git tree ($at)" >&2; exit 3; }
umask 077; mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd -P); T=$OUT/taking.partial; rm -rf "$T"; mkdir -p "$T/home/data" "$T/envs/stack" "$T/app"
copy() { rsync -a "$@" || [ $? = 24 ]; }      # 24: a file of the live stack vanished while it was read
copy --exclude /run --exclude /logs --exclude /tmp --exclude /console/net --exclude '/stack/tmp' --exclude '/stack/nodes/*/data/run' --exclude '/stack/nodes/*/data/logs' \
  --exclude '/stack/nodes/*/data/tmp' --exclude '/net/*' "$FW/data/" "$T/home/data/"
git -C "$FW" --no-optional-locks ls-files -z --others -- config | rsync -a --from0 --files-from=- "$FW/" "$T/home/"
copy "$APP/" "$T/app/"
cp -a "$ENVS"/*.ini "$T/envs/"; cp -aL "$ENVS"/stack/{stack.yaml,member.ini,stack.ini,secrets.env} "$T/envs/stack/"; cp -aL "$ENVS/stack/nodes" "$T/envs/stack/nodes"
printf 'OWN=%q\nENVDIR=%q\nAPPDIR=%q\n' "$FW" "$ENVS" "$APP" > "$T/origin.env"
ID=$( (git -C "$FW" --no-optional-locks describe --tags --always; cd "$T" && find . -type f -printf '%P %s %T@\n' | LC_ALL=C sort) | sha256sum | cut -c1-16)
echo "$ID" > "$T/ID"; rm -rf "${OUT:?}/$ID"; mv "$T" "$OUT/$ID"; ln -sfn "$ID" "$OUT/current"
echo "stack snapshot $ID: $OUT/$ID ($OUT/current)"
