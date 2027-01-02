#!/usr/bin/env bash
# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
# The nightly sample part, no part of a release: Banking with its three Python risk samples. It runs Banking's sample parts (the tests marked sample, and the
# exposure integration tests with the SA-CCR sample packed, asserting its quick answers) against a framework that is already built.
#   DRILL_APP1_HOME (a Banking checkout with drishti-modules beside it)  DRILL_FW_HOME_APP1  DRILL_APP1_M2  DRILL_APP1_STATE  DRILL_RUPAKA_HOME  DRILL_RUPAKA_M2
#   DRISHTI_MODULES_HOME  DRISHTI_PYTHON
set -eu
: "${DRILL_APP1_HOME:?}" "${DRILL_FW_HOME_APP1:?}" "${DRILL_APP1_M2:?}" "${DRILL_APP1_STATE:?}" "${DRILL_RUPAKA_HOME:?}" "${DRILL_RUPAKA_M2:?}" "${DRISHTI_MODULES_HOME:?}" "${DRISHTI_PYTHON:?}"
unset PYTEST_ADDOPTS MAVEN_ARGS     # the release leg's switches; here the samples are in
export DRISHTI_RUPAKA_HOME=$DRILL_RUPAKA_HOME DRISHTI_FRAMEWORK=$DRILL_FW_HOME_APP1 DRISHTI_HOME=$DRILL_FW_HOME_APP1 DRISHTI_LOCAL_MAVEN_REPO=$DRILL_APP1_M2
export DRISHTI_APP_HOME=$DRILL_APP1_STATE/samples/app DRISHTI_ENVS=$DRILL_APP1_STATE/samples/envs APP_TEST_APP_HOME=$DRILL_APP1_STATE/samples/app
mkdir -p "$DRISHTI_APP_HOME" "$DRISHTI_ENVS" "$DRILL_APP1_STATE/samples/out"
cd "$DRILL_APP1_HOME"
exec "$DRISHTI_PYTHON" tools/drill.py --framework "$DRILL_FW_HOME_APP1" --maven-repo "$DRILL_APP1_M2" --tail "$DRILL_RUPAKA_M2" --out "$DRILL_APP1_STATE/samples/out" \
  --parts preflight,build,pack,install,sample,sample-it
