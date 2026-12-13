# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The measures of the i11 test plan (section 6): one JSON line per run in ``metrics.jsonl``, and the table ``quick.py report`` prints from it.

A line: ``ts, lane, tier, repository, sha, wait_s, run_s, rc, build_kind`` (tier: 0 commit, 1 merge, 2 batch, 3 release: the rehearsal and the drill chain; build_kind: none | incremental | chain | reactor).
The file is DRISHTI_METRICS, else ~/.cache/drishti-lanes/metrics.jsonl; it is written only when its folder exists (a machine without the
lane cache keeps nothing). heavy.sh may append lines of its own (same keys) later; this module reads them all."""
from __future__ import annotations

import json
import os
import statistics
import time
from pathlib import Path

#: tier -> (name, run budget in seconds): the plan's targets (tier 0 60 s, tier 1 10 min, tier 2 Gate P 40 min / Gate I 90 min -> the larger, tier 3 release 4 h)
TIERS = {"0": ("commit", 60), "1": ("merge", 600), "2": ("batch", 5400), "3": ("release", 14400)}
WAIT_TARGET_S = 300           # heavy queue wait: median under 5 minutes
INCREMENTAL_MAX = 2           # incremental builds per merge: median 1, never over 2


def path() -> Path:
    return Path(os.environ.get("DRISHTI_METRICS") or Path.home() / ".cache" / "drishti-lanes" / "metrics.jsonl")


def append(tier: str, repository: str, sha: str, run_s: float, rc: int, wait_s: float = 0.0, build_kind: str = "none",
           lane: str | None = None, target: Path | None = None) -> dict | None:
    """Appends one line; returns it, or None when the metrics folder does not exist."""
    f = target or path()
    if not f.parent.is_dir() or str(f) == "/dev/null":
        return None
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "lane": lane or os.environ.get("DRISHTI_LANE") or repository, "tier": str(tier),
            "repository": repository, "sha": sha, "wait_s": round(wait_s, 1), "run_s": round(run_s, 1), "rc": int(rc), "build_kind": build_kind}
    with f.open("a", encoding="utf-8") as out:
        out.write(json.dumps(line) + "\n")
    return line


def read(source: Path | None = None, since_days: float | None = None, lane: str | None = None, repository: str | None = None) -> list[dict]:
    f = source or path()
    if not f.is_file():
        return []
    cutoff = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - since_days * 86400)) if since_days else ""
    rows = []
    for raw in f.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            r = json.loads(raw)
        except ValueError:
            continue                                  # a torn line (two writers) is not a reason to lose the file
        if not isinstance(r, dict) or "tier" not in r or "run_s" not in r:
            continue
        if (cutoff and str(r.get("ts", "")) < cutoff) or (lane and r.get("lane") != lane) or (repository and r.get("repository") != repository):
            continue
        rows.append(r)
    return rows


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def summary(rows: list[dict]) -> dict:
    """tier -> {runs, failed, median_s, p90_s, max_s, budget_s, over_budget, median_wait_s}; plus 'builds': the incremental-build measure."""
    out: dict = {}
    for tier, (label, budget) in TIERS.items():
        mine = [r for r in rows if str(r.get("tier")) == tier]
        if not mine:
            continue
        runs = [float(r["run_s"]) for r in mine]
        out[tier] = {"label": label, "runs": len(mine), "failed": sum(1 for r in mine if r.get("rc")), "median_s": round(statistics.median(runs), 1),
                     "p90_s": round(pct(runs, 0.9), 1), "max_s": round(max(runs), 1), "budget_s": budget, "over_budget": sum(1 for x in runs if x > budget),
                     "median_wait_s": round(statistics.median(float(r.get("wait_s") or 0) for r in mine), 1)}
    kinds: dict[str, int] = {}
    for r in rows:
        kinds[str(r.get("build_kind") or "none")] = kinds.get(str(r.get("build_kind") or "none"), 0) + 1
    out["builds"] = kinds
    merges = [r for r in rows if str(r.get("tier")) == "1"]
    out["builds_per_merge"] = round(sum(1 for r in merges if r.get("build_kind") not in (None, "none")) / len(merges), 2) if merges else 0.0
    out["chain_builds_by_builders"] = sum(1 for r in rows if r.get("build_kind") in ("chain", "reactor") and str(r.get("tier")) != "2")
    by_repo: dict[str, int] = {}
    for r in rows:
        by_repo[str(r.get("repository"))] = by_repo.get(str(r.get("repository")), 0) + 1
    out["repositories"] = by_repo
    return out


def table(rows: list[dict]) -> str:
    s = summary(rows)
    lines = ["tier       runs  failed  median s  p90 s   max s  budget s  over  median wait s"]
    for tier in TIERS:
        t = s.get(tier)
        if t:
            lines.append(f"{tier} {t['label']:<7} {t['runs']:>5}  {t['failed']:>6}  {t['median_s']:>8}  {t['p90_s']:>5}  {t['max_s']:>6}  {t['budget_s']:>8}  {t['over_budget']:>4}  {t['median_wait_s']:>13}")
    if len(lines) == 1:
        return "no runs recorded yet in " + str(path())
    flags = []
    for tier in ("0", "1"):
        t = s.get(tier)
        if t and t["median_s"] > t["budget_s"]:
            flags.append(f"tier {tier} median {t['median_s']} s is over its budget of {t['budget_s']} s")
    waits = [t["median_wait_s"] for t in (s.get("1"), s.get("2")) if t]
    if waits and max(waits) > WAIT_TARGET_S:
        flags.append(f"heavy queue wait median {max(waits)} s is over {WAIT_TARGET_S} s")
    if s["builds_per_merge"] > INCREMENTAL_MAX:
        flags.append(f"{s['builds_per_merge']} builds per merge (target median 1, never over {INCREMENTAL_MAX})")
    if s["chain_builds_by_builders"]:
        flags.append(f"{s['chain_builds_by_builders']} chain or reactor build(s) outside tier 2 (target 0)")
    lines.append(f"builds per merge {s['builds_per_merge']}; build kinds {s['builds']}; runs per repository {s['repositories']}")
    lines += ["FLAG: " + f for f in flags] or ["no measure over its target"]
    return "\n".join(lines)
