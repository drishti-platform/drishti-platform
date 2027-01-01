#!/usr/bin/env python3
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""Per-leg input keys and the evidence store of green legs (release process R3; design: plans/rel3-leg-keys-design.md).

A leg's KEY is a hash of exactly what the leg reads, all read from the kit at key time:
  repo   the git tree of every (repository, path) of stages.READS[leg]; a tracked change or an untracked, not ignored file under a read path refuses the key (rc 3)
  kit    the bytes on disk of every kit file of the leg's closure (its file, legs/lib.sh, drill.env, leg_verdict.sh, quick.py, and every kit file they name, followed)
  env    every variable the closure names, every name the site file and drill.env assign, every exported DRILL_/DRISHTI_/MAVEN_/JAVA_/PYTEST_/PLAYWRIGHT_ name;
         minus PLACE (where and how fast, never what is proven); paths are written relative to the place variables, so a key holds no folder of one run
  tool   one fingerprint per run: the JDK's release file, the Maven version of every wrapper, the interpreter and its installed distributions, the browsers
  up     the keys of the legs whose artefacts it reads: a leg declares what it makes in one header line (# makes: VAR ...); a leg whose closure names one of
         those variables builds on it (only legs earlier in run_id.LEGS; wave0, drill/wave0.py, comes first)
Beside it a DOC-FREE key: the same, with the read paths' documents (*.md, docs/) left out and the upstream doc-free keys (stages.py judge --docs-ok).

  legkeys.py [--load RELEASE] COMMAND ...   --load: source the site file and drill.env first (the judge, parallel.sh's verdict); chain.sh has them loaded
  legkeys.py key LEG                print the leg's key (rc 3: it cannot be computed; the reason on stderr)
  legkeys.py keys [LEG...]          leg, key, doc-free key, upstream; one line each
  legkeys.py env LEG                the env the leg gets (secrets hashed), then every line in which the leg itself or legs/lib.sh sets a variable
  legkeys.py why LEG                every input line of the leg's key, and what moved since its last green key on this host
  legkeys.py basis LEG REPO         the leg's key without REPO's tree: the name of a journal that REPO's own resume rebases (the framework leg's)
  legkeys.py tools                  the tool fingerprint (chain.sh exports it once per run as DRILL_TOOLS_PRINT)
  legkeys.py plan [LEG...]          the legs to run, in order: no green line for the current key, and each producer whose artefact a leg to run lacks (rc 4: wave0 must run)
  legkeys.py ready LEG              rc 0 when every artefact the leg reads carries its producer's current key, else rc 3 naming the producer
  legkeys.py begin LEG KEY          before a leg: its own stamps go (a producer half done proves nothing); a state folder of another key starts empty
  legkeys.py record LEG KEY RC SECONDS LOG RUN    after a leg: one line in the store; a green producer stamps what it made
  legkeys.py green LEG KEY          rc 0 when the LATEST line of (this host, leg, key) is green
  legkeys.py verdict [LEG...]       every leg has a green line for its current key (rc 1 lists those without; an unstable leg, red after green on the same key, is named)

Store: DRILL_EVIDENCE (drill.env: <bench>/evidence/legs.tsv), one per machine, every release label; tab-separated: time, host, leg, key, doc-free key, rc, seconds, log, run,
moved (the inputs, by name, that moved since the leg's previous line on this host; lines written before this column have 9 fields and are still read).
Only chain.sh writes it. evidence/keys/<key>.json holds the input lines of every key it saw (secrets as a hash). Standard library only."""
from __future__ import annotations

import fcntl
import fnmatch
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
sys.path.insert(0, str(HERE))
from run_id import LEGS, SIDE_LEGS  # noqa: E402

FORMAT = "legkeys-format 2"          # a change of the key lines changes this line, and so every key
ORDER = ("wave0", *LEGS, *SIDE_LEGS)  # producers come before the legs that read what they make
FIXED_SH = ("drill/legs/lib.sh", "drill/drill.env", "drill/leg_verdict.sh", "quick.py")
FIXED_PY = ("drill/drill.env",)
SETTINGS = "drill/drill.env"         # names settings; its references are no use of an artefact
PREFIXES = ("DRILL_", "DRISHTI_", "MAVEN_", "JAVA_", "PYTEST_", "PLAYWRIGHT_")
#: where and how fast, never what is proven (one reviewed list; tests/test_leg_keys.py fails on a drill.env name in neither this nor KEYED)
PLACE = (
    "*_LOG_DIR", "*_LOG", "TMPDIR", "TMP", "TEMP", "DRILL_STATE", "*_STATE", "*_M2", "DRILL_FW_HOME_*", "*_LAKE_CACHE", "*_PORT", "*_PORTS", "*_PORT_LOCK*",
    "DRILL_PART_*_WORKERS", "DRILL_PART_*_THREADS", "DRILL_PART_*_GB", "DRILL_KILL_MIN_*", "DRILL_LEG_FREE_GB_*", "*_TIMEOUT", "*_FREE_GB", "DRILL_DISK_*",
    "DRILL_BENCH_ROOT", "DRILL_LANES_ROOT", "DRILL_PLATFORM_ROOT", "DRILL_OWNER_DIR", "DRILL_ROOT", "DRILL_RELEASE", "DRILL_SITE_ENV", "DRILL_ENV_FILE", "DRILL_EVIDENCE",
    "DRILL_COUNTED", "DRILL_NO_INDEXER_MASK", "DRILL_PREFLIGHT", "DRILL_CLEAN", "DRILL_UNITS", "DRILL_SIDE_*", "DRILL_LOADAVG", "DRILL_APP1_LOAD_WAITS",
    "DRILL_TOOLS_PRINT", "DRILL_FW_LIB", "DRILL_RUPAKA_DMOD", "DRISHTI_LANE_EVIDENCE_DIR", "HEAVY_*", "PATH", "PWD", "OLDPWD", "SHLVL", "_", "HOME", "XDG_*",
    "UV_CACHE_DIR", "UV_PROJECT_ENVIRONMENT", "PLAYWRIGHT_BROWSERS_PATH", "DRILL_MAX_THREADS", "DRILL_JVM_LIMIT", "DRILL_TOOLS_LIMIT", "DRILL_PORT_LOCK_WAIT", "TERM", "LANG", "LC_*",
    "DRILL_FW_JOURNALS", "DRILL_JOURNAL", "DRILL_ROOM_DIR", "DRILL_ROOM_RELEASE", "DRILL_RELEASE_INI", "DRILL_LIST_*", "DRILL_STACK_SNAPSHOT",   # the side legs: folders and branch names; the commits are keyed by their trees, the snapshot by its ID (# input:)
    "USER", "LOGNAME", "SHELL", "DISPLAY", "DBUS_*", "SSH_*", "INVOCATION_ID", "JOURNAL_STREAM", "SYSTEMD_*", "MANAGERPID",
)
#: drill.env names that are keyed on purpose (reviewed with PLACE)
KEYED = (
    "DRILL_API_VERSION", "DRISHTI_GOLDEN_REQUIRED", "DRISHTI_PYTHON", "DRISHTI_ENGINES_HOME", "DRISHTI_RISK_HOME", "DRISHTI_LOCAL_MAVEN_REPO", "DRISHTI_TOOLS_HOME",
    "DRILL_JAVA_HOME", "DRISHTI_JAVA_HOME", "JAVA_HOME", "MAVEN_OPTS", "DRILL_REQUIRE_ENGINES", "DRISHTI_API_HOME", "DRILL_MVN_ARGS", "DRILL_JAVA_CORE_ARGS",
    "DRILL_JAVA_IT_ARGS", "DRILL_PYOVERLAY", "PYTHONPATH", "DRILL_BROWSER_RERUNS", "DRILL_SETUP_ERRORS_MAX", "DRILL_BUILD_LAKE", "DRILL_ELEMENTS_VERSION", "DRISHTI_RACHANA_HOME", "DRISHTI_TEST_RACHANA_HOME",
    "DRISHTI_RACHANA", "DRISHTI_ELEMENTS_HOME", "DRISHTI_ELEMENTS", "DRISHTI_MINIO_BIN", "DRILL_APP1_HOME", "DRILL_APP2_HOME", "DRILL_APP2_ENGINE_BUILD",
    "DRILL_RUPAKA_HOME", "DRILL_APP1_CONSOLE_ARGS", "DRISHTI_RISK_RECORDED", "MAVEN_ARGS", "DRISHTI_MODULES_HOME", "DRISHTI_TEST_ACCESS_GRID",
)
#: a relaxing switch is keyed whatever PLACE says: a relaxed green never matches a strict key
RELAX = ("DRILL_SKIPS", "DRILL_SMOKE", "DRILL_STORES", "DRILL_LIBS_COMPILE")
SECRET = re.compile(r"SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIAL|_KEY$")
STAMPS = "leg-keys"                  # <folder>/leg-keys/<leg>.key: never an input (our own)
#: an untracked file under a data/tmp folder is a build's own scratch (a JVM's temp folder, surefire's streams), never an input: a leg beside writes there
SCRATCH = "data/tmp"
KIT_EXT = r"(?:sh|py|txt|tsv|toml|env)"
PATHCH = r"[A-Za-z0-9_.${}*/-]"
SH_ANCHORS = (
    (re.compile(rf'\$\{{?HERE\}}?/({PATHCH}+)'), "dir"),
    (re.compile(rf'\$\{{?IDX\}}?/({PATHCH}+)'), "kit"),
    (re.compile(rf'\$\(dirname "\$\(readlink -f "\$0"\)"\)/({PATHCH}+)'), "dir"),
    (re.compile(rf'\$\(dirname "\$\{{BASH_SOURCE\[0\]\}}"\)/({PATHCH}+)'), "dir"),
)
#: orchestration: order, disk and kill times, never a verdict (the verdict is leg_verdict.sh); never an input, even where a leg names one (its kit tests prove it)
ORCHESTRATION = {"drill/chain.sh", "drill/parallel.sh", "drill/run_id.py", "drill/clean.py", "drill/stages.py", "drill/legkeys.py"}
SH_NAME = re.compile(r"\$\{?#?([A-Z][A-Z0-9_]*)")
PY_IMPORT = re.compile(r"^\s*(?:from\s+([A-Za-z_]\w*)\s+import|import\s+([A-Za-z_][\w ,]*?)(?:\s+as\s+\w+)?\s*(?:#.*)?$)", re.M)
PY_WITHNAME = re.compile(rf'with_name\(\s*["\']([A-Za-z0-9_.-]+\.{KIT_EXT})["\']')
PY_HERE = re.compile(r'HERE\s*/\s*"([^"]+)"((?:\s*/\s*"[^"]+")*)')
PY_NAME = re.compile(r'(?:environ(?:\.get)?\(?\s*\[?|getenv\(\s*|\benv(?:\.get\(|\[)\s*)["\']([A-Z][A-Z0-9_]*)["\']')
HEADER = re.compile(r"^#\s*(makes|state|input):\s*(.*)$", re.M)


class KeyError_(Exception):
    """The key cannot be computed: rc 3."""


def git(repo: Path, *a: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)


def blob(path: Path, data: bytes | None = None) -> str:
    """git hash-object of the file on disk (or of ``data``, what of it counts): what ran is what is keyed."""
    data = path.read_bytes() if data is None else data
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def is_doc(path: str) -> bool:
    return path.endswith(".md") or path.startswith("docs/") or "/docs/" in f"/{path}"


def place(name: str) -> bool:
    return name not in RELAX and any(fnmatch.fnmatchcase(name, p) for p in PLACE)


# ----------------------------------------------------------------------------------------------------------- the closure of a leg's kit files
def leg_file(leg: str) -> str:
    return "drill/wave0.py" if leg == "wave0" else f"drill/legs/{leg}.sh"


def header(leg: str, kind: str) -> list[str]:
    f = KIT / leg_file(leg)
    text = f.read_text(encoding="utf-8") if f.is_file() else ""
    return [w for m in HEADER.finditer(text) if m[1] == kind for w in m[2].split()]


def _resolve(base: Path, ref: str) -> list[str]:
    ref = ref.rstrip(".,:;")
    pattern = re.sub(r"\$\{[^}]*\}|\$\w+", "*", ref)
    if "$" in pattern or "{" in pattern or "}" in pattern:
        return []
    full = os.path.normpath(base / pattern)
    try:
        rel = os.path.relpath(full, KIT)
    except ValueError:
        return []
    if rel.startswith(".."):
        return []
    return sorted(str(p.relative_to(KIT)) for p in KIT.glob(rel) if p.is_file()) if any(c in rel for c in "*?[") else ([rel] if (KIT / rel).is_file() else [])


def per_release(ref: str) -> bool:
    """A name whose only variable is the release (a per-release allowance file): a file a release MAY have; none for this release is no finding (its glob still keys any that appear)."""
    names = re.findall(r"\$\{?(\w+)", ref)
    return bool(names) and set(names) == {"DRILL_RELEASE"}


def kit_ref(ref: str) -> bool:
    """A reference to a kit FILE (a folder such as $HERE/.. names none)."""
    return bool(re.search(rf"\.{KIT_EXT}$", ref.rstrip(".,:;")))


def scan(rel: str) -> tuple[set[str], set[str], set[str]]:
    """(the kit files a kit file names, the references it makes that name no kit file, the variable names it reads)."""
    f = KIT / rel
    text = f.read_text(encoding="utf-8", errors="replace")
    files, missing, names = set(), set(), set()
    if f.suffix == ".py":
        for m in PY_IMPORT.finditer(text):
            for mod in (m[1],) if m[1] else (x.strip().split()[0] for x in m[2].split(",") if x.strip()):
                if (f.parent / f"{mod}.py").is_file():
                    files.add(str((f.parent / f"{mod}.py").relative_to(KIT)))
        for m in PY_WITHNAME.finditer(text):
            got = _resolve(f.parent, m[1])
            files.update(got) if got else missing.add(f"{rel}: with_name({m[1]})")
        for m in PY_HERE.finditer(text):
            ref = "/".join([m[1], *re.findall(r'"([^"]+)"', m[2] or "")])
            got = _resolve(f.parent, ref)
            files.update(got) if got or not kit_ref(ref) else missing.add(f"{rel}: HERE / {ref}")
        names.update(m[1] for m in PY_NAME.finditer(text))
    else:
        code = "\n".join(x for x in text.splitlines() if not x.lstrip().startswith("#"))
        for rx, kind in SH_ANCHORS:
            base = {"dir": f.parent, "kit": KIT}[kind]
            for m in rx.finditer(code):
                ref = m[1].rstrip(".,:;}") if m[1].count("}") > m[1].count("{") else m[1]
                got = _resolve(base, ref)
                files.update(got) if got or not kit_ref(ref) or per_release(ref) else missing.add(f"{rel}: {m[0]}")
        names.update(m[1] for m in SH_NAME.finditer(code))
    files.discard(rel)
    return files - ORCHESTRATION, missing, names


_CLOSURE: dict[str, tuple] = {}


def _walk(todo: list[str]) -> tuple[set[str], set[str], set[str]]:
    seen, missing, names = set(), set(), set()
    while todo:
        rel = todo.pop()
        if rel in seen or not (KIT / rel).is_file():
            if not (KIT / rel).is_file():
                missing.add(f"{rel}: no such kit file")
            seen.add(rel)
            continue
        seen.add(rel)
        files, miss, n = scan(rel)
        missing |= miss
        names |= n
        todo.extend(sorted(files - seen))
    return seen, missing, names


def closure(leg: str) -> tuple[list[str], list[str], set[str], set[str]]:
    """(kit files, unresolved references, every name read, the names the leg's own files read: its file, legs/lib.sh and what they name, not the settings
    file and not the verdict tools every leg shares: what decides the artefacts it reads)."""
    if leg in _CLOSURE:
        return _CLOSURE[leg]
    first = leg_file(leg)
    seen, missing, names = _walk([first, *(FIXED_PY if first.endswith(".py") else FIXED_SH)])
    own = _walk([first] if first.endswith(".py") else [first, "drill/legs/lib.sh"])[0] - {SETTINGS}
    used = {n for f in own for n in scan(f)[2]}
    _CLOSURE[leg] = (sorted(seen), sorted(missing), names, used)
    return _CLOSURE[leg]


def upstream(leg: str) -> list[str]:
    """The producers earlier in ORDER whose made variables the leg's closure reads (outside the settings file)."""
    used = closure(leg)[3]
    return [p for p in ORDER[: ORDER.index(leg)] if set(header(p, "makes")) & used]


# ----------------------------------------------------------------------------------------------------------- the parts of a key
def assigned(path: Path) -> set[str]:
    """The names a settings file assigns (NAME=, export NAME, : "${NAME:=...}")."""
    if not path.is_file():
        return set()
    text = path.read_text(encoding="utf-8", errors="replace")
    out = set(re.findall(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=", text, re.M))
    out |= set(re.findall(r'\$\{([A-Za-z_][A-Za-z0-9_]*):?[=]', text))
    for line in (x.split("#", 1)[0] for x in re.findall(r"^\s*export\s+(.*)$", text, re.M)):
        out |= {w.split("=", 1)[0] for w in line.split() if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(=.*)?", w)}
    return out


def normalise(value: str, env: dict) -> str:
    anchors = sorted(((v, n) for n, v in env.items() if place(n) and n not in ("PWD", "OLDPWD", "_") and v.startswith("/") and len(v) > 1 and ":" not in v),
                     key=lambda x: (-len(x[0]), x[1]))
    for v, n in anchors:
        value = value.replace(v.rstrip("/"), f"<{n}>")
    rel = env.get("DRILL_RELEASE", "")
    if len(rel) >= 2:
        value = re.sub(rf"(?<![A-Za-z0-9]){re.escape(rel)}(?![A-Za-z0-9])", "<DRILL_RELEASE>", value)
    return value


#: the legs whose name marks a setting as theirs (DRILL_APP1_...); the framework's settings (DRILL_FW_...) are the whole chain's
LEG_NAMES = frozenset(x.upper() for x in ORDER if x not in ("wave0", "framework"))


def another_legs(name: str, leg: str) -> bool:
    """True for a setting named after another leg that this leg's own files do not read: it moves that leg's key, not this one's."""
    m = re.match(r"DRILL_([A-Z0-9]+)_", name)
    return bool(m) and m[1] in LEG_NAMES and m[1] != leg.upper() and name not in RELAX and name not in closure(leg)[3]


#: the index files that are the drill's record, not anything a leg builds or runs: the accepted and deferred reds, and the kit's own tests
LEDGERS = ("drill/accepted.tsv", "drill/deferred.tsv", "tests/")


def is_ledger(path: str) -> bool:
    return any(path == x or (x.endswith("/") and path.startswith(x)) for x in LEDGERS)


def undated(data: bytes) -> bytes:
    """platform.yaml with the newest release row (the first under releases:, the one being published) as it was before the publish day was written
    (drill/cut.py redate): the date is words on a page, and writing it at publish moves no key. Any other change of the file does. No setting decides
    the row, so a drill under another label computes the same keys."""
    sys.path.insert(0, str(KIT))
    from platform_lib import PENDING, release_row_date
    text = data.decode("utf-8", "replace")
    first = re.search(r"(?m)^releases:\n(?:[ \t]*(?:#.*)?\n)*  ([^ \t#][^:\n]*):", text)
    m = release_row_date(text, first[1]) if first else None
    return (text[:m.start(2)] + PENDING + text[m.end(2):]).encode() if m else data


def env_lines(leg: str, env: dict) -> list[str]:
    names = set(closure(leg)[2]) | assigned(KIT / SETTINGS) | {n for n in env if n.startswith(PREFIXES)}
    if env.get("DRILL_SITE_ENV"):
        names |= assigned(Path(env["DRILL_SITE_ENV"]))
    out = []
    for n in sorted(names):
        if place(n) or another_legs(n, leg):
            continue
        v = env.get(n)
        if v is None:
            out.append(f"env {n} <unset>")
        elif SECRET.search(n):
            out.append(f"env {n} sha256:{hashlib.sha256(v.encode()).hexdigest()[:16]}")
        else:
            out.append(f"env {n}={normalise(v, env)}")
    return out


_TOOLS: dict[str, list[str]] = {}


def tools(env: dict) -> list[str]:
    """One fingerprint for the run: JDK, Maven of every wrapper, the interpreter and its distributions, the browsers. Image tags live in repository code (part repo)."""
    if env.get("DRILL_TOOLS_PRINT"):
        return env["DRILL_TOOLS_PRINT"].splitlines()
    if "x" in _TOOLS:
        return _TOOLS["x"]
    out = []
    rel = Path(env.get("DRILL_JAVA_HOME", "")) / "release"
    props = dict(re.findall(r'^(\w+)="?(.*?)"?$', rel.read_text(encoding="utf-8", errors="replace"), re.M)) if env.get("DRILL_JAVA_HOME") and rel.is_file() else {}
    out += [f"tool java {k} {props.get(k, '<none>')}" for k in ("JAVA_VERSION", "JAVA_RUNTIME_VERSION", "IMPLEMENTOR")]
    root = Path(env.get("DRILL_ROOT", "/nonexistent"))
    for d in sorted(root.iterdir()) if root.is_dir() else []:
        for w in (d / "java" / ".mvn/wrapper/maven-wrapper.properties", d / ".mvn/wrapper/maven-wrapper.properties"):
            if w.is_file():
                m = re.search(r"apache-maven-([\w.-]+?)-bin", w.read_text(encoding="utf-8", errors="replace"))
                out.append(f"tool maven {d.name}/{w.relative_to(d).parts[0]} {m[1] if m else '<unknown>'}")
    py = env.get("DRISHTI_PYTHON", "")
    code = "import sys,importlib.metadata as m;print(sys.version.split()[0]);print('\\n'.join(sorted({f\"{d.metadata['Name']}=={d.version}\" for d in m.distributions()})))"
    try:
        r = subprocess.run([py, "-I", "-c", code], capture_output=True, text=True, timeout=120) if py else None
    except OSError:
        r = None
    if r and r.returncode == 0:
        lines = r.stdout.splitlines()
        out += [f"tool python {lines[0]}", f"tool python-dists {hashlib.sha256(chr(10).join(lines[1:]).encode()).hexdigest()[:16]} ({len(lines) - 1})"]
    else:
        out.append(f"tool python <none: {py or 'DRISHTI_PYTHON unset'}>")
    br = Path(env.get("PLAYWRIGHT_BROWSERS_PATH", "/nonexistent"))
    out.append("tool browsers " + (",".join(sorted(p.name for p in br.iterdir() if p.is_dir())) if br.is_dir() else "<none>"))
    _TOOLS["x"] = out
    return out


_REPO: dict[tuple, tuple[list[str], list[str]]] = {}


def repo_lines(leg: str, env: dict) -> tuple[list[str], list[str]]:
    """(lines of the key, lines of the doc-free key) of the repositories the leg reads; KeyError_ on a changed or untracked file under a read path."""
    import stages                                     # here only: stages imports this module
    root = Path(env.get("DRILL_ROOT", "/nonexistent"))
    out, free = [], []
    for r, paths in sorted((stages.READS.get(leg) or stages.SIDE_READS.get(leg, {})).items()):
        index = r == "drishti-platform"
        k = (str(root), r, paths)
        if k not in _REPO:
            repo = root / r
            if not (repo / ".git").exists():
                _REPO[k] = ([f"repo {r} <no checkout>"], [f"repo {r} <no checkout>"])
            else:
                spec = [p for p in paths if p]
                st = git(repo, "status", "--porcelain=v1", "--untracked-files=all", "--", *spec)
                if st.returncode:
                    raise KeyError_(f"{r}: git status failed: {st.stderr.strip()[-200:]}")
                bad = [x for x in st.stdout.splitlines() if x.strip() and f"/{STAMPS}/" not in f"/{x[3:]}"
                       and not (x.startswith("??") and f"/{SCRATCH}/" in f"/{x[3:]}") and not (index and is_ledger(x[3:]))]
                if bad:
                    raise KeyError_(f"{r} holds changed or untracked files under what leg {leg} reads: {'; '.join(x.strip() for x in bad[:4])}")
                lines = []
                for p in paths or ("",):
                    t = git(repo, "rev-parse", f"HEAD:{p}" if p else "HEAD^{tree}")
                    lines.append(f"repo {r} {p or '.'} {t.stdout.strip() if t.returncode == 0 else '<absent>'}")
                ls = git(repo, "ls-tree", "-r", "--full-tree", "HEAD", "--", *spec)
                if ls.returncode:
                    raise KeyError_(f"{r}: git ls-tree failed: {ls.stderr.strip()[-200:]}")
                listed = ls.stdout.splitlines()
                if index:                           # file by file: the drill's ledgers are left out, and platform.yaml counts without the publish day
                    listed = [x for x in listed if not is_ledger(x.split("\t", 1)[-1])]
                    dated = git(repo, "show", "HEAD:platform.yaml")
                    if dated.returncode == 0:
                        same = blob(repo / "platform.yaml", undated(dated.stdout.encode()))
                        listed = [f"100644 blob {same}\tplatform.yaml" if x.endswith("\tplatform.yaml") else x for x in listed]
                    lines = [f"repo {r} packed {hashlib.sha256(chr(10).join(listed).encode()).hexdigest()[:20]} ({len(listed)} files)"]
                kept = [x for x in listed if not is_doc(x.split("\t", 1)[-1])]
                _REPO[k] = (lines, [f"repo-docfree {r} {hashlib.sha256(chr(10).join(kept).encode()).hexdigest()[:20]} ({len(kept)} files)"])
        out += _REPO[k][0]
        free += _REPO[k][1]
    return out, free


def checkouts(leg: str, env: dict) -> None:
    """A checkout the leg names by a variable must be a clone in the drill root, or what it reads is outside the key."""
    root = Path(env.get("DRILL_ROOT", "/nonexistent")).resolve()
    for n in sorted(closure(leg)[2]):
        v = env.get(n, "")
        if n.endswith("_HOME") and v.startswith("/") and (Path(v) / ".git").exists() and root not in Path(v).resolve().parents:
            raise KeyError_(f"{n}={v} is a checkout outside the drill root {root}: what leg {leg} reads there is in no key")


_KEYS: dict[str, tuple[str, str, list[str], str]] = {}


def key_of(leg: str, env: dict | None = None) -> tuple[str, str, list[str], str]:
    """(key, doc-free key, input lines, state key). KeyError_ when it cannot be computed. The state key leaves the relaxing switches out: a state folder
    (an inner journal that resumes) stays valid between a full run and its own resume on the same inputs, never across other inputs."""
    env = dict(os.environ) if env is None else env
    if leg in _KEYS:
        return _KEYS[leg]
    if leg not in ORDER:
        raise KeyError_(f"no leg {leg} (legs: {' '.join(ORDER)})")
    files, missing, _, _ = closure(leg)
    checkouts(leg, env)
    repo, free = repo_lines(leg, env)
    kit = [f"kit {f} {blob(KIT / f, undated((KIT / f).read_bytes()) if f == 'platform.yaml' else None)}" for f in files if (KIT / f).is_file()] + [f"kit-unresolved {m}" for m in missing]
    ups = [(p, key_of(p, env)) for p in upstream(leg)]
    inputs = []                                  # a folder outside the repositories whose ID file says what it holds (# input: VAR)
    for v in header(leg, "input"):
        f = Path(env.get(v) or "/nonexistent") / "ID"
        inputs.append(f"input {v} {f.read_text(encoding='utf-8').strip() if f.is_file() else '<none>'}")
    common = [FORMAT, f"leg {leg}", *kit, *env_lines(leg, env), *tools(env), *inputs]
    lines = [*common, *repo, *(f"up {p} {k[0]}" for p, k in ups)]
    flines = [*common, *free, *(f"up-docfree {p} {k[1]}" for p, k in ups)]
    slines = [x for x in lines if not x.startswith("up ") and not any(x.startswith(f"env {n}") and x[4 + len(n)] in "= " for n in RELAX)]
    slines += [f"up-state {p} {k[3]}" for p, k in ups]
    h = lambda xs: hashlib.sha256("\n".join(xs).encode()).hexdigest()[:20]
    _KEYS[leg] = (h(lines), h(flines), lines, h(slines))
    return _KEYS[leg]


def basis(leg: str, repo: str, env: dict) -> str:
    """The leg's key without the tree of one repository, whose own journal decides what its changes reach (the framework drill's rebase): a
    journal is kept only while every other input (the other repositories, the kit, the environment, the tools, the upstream keys) is the same."""
    lines = [x for x in key_of(leg, env)[2] if not x.startswith(f"repo {repo} ")]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:20]


def reset() -> None:
    """Forget what this process computed (a judge after a commit, a test)."""
    for c in (_CLOSURE, _KEYS, _REPO, _TOOLS):
        c.clear()


# ----------------------------------------------------------------------------------------------------------- stamps and state folders
def folders(leg: str, kind: str, env: dict) -> list[Path]:
    return [Path(env[v]) for v in header(leg, kind) if env.get(v)]


def stamp_file(folder: Path, leg: str) -> Path:
    return folder / STAMPS / f"{leg}.key"


def stamp_of(folder: Path, leg: str) -> str:
    f = stamp_file(folder, leg)
    return f.read_text(encoding="utf-8").strip() if f.is_file() else ""


def write_stamp(folder: Path, leg: str, key: str) -> None:
    stamp_file(folder, leg).parent.mkdir(parents=True, exist_ok=True)
    stamp_file(folder, leg).write_text(key + "\n", encoding="utf-8")


def unstamp(leg: str, env: dict) -> None:
    for f in folders(leg, "makes", env):
        stamp_file(f, leg).unlink(missing_ok=True)


def stamped(leg: str, key: str, env: dict, only: set[str] | None = None) -> list[str]:
    """What is wrong with the artefacts of a producer (only: those a reader names): [] when each folder carries its key."""
    out = []
    for v in header(leg, "makes"):
        if only is not None and v not in only:
            continue
        f = Path(env[v]) if env.get(v) else None
        if f is None:
            out.append(f"{v} is not set")
        elif stamp_of(f, leg) != key:
            out.append(f"{f} is {'not there' if not f.exists() else 'of another key' if stamp_of(f, leg) else 'not stamped'}")
    return out


def ready(leg: str, env: dict) -> list[str]:
    """[] when every artefact the leg reads carries its producer's current key."""
    return [f"{p}: {w}" for p in upstream(leg) for w in stamped(p, key_of(p, env)[0], env, closure(leg)[3])]


def begin(leg: str, key: str, env: dict) -> None:
    """Before a leg runs: its own stamps go; a state folder of another state key is moved aside (one copy kept, <folder>-stale) and starts empty."""
    unstamp(leg, env)
    if key != key_of(leg, env)[0]:
        raise KeyError_(f"leg {leg}: the key given ({key}) is not the current one ({key_of(leg, env)[0]})")
    skey = key_of(leg, env)[3]
    for f in folders(leg, "state", env):
        if f.exists() and stamp_of(f, f"{leg}.state") != skey:
            old = f.with_name(f.name + "-stale")
            if old.exists():
                for dp, dn, _ in os.walk(old):
                    for n in dn:
                        try:
                            os.chmod(os.path.join(dp, n), 0o700)
                        except OSError:
                            pass
                shutil.rmtree(old, ignore_errors=True)
            f.rename(old)
            print(f"legkeys: {f} held the state of other inputs: moved to {old}; leg {leg} starts from an empty state")
        write_stamp(f, f"{leg}.state", skey)


# ----------------------------------------------------------------------------------------------------------- the evidence store
COLUMNS = ("time", "host", "leg", "key", "dockey", "rc", "seconds", "log", "run", "moved")
OLD_FIELDS = 9                       # a line written before the "moved" column: still read, its "moved" empty


def parse_rows(text: str) -> list[dict]:
    """The store's lines: every line of at least the first 9 fields (older lines have no "moved"); a new column only ever goes at the end."""
    out = []
    for x in text.splitlines():
        f = x.split("\t")
        if len(f) >= OLD_FIELDS:
            out.append(dict(zip(COLUMNS, f + [""] * (len(COLUMNS) - len(f)))))
    return out


def input_name(line: str) -> str:
    """What an input line is about, without its value: "env DRILL_X", "kit drill/legs/on.sh", "repo drishti", "tool java", "up libs"."""
    w = line.split(" ")
    if w[0] == "env":
        return "env " + re.split(r"[= ]", line[4:], maxsplit=1)[0]
    return " ".join(w[:2]) if len(w) > 1 else w[0]


def moved(leg: str, lines: list[str], all_rows: list[dict], kdir: Path, key: str) -> str:
    """What moved since the leg's last line on another key (the inputs by name, without values): "first" with no such line, "-" on the same key,
    "?" when that key's input lines were not kept."""
    last = next((r for r in reversed(all_rows) if r["leg"] == leg), None)
    if last is None:
        return "first"
    if last["key"] == key:
        return "-"
    kf = kdir / f"{last['key']}.json"
    if not kf.is_file():
        return "?"
    was = set(json.loads(kf.read_text(encoding="utf-8"))["lines"])
    names = sorted({input_name(x) for x in was.symmetric_difference(lines)})
    return ",".join(names[:12]) + (f",+{len(names) - 12} more" if len(names) > 12 else "") if names else "-"


def store(env: dict) -> Path:
    if env.get("DRILL_EVIDENCE"):
        return Path(env["DRILL_EVIDENCE"])
    return Path(env.get("DRILL_BENCH_ROOT", str(Path.home() / "drishti-bench-scratch"))) / "evidence" / "legs.tsv"


def rows(env: dict, host: str | None = None) -> list[dict]:
    f, host = store(env), host or socket.gethostname()
    if not f.is_file():
        return []
    return [r for r in parse_rows(f.read_text(encoding="utf-8")) if r["host"] == host]


def latest(all_rows: list[dict], leg: str, key: str, field: str = "key") -> dict | None:
    return next((r for r in reversed(all_rows) if r["leg"] == leg and r[field] == key), None)


def green(all_rows: list[dict], leg: str, key: str, field: str = "key") -> bool:
    r = latest(all_rows, leg, key, field)
    return bool(r) and r["rc"] == "0"


def unstable(all_rows: list[dict], leg: str, key: str) -> bool:
    mine = [r for r in all_rows if r["leg"] == leg and r["key"] == key]
    return bool(mine) and mine[-1]["rc"] != "0" and any(r["rc"] == "0" for r in mine)


def record(leg: str, key: str, rc: str, seconds: str, log: str, run: str, env: dict) -> None:
    f = store(env)
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        k, dockey, lines, _ = key_of(leg, env)
    except KeyError_:
        k, dockey, lines = "", "", []
    if k != key:                                   # the inputs moved while the leg ran, or were never keyed: the line proves nothing
        dockey = "-"
    what = moved(leg, lines, rows(env), f.parent / "keys", key) if lines and k == key else "?"
    line = "\t".join((time.strftime("%F %T"), socket.gethostname(), leg, key, dockey, str(rc), str(seconds), log, run, what)) + "\n"
    with f.open("a", encoding="utf-8") as out:
        fcntl.flock(out, fcntl.LOCK_EX)
        out.write(line)
    if lines and k == key:
        kf = f.parent / "keys" / f"{key}.json"
        if not kf.exists():
            kf.parent.mkdir(parents=True, exist_ok=True)
            kf.write_text(json.dumps({"leg": leg, "key": key, "dockey": dockey, "lines": lines}, indent=0) + "\n", encoding="utf-8")
        for d in folders(leg, "state", env):          # its own tool may have emptied the folder: the state is of these inputs, whatever the rc
            write_stamp(d, f"{leg}.state", key_of(leg, env)[3])
        if str(rc) == "0":
            for d in folders(leg, "makes", env):
                if d.is_dir():
                    write_stamp(d, leg, key)


def plan(legs: list[str], env: dict) -> list[str]:
    """The legs to run, in ORDER: those without a green line for their key, and every producer whose artefact a leg to run lacks."""
    all_rows, want = rows(env), set()
    for leg in legs:
        if not green(all_rows, leg, key_of(leg, env)[0]):
            want.add(leg)
    grew = True
    while grew:
        grew = False
        for leg in sorted(want, key=ORDER.index):
            for p in upstream(leg):
                if p not in want and stamped(p, key_of(p, env)[0], env, closure(leg)[3]):
                    want.add(p)
                    grew = True
    if "wave0" in want:
        raise KeyError_(f"wave0's artefacts are not of its current key ({'; '.join(stamped('wave0', key_of('wave0', env)[0], env))}): run drill/wave0.py first")
    return [x for x in ORDER if x in want]


def why(leg: str, env: dict) -> int:
    k, f, lines, _ = key_of(leg, env)
    print(f"leg {leg} key {k} doc-free {f}")
    for x in lines:
        print(f"  {x}")
    last = next((r for r in reversed(rows(env)) if r["leg"] == leg and r["rc"] == "0"), None)
    kf = store(env).parent / "keys" / f"{last['key']}.json" if last else None
    if last and kf and kf.is_file() and last["key"] != k:
        was = json.loads(kf.read_text(encoding="utf-8"))["lines"]
        print(f"since its last green key {last['key']} ({last['time']}):")
        for x in sorted(set(was) - set(lines)):
            print(f"  - {x}")
        for x in sorted(set(lines) - set(was)):
            print(f"  + {x}")
    return 0


def load_env(release: str, environ: dict) -> dict:
    """The legs' environment as chain.sh makes it: the site file, then drill.env, under `set -a` (the judge and parallel.sh's verdict compute keys in it)."""
    e = {**environ, "DRILL_RELEASE": release}
    e.pop("DRILL_LIBS_COMPILE", None)
    if not e.get("DRILL_SITE_ENV") or not Path(e["DRILL_SITE_ENV"]).is_file():
        raise KeyError_("DRILL_SITE_ENV names no file: the keys are computed in the legs' environment")
    r = subprocess.run(["bash", "-c", 'set -a; . "$DRILL_SITE_ENV" >&2 && . "${DRILL_ENV_FILE:-$1}" >&2 && env -0', "x", str(HERE / "drill.env")], env=e, capture_output=True)
    if r.returncode:
        raise KeyError_(f"the legs' environment does not load: {r.stderr.decode(errors='replace').strip()[-300:]}")
    return dict(x.split("=", 1) for x in r.stdout.decode(errors="replace").split("\0") if "=" in x)


#: a shell line that sets a variable: "export ...", or NAME=value at the start of a line or after ; && || {
SETS = re.compile(r"(^|[;&|{]\s*)(export\s+[A-Za-z_]|[A-Z][A-Z0-9_]*=)")


def env_of(leg: str, env: dict) -> list[str]:
    """The recipe of one leg, to run its part by hand: what it gets, and what its own files set on top (file:line, as written)."""
    out = [f"# {leg}: what it gets", *env_lines(leg, env), f"# {leg}: what it sets"]
    for f in ([] if leg_file(leg).endswith(".py") else ["drill/legs/lib.sh"]) + [leg_file(leg)]:
        out += [f"{f}:{n}: {x.strip()}" for n, x in enumerate((KIT / f).read_text(encoding="utf-8").splitlines(), 1) if not x.lstrip().startswith("#") and SETS.search(x)]
    return out


def main(a: list[str]) -> int:
    env = dict(os.environ)
    if a[:1] == ["--load"]:
        try:
            env, a = load_env(a[1], env), a[2:]
        except KeyError_ as e:
            print(f"legkeys: {e}", file=sys.stderr)
            return 3
    if not a:
        print(__doc__)
        return 2
    cmd, rest = a[0], a[1:]
    try:
        if cmd == "key":
            print(key_of(rest[0], env)[0])
        elif cmd == "keys":
            for leg in rest or LEGS:
                k, f, _, _ = key_of(leg, env)
                print(f"{leg}\t{k}\t{f}\t{','.join(upstream(leg)) or '-'}")
        elif cmd == "env":
            print("\n".join(env_of(rest[0], env)))
        elif cmd == "why":
            return why(rest[0], env)
        elif cmd == "basis":
            print(basis(rest[0], rest[1], env))
        elif cmd == "tools":
            print("\n".join(tools(env)))
        elif cmd == "plan":
            print(" ".join(plan(rest or list(LEGS), env)))
        elif cmd == "ready":
            bad = ready(rest[0], env)
            for b in bad:
                print(f"legkeys: leg {rest[0]} reads an artefact that is not of its producer's current key: {b}: run that leg first", file=sys.stderr)
            return 3 if bad else 0
        elif cmd == "begin":
            begin(rest[0], rest[1], env)
        elif cmd == "record":
            record(*rest[:6], env=env)
        elif cmd == "green":
            return 0 if green(rows(env), rest[0], rest[1]) else 1
        elif cmd == "verdict":
            all_rows, red = rows(env), 0
            for leg in rest or LEGS:
                k = key_of(leg, env)[0]
                if not green(all_rows, leg, k):
                    red = 1
                    word = "unstable (red after green on the same inputs)" if unstable(all_rows, leg, k) else "no green line for its key"
                    print(f"== RED or not run: {leg} key {k}: {word}")
            return red
        else:
            print(__doc__)
            return 2
    except KeyError_ as e:
        print(f"legkeys: {e}", file=sys.stderr)
        return 4 if cmd == "plan" else 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
