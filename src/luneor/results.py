# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Write results to a directory, with a record of their origin."""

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
    """Return the number of CPU cores that luneor uses by default.

    It is 80 % of the cores of the computer. To set a different number, use the environment variable
    `LUNEOR_CORES`.

    Raises:
        ValueError: The value of `LUNEOR_CORES` is not a whole number.
    """
    import os

    asked = os.environ.get(CORES, "").strip()
    if asked:
        try:
            return max(1, int(asked))
        except ValueError:
            raise ValueError(f"{CORES} is {asked!r}. It must be a whole number of cores.") from None
    return max(1, int(CORE_SHARE * (os.cpu_count() or 1)))


def single_threaded_workers() -> None:
    """Set the linear algebra of NumPy to one thread in the processes that start after this call.

    Without this, each process starts its own threads, and together they use more cores than
    permitted.
    """
    import os

    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = "1"


def provenance(case: Document | None = None) -> dict[str, Any]:
    """Return the record of the origin of a result.

    Arguments:
        case: The case file.

    Returns:
        A dictionary with the versions of luneor and lunorbit, the time, the computer, and the path
        and the SHA-256 of the case file.
    """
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
    """Return the data with `None` in place of NaN and infinity, which JSON does not permit."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: finite(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [finite(v) for v in value]
    return value


class Results:
    """A directory for results. The object makes the directory if it does not exist.

    Arguments:
        directory: The path of the directory.

    Attributes:
        directory: The path of the directory.
    """

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def path(self, name: str) -> Path:
        """Return the path of a file in the directory."""
        return self.directory / name

    def write_json(self, name: str, data: dict[str, Any]) -> Path:
        """Write a dictionary as a JSON file, and return its path. NaN and infinity become
        `null`.
        """
        path = self.path(name)
        path.write_text(json.dumps(finite(data), indent=2, allow_nan=False) + "\n")
        return path

    def write_csv(
        self, name: str, header: Sequence[str], rows: Iterable[Sequence[float | str]]
    ) -> Path:
        """Write rows as a CSV file, and return its path.

        Arguments:
            name: The name of the file.
            header: The names of the columns.
            rows: The rows.
        """
        path = self.path(name)
        with path.open("w", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(header)
            for row in rows:
                writer.writerow([repr(float(v)) if isinstance(v, float) else v for v in row])
        return path

    def write_text(self, name: str, text: str) -> Path:
        """Write a text file, and return its path."""
        path = self.path(name)
        path.write_text(text)
        return path
