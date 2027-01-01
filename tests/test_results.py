# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Results as files, with their provenance."""

import csv
import json

import lunorbit
import numpy as np

from luneor import cases
from luneor.results import Results, provenance


def test_results_directory(tmp_path):
    case = tmp_path / "case.yaml"
    case.write_text("kind: design\n")
    doc = cases.load(case)
    out = Results(tmp_path / "out")
    out.write_json("result.json", {"provenance": provenance(doc), "x": float("nan"), "y": [1.5]})
    out.write_csv("table.csv", ["t", "a"], [(0.0, 7000.1), (1.0, 7000.2)])
    data = json.loads((tmp_path / "out" / "result.json").read_text())
    assert data["x"] is None
    assert data["provenance"]["lunorbit"] == lunorbit.__version__
    assert data["provenance"]["case"]["sha256"] == doc.sha256
    rows = list(csv.reader((tmp_path / "out" / "table.csv").open()))
    assert rows == [["t", "a"], ["0.0", "7000.1"], ["1.0", "7000.2"]]


def test_numpy_floats_written_plain(tmp_path):
    # NumPy 2's np.float64 is a float whose repr is "np.float64(...)": written as the number.
    out = Results(tmp_path)
    out.write_csv("table.csv", ["m"], [(np.float64(32.25),), (np.float64(1e-17),)])
    rows = list(csv.reader((tmp_path / "table.csv").open()))
    assert rows == [["m"], ["32.25"], ["1e-17"]]
