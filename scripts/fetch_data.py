# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Fetches the public data of the models (models/) into data/ (not in git, but for DE432s, which
the example case needs and the repository has).

    python3 scripts/fetch_data.py                  # what is missing; the EOP file when a week old
    python3 scripts/fetch_data.py --refresh        # the EOP file again
    python3 scripts/fetch_data.py --local DIR      # the fixed files from a directory that has them

The fixed files are checked by their SHA-256: a copy in the directory named with --local is used
first, else the file is downloaded from its publisher; a publisher that does not answer leaves its
files out, and the others are still fetched. The IERS EOP file (finals2000A.all) changes daily and
has no fixed hash; its predictions reach about a year ahead.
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
        sys.exit("error: lunorbit is not installed; `bash scripts/check.sh` makes .venv with it")
    os.execv(python, [str(python), *sys.argv])  # noqa: S606
sys.path.insert(0, str(ROOT / "src"))

from luneor import data  # noqa: E402

DATA = ROOT / "data"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--refresh", action="store_true", help="download the EOP file again")
    p.add_argument("--local", type=Path, help="a directory that may hold the fixed files")
    args = p.parse_args(argv)
    missing: list[str] = []
    for line in data.fetch(DATA, args.refresh, args.local, failures=missing):
        print(line)
    if missing:
        print(f"error: not fetched: {', '.join(missing)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
