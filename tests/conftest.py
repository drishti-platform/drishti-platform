# Copyright (c) 2026 Ashutosh Sinha. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""Every test of the kit runs in an environment of its own: the caller's drill and Drishti settings (DRILL_*, DRISHTI_* but the test
interpreter DRISHTI_PYTHON, APP_TEST_*) are taken away before each test, so a test sets what its small drill needs and a shell that has
sourced a site file, a lane's or an integration clone's settings gives the same answers as a clean one."""
from __future__ import annotations

import os

import pytest

KEEP = {"DRISHTI_PYTHON"}
PREFIXES = ("DRILL_", "DRISHTI_", "APP_TEST_")


@pytest.fixture(autouse=True)
def _no_caller_drill_settings(monkeypatch):
    for name in list(os.environ):
        if name.startswith(PREFIXES) and name not in KEEP:
            monkeypatch.delenv(name, raising=False)
