# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Get the public data files of the models into the folder `data/`.

Example:
    python3 scripts/fetch_data.py                  # get the files that are not in data/
    python3 scripts/fetch_data.py --refresh        # also get the latest Earth orientation file
    python3 scripts/fetch_data.py --local DIR      # copy the files that are in DIR

Git does not contain these files. The exception is `de432s.bsp`, which the example case needs.

The script downloads each file from its publisher, and examines its SHA-256. If a publisher does not
answer, the script continues with the other files. At the end, it shows the names of the files that
it did not get.

The file `finals2000A.all` contains the Earth orientation of the IERS. The IERS changes it each day,
so it has no fixed SHA-256. The script downloads it again if it is more than one week old. Its
predictions end approximately one year after the date of the file.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
if importlib.util.find_spec("lunorbit") is None:
    # A Python without lunorbit (the system's): the checkout's own, which the gate makes.
    python = VENV / "bin" / "python"
    if Path(sys.prefix) == VENV or not python.is_file():
        sys.exit(
            "error: this Python does not have lunorbit. Run `bash scripts/check.sh` to make .venv "
            "with lunorbit."
        )
    os.execv(python, [str(python), *sys.argv])  # noqa: S606
sys.path.insert(0, str(ROOT / "src"))

from luneor import data  # noqa: E402

DATA = ROOT / "data"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--refresh", action="store_true", help="download the Earth orientation file again"
    )
    p.add_argument(
        "--local",
        type=Path,
        help="copy the files from this directory, if they are there and are correct",
    )
    args = p.parse_args(argv)
    missing: list[str] = []
    for line in data.fetch(DATA, args.refresh, args.local, failures=missing):
        print(line)
    if missing:
        print(
            f"error: the script did not get these files: {', '.join(missing)}. Run the script "
            "again to get them.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
