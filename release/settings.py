# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Where the release commands find their inputs: command-line arguments first, then environment DRISHTI_RELEASE_<NAME>, then the settings file
(--settings FILE, default release.ini beside this file when it exists; see release.example.ini). No path of any machine is written in the code."""
from __future__ import annotations

import configparser
import os
import sys
from dataclasses import dataclass, fields
from pathlib import Path

HERE = Path(__file__).resolve().parent
INDEX = HERE.parent                      # the index repository holding this folder


class ReleaseError(Exception):
    """A release step cannot go on: the message says what to read or fix."""


@dataclass
class Settings:
    sources: str = ""            # folder with one clone per repository (the release's inputs; its origin remotes are the truth)
    work: str = ""               # folder for everything a run writes (outputs, logs, the clean room)
    index: str = str(INDEX)      # the index repository checkout whose drill/ and tools are used
    python: str = sys.executable  # the test interpreter (DRISHTI_PYTHON of the drill scripts)
    java_home: str = os.environ.get("JAVA_HOME", "")
    tmp: str = ""                # TMPDIR of the runs (default: <work>/tmp)
    m2_seed: str = ""            # a Maven folder with THIRD-PARTY files only (the clean room copies it without com/ash: no jar of ours is in it)
    py313: str = ""              # a plain Python 3.13 for the clean room
    journal: str = ""            # one line per run is appended here (default: <work>/release-journal.log)
    heavy: str = ""              # optional wrapper that limits heavy jobs: the clean room runs as '<heavy> python ...'
    organisation: str = "drishti-platform"
    assets_expected: int = 11    # release assets of a published index release

    def need(self, *names: str) -> None:
        miss = [n for n in names if not getattr(self, n)]
        if miss:
            raise ReleaseError("not set (argument, DRISHTI_RELEASE_<NAME> or the settings file): " + ", ".join(miss))

    @property
    def work_dir(self) -> Path:
        self.need("work")
        return Path(self.work).expanduser()

    @property
    def journal_file(self) -> Path:
        return Path(self.journal).expanduser() if self.journal else self.work_dir / "release-journal.log"

    @property
    def tmp_dir(self) -> Path:
        return Path(self.tmp).expanduser() if self.tmp else self.work_dir / "tmp"


def load(path: str | None = None, overrides: dict | None = None, env: dict | None = None) -> Settings:
    env = os.environ if env is None else env
    s = Settings()
    f = Path(path) if path else HERE / "release.ini"
    if path and not f.is_file():
        raise ReleaseError(f"settings file {f} does not exist")
    if f.is_file():
        cp = configparser.ConfigParser()
        cp.read(f, encoding="utf-8")
        for k, v in cp["release"].items() if cp.has_section("release") else []:
            if k in {x.name for x in fields(s)}:
                setattr(s, k, type(getattr(s, k))(v))
    for x in fields(s):
        v = env.get("DRISHTI_RELEASE_" + x.name.upper())
        if v:
            setattr(s, x.name, type(getattr(s, x.name))(v))
    for k, v in (overrides or {}).items():
        if v not in (None, ""):
            setattr(s, k, type(getattr(s, k))(v))
    return s
