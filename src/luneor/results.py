# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Results as files: a directory per run, written so that a result can be read again without
solving, with its provenance (the versions, the case file and its checksum, the time)."""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import lunorbit

import luneor
from luneor import machine
from luneor.cases import Document

#: The share of the machine's cores a run takes by default: the machine is left room for
#: its other work.
CORE_SHARE = 0.8


#: The environment's own number of cores for a run, in place of the share: a machine shared with
#: other runs, and the tests run side by side (tests/conftest.py).
CORES = "LUNEOR_CORES"


def cores() -> int:
    """The cores a run takes by default: what `LUNEOR_CORES` says where the environment sets it,
    else CORE_SHARE of the machine's; at least one."""
    import os

    asked = os.environ.get(CORES, "").strip()
    if asked:
        try:
            return max(1, int(asked))
        except ValueError:
            raise ValueError(f"{CORES} is {asked!r}: a whole number of cores") from None
    return max(1, int(CORE_SHARE * (os.cpu_count() or 1)))


def single_threaded_workers() -> None:
    """Worker processes started after this run numpy's linear algebra on one thread each: a pool
    of BLAS threads per worker (32 here) would take the cores the cap leaves free."""
    import os

    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = "1"


def provenance(case: Document | None = None) -> dict[str, Any]:
    """Where a result comes from: this package's and lunorbit's versions, the case file, the time,
    the machine (its cores, processor and GPUs: a solve's time is this machine's)."""
    out: dict[str, Any] = {
        "luneor": luneor.__version__,
        "lunorbit": lunorbit.__version__,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "machine": machine.describe(),
    }
    if case is not None:
        out["case"] = {"path": str(case.path), "sha256": case.sha256}
    return out


def finite(value: Any) -> Any:
    """JSON without NaN or infinities (not JSON): they are written as null."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: finite(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [finite(v) for v in value]
    return value


class Results:
    """A results directory, created if needed."""

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def path(self, name: str) -> Path:
        return self.directory / name

    def write_json(self, name: str, data: dict[str, Any]) -> Path:
        path = self.path(name)
        path.write_text(json.dumps(finite(data), indent=2, allow_nan=False) + "\n")
        return path

    def write_csv(
        self, name: str, header: Sequence[str], rows: Iterable[Sequence[float | str]]
    ) -> Path:
        path = self.path(name)
        with path.open("w", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(header)
            for row in rows:
                writer.writerow([repr(float(v)) if isinstance(v, float) else v for v in row])
        return path

    def write_text(self, name: str, text: str) -> Path:
        path = self.path(name)
        path.write_text(text)
        return path
