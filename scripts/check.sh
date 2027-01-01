#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# The gate: run it before committing; CI runs the same (.github/workflows/ci.yml).
#
#   bash scripts/check.sh
#
# It keeps .venv in step with pyproject.toml (rebuilt when that changes), then checks the licence
# notices, runs ruff and the tests. Needs uv. lunorbit comes from the package index uv uses; where
# LUNORBIT_WHEEL names a wheel file, that one is installed instead. LUNEOR_CORES caps the cores the
# tests' runs take together.
set -euo pipefail
cd "$(dirname "$0")/.."

step() { printf '\n\033[1m== %s\033[0m\n' "$*"; }

step "the venv (lunorbit and the package)"
wheel=${LUNORBIT_WHEEL:-}
stamp=$( (cat pyproject.toml; echo "${wheel}") | sha256sum | cut -d' ' -f1)
if [[ "$(cat .venv/stamp 2>/dev/null)" != "${stamp}" ]]; then
    rm -rf .venv
    uv venv --quiet --python 3.12 .venv
    uv pip install --quiet --python .venv/bin/python ${wheel:+"${wheel}"} -e '.[dev]'
    echo "${stamp}" > .venv/stamp
fi
.venv/bin/luneor --version

step "the licence notices"
python3 scripts/check_notices.py

step "ruff"
.venv/bin/ruff check .
.venv/bin/ruff format --check .

step "pytest"
# Side by side (pytest-xdist), a test file a worker so that a file's shared fixtures are made once:
# a worker for every four cores, eight at most; each worker's runs take their share of the cores
# (tests/conftest.py).
workers=$(.venv/bin/python -c "from luneor import results; print(max(1, min(8, results.cores() // 4)))")
.venv/bin/pytest -q -n "${workers}" --dist loadfile

step "summary"
echo "all checks passed"
