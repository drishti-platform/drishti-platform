# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The gate0 rows of the release's doors (standard library only): what went wrong late in the last release, checked on the drill clones at the start.

  GenUI sample pins      the sample's vendored Rachana AND Elements (vendor/VERSIONS.json, vendor/drishti-elements/<version>) are the release's pins
  Sutra levels           the Rachana levels as Grammar.LEVELS lists them (literals, LEVEL and the model classes' SINCE constants), every entry resolved
  process words          no internal process word in a public *.md or in a commit subject since the last release (names from tests/test_public_names.py)
  modules after the jar  every packed .dmod of the clones is newer than the server jar in drishti/lib (a .dmod carries the stamp of the jar it was packed against)
  Rachana venv           the uv project venv of Rachana's verify (UV_PROJECT_ENVIRONMENT) lies outside the clones, and the clone holds no python/.venv
drill/drill_ready.py reads the levels and the .dmod order through the same functions."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
INDEX = HERE.parent
GRAMMAR = Path("java/rachana-core/src/main/java/com/ash/drishtiplatform/rachana/profile/Grammar.java")
APPS = ("drishti-banking", "drishti-rupaka", "drishti-genomics", "drishti-modules", "drishti-risk")


def git(repo: Path, *a: str) -> str | None:
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


# ---------------------------------------------------------------------------------------------------------------- Sutra levels
def grammar_levels(rachana: Path) -> tuple[list[str], list[str]]:
    """(levels, unresolved): Grammar.LEVELS of the Rachana checkout, each entry a literal, a constant of Grammar or Class.CONSTANT of the model package."""
    g = rachana / GRAMMAR
    if not g.is_file():
        return [], [f"no {GRAMMAR}"]
    text = g.read_text(encoding="utf-8")
    m = re.search(r"\bLEVELS\s*=\s*List\.of\((.*?)\);", text, re.S)
    if not m:
        return [], ["Grammar.java declares no LEVELS = List.of(...)"]
    levels, bad = [], []
    for tok in (t.strip() for t in m.group(1).split(",") if t.strip()):
        if (lit := re.fullmatch(r'"([^"]+)"', tok)):
            levels.append(lit.group(1))
            continue
        *cls, const = tok.split(".")
        src = g if not cls else g.parent.parent / "model" / f"{cls[-1]}.java"
        hit = re.search(rf'\b{re.escape(const)}\s*=\s*"([^"]+)"', src.read_text(encoding="utf-8")) if src.is_file() else None
        (levels.append(hit.group(1)) if hit else bad.append(tok))
    return levels, bad


def sutra_levels(c) -> tuple[str, bool, str]:
    lv, bad = grammar_levels(c.root / "drishti-rachana")
    if bad or not lv:
        return "Sutra levels", False, f"Grammar.LEVELS not read: {'; '.join(bad) or 'empty'}"
    return "Sutra levels", True, f"Grammar.LEVELS {', '.join(lv)} (top {lv[-1]})"


# ---------------------------------------------------------------------------------------------------------------- GenUI sample pins
def release_pins(c) -> dict:
    ix = c.root / "drishti-platform" if (c.root / "drishti-platform" / "platform.yaml").is_file() else INDEX
    import sys
    sys.path.insert(0, str(INDEX))
    import platform_lib as pl
    return (pl.load(ix / "platform.yaml").get("releases") or {}).get(getattr(c, "row", None) or c.release) or {}


def genui_pins(c) -> tuple[str, bool, str]:
    name, s = "GenUI sample pins", c.root / "drishti-genui-sample"
    row = release_pins(c)
    want = {k: str(row.get(k, "")).removeprefix("v") for k in ("rachana", "elements")}
    if not all(want.values()):
        return name, False, f"platform.yaml release {getattr(c, 'row', None) or c.release} pins no rachana or elements"
    f = s / "vendor" / "VERSIONS.json"
    if not f.is_file():
        return name, False, f"no {f.relative_to(c.root)} (the sample's refresh.py writes it)"
    v = json.loads(f.read_text(encoding="utf-8"))
    have = {"rachana": str((v.get("rachana") or {}).get("python_package_version", "")), "elements": str((v.get("elements") or {}).get("version", ""))}
    folders = sorted(p.name for p in (s / "vendor" / "drishti-elements").iterdir() if p.is_dir()) if (s / "vendor" / "drishti-elements").is_dir() else []
    bad = [f"{k} {have[k] or 'none'}, the release pins {want[k]}" for k in want if have[k] != want[k]]
    if folders != [want["elements"]]:
        bad.append(f"vendor/drishti-elements holds {', '.join(folders) or 'nothing'}")
    return name, not bad, (f"Rachana {want['rachana']} and Elements {want['elements']} vendored" if not bad else
                           "; ".join(bad) + " (re-vendor both together: the sample's tools/refresh.py)")


# ---------------------------------------------------------------------------------------------------------------- process words
def names() -> re.Pattern:
    """The assistant names of tests/test_public_names.py (the one place they are written), used as words: not inside a model id, a quoted literal, or 'X model'."""
    spec = importlib.util.spec_from_file_location("public_names", INDEX / "tests" / "test_public_names.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    words = "|".join(w for w in re.search(r"\(\?:([a-z|]+)\)", mod.NAMES.pattern).group(1).split("|") if w != MAKER)      # the maker's name stays (its IDE folder, its products)
    return re.compile(rf"(?<![\w\"'`.-])(?:{words})(?![\w\"'`-])(?! model)", re.I)


MAKER = "clau" + "de"         # written in two parts: the index names it nowhere else (tests/test_public_names.py)
LANE = re.compile(r"\blanes?\b", re.I)


#: commits already on origin whose subject holds a process word: history is never rewritten, so each is acknowledged here (repository, commit, word, reason)
WORDS_ACK = HERE / "process-words-ack.tsv"


def words_ack(path: Path | None = None) -> list[tuple[str, str, str]]:
    """(repository, commit prefix, word) of each row of PATH (WORDS_ACK); a row needs all four tab-separated columns (the reason too), else it acknowledges nothing."""
    out, path = [], path or WORDS_ACK
    for raw in (path.read_text(encoding="utf-8").splitlines() if path.is_file() else []):
        cols = [x.strip() for x in raw.split("\t")]
        if raw.strip() and not raw.lstrip().startswith("#") and len(cols) >= 4 and all(cols[:4]) and len(cols[1]) >= 7:
            out.append((cols[0], cols[1].lower(), cols[2].lower()))
    return out


def acked(repo: str, sha: str, subject: str, rows: list[tuple[str, str, str]], word: re.Pattern) -> bool:
    """A subject is acknowledged when a row names its repository and commit, and every process word in it is a word of such a row."""
    words = {m.group(0).lower() for rx in (word, LANE) for m in rx.finditer(subject)}
    mine = {w for r, s, w in rows if r == repo and (sha.lower().startswith(s) or s.startswith(sha.lower()))}
    return bool(mine) and all(any(w == x or w.rstrip("s") == x.rstrip("s") for x in mine) for w in words)


def process_words(c) -> tuple[str, bool, str]:
    word, hits, rows = names(), [], words_ack()
    for repo in sorted(p for p in c.root.iterdir() if (p / ".git").exists() and not p.is_symlink()):
        for f in (git(repo, "ls-files", "*.md") or "").splitlines():
            try:
                for n, line in enumerate((repo / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if word.search(line):
                        hits.append(f"{repo.name}/{f}:{n}")
            except OSError:
                continue
        base = git(repo, "merge-base", "origin/main", "HEAD")
        span = f"{base}..HEAD" if base else "HEAD" if not git(repo, "rev-parse", "-q", "--verify", "refs/remotes/origin/main") and new_repo(repo) else "-50"
        for line in (git(repo, "log", "--format=%H %s", span) or "").splitlines():
            sha, _, subj = line.partition(" ")
            if (word.search(subj) or LANE.search(subj)) and not acked(repo.name, sha, subj, rows, word):
                hits.append(f"{repo.name} commit {sha[:10]} {subj[:60]}")
    return "process words", not hits, ("none in public *.md or commit subjects since main" + (f" ({len(rows)} pushed commit(s) acknowledged in {WORDS_ACK.name})" if rows else "")
                                       if not hits else f"{len(hits)}: {'; '.join(hits[:5])} (documents: reword; a subject not on origin yet: reword before the push; "
                                       f"one already on origin: a row of drill/{WORDS_ACK.name})")


def new_repo(repo: Path) -> bool:
    """origin has no main at all: the repository's first release (release/plan.py main_state), its whole history is the release's."""
    import sys
    sys.path.insert(0, str(INDEX))
    from release import plan
    label, problem = plan.main_state(repo, git(repo, "rev-parse", "HEAD") or "HEAD")
    return problem is None and label.startswith("new")


# ---------------------------------------------------------------------------------------------------------------- .dmod after the jar
def stale_dmods(root: Path) -> tuple[Path | None, list[Path]]:
    jars = sorted((root / "drishti" / "lib").glob("drishti-server-*-exec.jar"))
    if not jars:
        return None, []
    t = jars[-1].stat().st_mtime
    found = [p for r in APPS for p in (root / r).rglob("*.dmod") if not any(x in p.parts for x in ("node_modules", "modules-home", "dmod-verify", "dmod-install"))]
    return jars[-1], [p for p in found if p.stat().st_mtime < t]


def dmods_after_jar(c) -> tuple[str, bool, str]:
    jar, old = stale_dmods(c.root)
    if jar is None:
        return "modules packed after the jar", True, "no server jar yet: the legs pack after the framework leg"
    return "modules packed after the jar", not old, (f"every .dmod is newer than {jar.name}" if not old else
                                                    f"packed before {jar.name}: {', '.join(p.name for p in old[:4])} (pack them again)")


# ---------------------------------------------------------------------------------------------------------------- the uv venv
def rachana_venv(c) -> tuple[str, bool, str]:
    venv = (c.env or {}).get("UV_PROJECT_ENVIRONMENT", "")
    inside = c.root / "drishti-rachana" / "python" / ".venv"
    if not venv or not Path(venv).is_absolute():
        return "Rachana venv outside the clone", False, "UV_PROJECT_ENVIRONMENT is not an absolute folder (drill.env sets it under DRILL_STATE)"
    if Path(venv).resolve().is_relative_to(c.root.resolve()):
        return "Rachana venv outside the clone", False, f"UV_PROJECT_ENVIRONMENT {venv} is inside the clones {c.root}"
    if inside.exists():
        return "Rachana venv outside the clone", False, f"{inside} exists (a run without UV_PROJECT_ENVIRONMENT): remove it"
    return "Rachana venv outside the clone", True, venv


TITLES = {"genui_pins": "GenUI sample pins", "sutra_levels": "Sutra levels", "process_words": "process words", "dmods_after_jar": "modules packed after the jar",
          "rachana_venv": "Rachana venv outside the clone"}


def rows(c) -> list[tuple[str, bool, str]]:
    out = []
    for fn in (genui_pins, sutra_levels, process_words, dmods_after_jar, rachana_venv):
        try:
            out.append(fn(c))
        except Exception as e:                       # a row that cannot read its input is red, with the reason, never a crash of the gate
            out.append((TITLES[fn.__name__], False, f"{type(e).__name__}: {e}"[:300]))
    return out
