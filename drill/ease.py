#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""The weekly drill-ease checklist: ten yes/no lines saying whether the next release proof will be short and easy. Writes drill-ease.tsv.

  drill/ease.py [TREE ...] [--release NAME] [--since YYYY-MM-DD] [--nightly RUN] [--bench DIR] [--out FILE] [--repo DIR]

TREE is a checkout of a product repository (as for guards/version_literals.py), read by lines 4 and 7. Columns: number, check, answer (yes, no or unknown),
reason. "unknown" means it cannot be computed yet, and the reason says what is missing; it is never counted as yes. Reads only, but for the file it writes.
--release (default: the pending release of platform.yaml) is the one whose deferrals count; --since (default: the date of the latest release) starts the
evidence-store lines that count; --nightly names the run label of the last nightly, whose machine hours line 10 adds up; --out defaults to
<bench>/drill-ease.tsv. rc 0 however the lines answer, 2 when an input cannot be read. Standard library only."""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "guards"), str(HERE.parent)]
import legkeys  # noqa: E402
import platform_lib  # noqa: E402
import version_literals  # noqa: E402
from run_id import LEGS, SIDE_LEGS  # noqa: E402

CHECKS = ("every merge has a green gates key", "nightly ran 7 of 7, no red older than two days", "clean room green from develop heads",
          "version-literal guard green", "no part over budget two nights running", "no stale pictures, no goldens waiting for approval",
          "quarantine, accepted and deferred lists shrinking, each line with a row and a date", "every release leg has a first green date or a deferral",
          "the kit changed only inside its window", "no reruns without a product change, last nightly within 4 machine hours")
ROW = re.compile(r"\bS\d+-\d+\b")
DAY = re.compile(r"\b20\d\d-\d\d-\d\d\b")
QUARANTINE = r"""@Tag\("quarantine"\)|mark\.quarantine"""
LISTS = ("drill/accepted.tsv", "drill/deferred.tsv")


def day_of(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(t))


def gates(repo: Path) -> tuple[str, str]:
    f = repo / "drill" / "proof.yaml"
    if not (f.is_file() and re.search(r"(?m)^gates:", f.read_text(encoding="utf-8"))):
        return "no", "there is no single gate list yet (no drill/proof.yaml with gates:), so no merge carries a gates key"
    return "unknown", "there is one gate list, but merges do not record their gates key anywhere this script reads"


def nightly(rows: list[dict], now: float) -> tuple[str, str]:
    last = {r["leg"]: r for r in rows}
    old = sorted(leg for leg, r in last.items() if r["rc"] != "0" and r["time"][:10] < day_of(now - 2 * 86400))
    if old:
        return "no", "red for more than two days: " + ", ".join(old)
    return "unknown", "no nightly record is kept yet, so 7 of 7 cannot be counted; no leg's last run is a red older than two days"


def cleanroom(rows: list[dict]) -> tuple[str, str]:
    mine = [r for r in rows if r["leg"] == "cleanroom"]
    if not mine:
        return "unknown", "no clean room run in the evidence store since the start date"
    r = mine[-1]
    if r["rc"] != "0":
        return "no", f"the last clean room run ({r['time']}) is red"
    return "unknown", f"the last clean room run ({r['time']}) is green, but the store does not say whether it ran from the develop heads"


def literal_guard(trees: list[tuple[str, Path]], allow: Path) -> tuple[str, str]:
    if not trees:
        return "unknown", "no product checkout was named on the command line"
    rows = version_literals.allow_list(allow)
    counts = {name: len(version_literals.scan(name, tree, rows)) for name, tree in trees}
    return ("no" if any(counts.values()) else "yes"), "literals: " + ", ".join(f"{k} {v}" for k, v in counts.items())


def budgets(rows: list[dict], table: Path) -> tuple[str, str]:
    limit = {}
    for line in table.read_text(encoding="utf-8").splitlines():
        f = line.split("\t")
        if len(f) >= 3 and f[0] == "leg":
            limit[f[1]] = int(f[2])
    seen: dict[str, dict[str, int]] = {}
    for r in rows:
        if r["rc"] == "0" and r["leg"] in limit and r["seconds"].isdigit() and int(r["seconds"]):
            d = seen.setdefault(r["leg"], {})
            d[r["time"][:10]] = max(d.get(r["time"][:10], 0), int(r["seconds"]))
    two = {leg: [d[k] for k in sorted(d)[-2:]] for leg, d in seen.items() if len(d) >= 2}
    if not two:
        return "unknown", "no leg with a budget has green runs on two days since the start date"
    over = [f"{leg} {a}s and {b}s (budget {limit[leg]}s)" for leg, (a, b) in sorted(two.items()) if min(a, b) > limit[leg]]
    basis = "from the evidence store's green runs by day (nightly runs are not marked yet)"
    return ("no", f"over on its last two days: {'; '.join(over)}; {basis}") if over else ("yes", f"{len(two)} leg(s) checked {basis}")


def entries(text: str) -> list[str]:
    return [x for x in text.splitlines() if x.strip() and not x.startswith("#")]


def week_ago(repo: Path, rel: str, now: float) -> int | None:
    """How many lines the list had a week ago, from git; None when the history does not reach back."""
    def git(*a: str) -> str:
        return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout
    commit = git("rev-list", "-1", f"--before={day_of(now - 7 * 86400)}T23:59:59", "HEAD").strip()
    return len(entries(git("show", f"{commit}:{rel}"))) if commit else None


def lists(repo: Path, trees: list[tuple[str, Path]], now: float) -> tuple[str, str]:
    now_n, before, said, bare = 0, 0, [], 0
    for rel in LISTS:
        f = repo / rel
        lines = entries(f.read_text(encoding="utf-8")) if f.is_file() else []
        was = week_ago(repo, rel, now)
        now_n += len(lines)
        before = None if before is None or was is None else before + was
        bare += sum(1 for x in lines if not (ROW.search(x) and DAY.search(x)))
        said.append(f"{Path(rel).stem} {len(lines)}" + ("" if was is None else f" (a week ago {was})"))
    tagged = None
    if trees:
        tagged = sum(1 for _, tree in trees for rel in version_literals.files(tree)
                     if rel.endswith((".java", ".py")) and (tree / rel).is_file() and re.search(QUARANTINE, (tree / rel).read_text("utf-8", "replace")))
        said.append(f"files with a quarantine tag {tagged}")
    text = ", ".join(said) + (f"; {bare} line(s) without both a plan row and a date" if bare else "")
    if bare or (before is not None and now_n and now_n >= before):
        return "no", text
    if tagged is None:
        return "unknown", text + "; quarantine not counted (no product checkout named)"
    if tagged:
        return "unknown", text + "; no record of last week's quarantine count or of the row and date of each tag"
    if now_n and before is None:
        return "unknown", text + "; history does not reach back a week"
    return "yes", text


def first_green(rows: list[dict], deferred: Path, release: str) -> tuple[str, str]:
    put_off = set()
    for x in entries(deferred.read_text(encoding="utf-8")) if deferred.is_file() else []:
        f = x.split("\t")
        if len(f) > 1 and release.lower() in f[1].lower().split():
            put_off.add(f[0])
    green = {r["leg"] for r in rows if r["rc"] == "0"}
    missing = [x for x in (*LEGS, *SIDE_LEGS) if x not in green and x not in put_off]
    if missing:
        return "no", f"no green run and no deferral for {release}: " + ", ".join(missing)
    return "yes", f"every leg has a green run or a deferral for {release}"


def reruns(rows: list[dict], label: str) -> tuple[str, str]:
    seen, again = set(), 0
    for r in rows:
        k = (r["leg"], r["key"])
        again += bool(r["key"]) and k in seen
        seen.add(k)
    night = [r for r in rows if label and r["run"].split(" ")[0] == label]
    hours = sum(int(r["seconds"]) for r in night if r["seconds"].isdigit()) / 3600
    text = f"{again} rerun(s) of a leg on an unchanged key"
    if night:
        text += f", {label} took {hours:.1f} machine hours"
    if again or (night and hours > 4):
        return "no", text
    if not night:
        return "unknown", text + "; name the last nightly with --nightly to add up its hours" if rows else "no runs in the evidence store since the start date"
    return "yes", text


def checklist(repo: Path, trees: list[tuple[str, Path]], rows: list[dict], release: str, label: str, now: float) -> list[tuple[str, str]]:
    return [gates(repo), nightly(rows, now), cleanroom(rows), literal_guard(trees, version_literals.ALLOW), budgets(rows, repo / "drill" / "budgets.tsv"),
            ("unknown", "no count of stale pictures or of goldens waiting for approval is kept"), lists(repo, trees, now),
            first_green(rows, repo / "drill" / "deferred.tsv", release), ("unknown", "no kit change window is written down"), reruns(rows, label)]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="ease.py", description="Write the ten-line drill-ease checklist.")
    ap.add_argument("tree", nargs="*")
    ap.add_argument("--repo", type=Path, default=HERE.parent, help="the index repository")
    ap.add_argument("--release", default="")
    ap.add_argument("--since", default="")
    ap.add_argument("--nightly", default="")
    ap.add_argument("--bench", type=Path, default=Path(os.environ.get("DRILL_BENCH_ROOT", str(Path.home() / "drishti-bench-scratch"))))
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    try:
        releases = platform_lib.load(a.repo / "platform.yaml")["releases"]
        release = a.release or next((n for n, r in releases.items() if r.get("status") == "pending"), "")
        since = a.since or max((str(r["date"]) for r in releases.values() if r.get("status") == "released"), default="")
        env = {"DRILL_BENCH_ROOT": str(a.bench), "DRILL_EVIDENCE": os.environ.get("DRILL_EVIDENCE", "")}
        rows = [r for r in legkeys.rows(env) if r["time"][:10] >= since]
        trees = [version_literals.named(x) for x in a.tree]
        for _, tree in trees:
            if not tree.is_dir():
                raise ValueError(f"{tree}: not a folder")
        lines = checklist(a.repo, trees, rows, release, a.nightly, time.time())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, platform_lib.PlatformError) as e:
        print(f"ease: {e}", file=sys.stderr)
        return 2
    out = a.out or a.bench / "drill-ease.tsv"
    out.parent.mkdir(parents=True, exist_ok=True)
    text = f"# drill-ease, written {time.strftime('%F %T')}; release {release}; evidence since {since}\nn\tcheck\tanswer\treason\n"
    text += "".join(f"{n}\t{check}\t{answer}\t{reason}\n" for n, (check, (answer, reason)) in enumerate(zip(CHECKS, lines), 1))
    out.write_text(text, encoding="utf-8")
    print(text, end="")
    print(f"ease: written to {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
