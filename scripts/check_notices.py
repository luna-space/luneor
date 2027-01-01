# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Checks that every source file starts with the MPL-2.0 notice (after a script's first line).

python3 scripts/check_notices.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUFFIXES = {".py", ".sh", ".yaml", ".yml", ".toml"}
IDENTIFIER = "# SPDX-License-Identifier: MPL-2.0"
TERMS = "Mozilla Public License, v. 2.0"


def files() -> list[Path]:
    """The files git knows, tracked or not yet, without the ignored ones."""
    listed = subprocess.run(  # noqa: S603
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [ROOT / line for line in listed.stdout.splitlines() if Path(line).suffix in SUFFIXES]


def main() -> int:
    missing = []
    for path in files():
        if not path.is_file():
            continue
        head = path.read_text(encoding="utf-8").splitlines()[:6]
        if head and head[0].startswith("#!"):
            head = head[1:]
        if not head or head[0] != IDENTIFIER or TERMS not in " ".join(head[:3]):
            missing.append(path.relative_to(ROOT))
    for path in missing:
        print(f"{path}: no MPL-2.0 notice at its head", file=sys.stderr)
    if not missing:
        print("every source file has its notice")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
