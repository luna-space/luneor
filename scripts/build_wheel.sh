#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# The wheel: dist/luneor-<version>-py3-none-any.whl with the example workspace (the commit's cases/,
# models/ and data/) inside, checked in a fresh venv away from the repository: a workspace made
# without a download, its cases read, the example case designed and flown.
#
#   bash scripts/build_wheel.sh
#
# Needs uv. lunorbit as in scripts/check.sh (the index's, or the wheel LUNORBIT_WHEEL names).
set -euo pipefail
cd "$(dirname "$0")/.."
root=$(pwd)

rm -rf src/luneor/workspace build dist
mkdir -p src/luneor/workspace/cases src/luneor/workspace/models src/luneor/workspace/data
git ls-files -z cases models data | while IFS= read -r -d '' file; do
    cp "${file}" "src/luneor/workspace/${file}"
done
uv build --quiet --wheel --out-dir dist
rm -rf src/luneor/workspace build
wheel=$(ls dist/luneor-*.whl)

fresh=$(mktemp -d)
trap 'rm -rf "${fresh}"' EXIT
uv venv --quiet --python 3.12 "${fresh}/venv"
uv pip install --quiet --python "${fresh}/venv/bin/python" ${LUNORBIT_WHEEL:+"${LUNORBIT_WHEEL}"} "${root}/${wheel}"
cd "${fresh}"
venv/bin/luneor --version
venv/bin/luneor init work --no-data
venv/bin/luneor check work/cases/gto-geo.yaml work/cases/gto-geo-sweep.yaml work/cases/gto-geo-budget.yaml
venv/bin/luneor design work/cases/gto-geo.yaml -q -o work/results/gto-geo
test -s work/results/gto-geo/report.html
test -s work/results/gto-geo/flight.csv
echo "the wheel: ${wheel}"
