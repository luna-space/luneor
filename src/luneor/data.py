# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The public data of the models: DE432s, the IERS tables, the Earth's orientation and EIGEN-5C of
the Earth's full model (models/full.yaml) and of the built-in model's shadow; DE440 with its
constants, the Moon's orientation and its gravity field of the Moon's (models/moon.yaml). Found in
a workspace's data/ directory.

DE432s, which the example case's flight needs (the Sun, for the Earth's shadow), comes with the
package and the repository (SHIPPED; THIRD_PARTY_NOTICES.md has its terms): `luneor init` copies it.
The others are fetched from their publishers (`luneor init`, or scripts/fetch_data.py in a
checkout) by lunorbit's catalogue (lunorbit.data: where each is published, its second address where
there is one, its SHA-256); a file that is not to be had is left out and the rest are still fetched.

The fixed files are checked by their SHA-256. The IERS EOP file (finals2000A.all) changes daily and
has no fixed hash; its predictions reach about a year ahead.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path

from lunorbit import data as public

#: The environment variable naming the data directory (a workspace's data/), set by the command
#: line from the case's workspace where it is not set already.
ENVIRONMENT = "LUNEOR_DATA"
#: A checkout's data/ (scripts/fetch_data.py), where the package is installed from one.
CHECKOUT = Path(__file__).resolve().parents[2] / "data"

#: The example cases/, models/ and data/ of an installed package: scripts/build_wheel.sh copies
#: the repository's there.
PACKAGED = Path(__file__).resolve().parent / "workspace"

#: The data files that come with the package and the repository (data/): what the example case
#: needs. Each is one of FILES, as its publisher distributes it.
SHIPPED = ("de432s.bsp",)


def examples() -> Path:
    """The folder of the example cases/, models/ and data/: a checkout's own (its package may hold
    copies from a wheel's build), or the installed package's."""
    root = CHECKOUT.parent
    return root if (root / "pyproject.toml").is_file() else PACKAGED


#: The models' files in lunorbit's catalogue: the Earth's, the Moon's and DE432s.
FILES = tuple(f for f in public.FILES if {"earth", "moon", "de432s"} & set(f.sets))
#: How old the EOP file may be before it is fetched again.
EOP_AGE_DAYS = 7.0


def fetch_file(into: Path, file: public.DataFile, refresh: bool, local: Path | None) -> str:
    """Puts one file into the directory `into` and says how: "present", "fetched", or "copied from"
    the directory `local` where a fixed file is there."""
    only = (file.name,)
    there = local is not None and not public.missing(local, (), names=only)
    if file.sha256 is not None and there and public.missing(into, (), names=only):
        shutil.copyfile(local / file.name, into / file.name)
        return f"copied from {local}"
    heard: list[str] = []
    max_age = -1.0 if refresh else EOP_AGE_DAYS * 86400.0
    public.fetch(
        into, (), names=only, max_age=max_age, progress=lambda _, state: heard.append(state)
    )
    return heard[-1]


def copy_shipped(into: Path) -> list[str]:
    """Copies the data files that come with the package (SHIPPED) into the directory `into`, made
    where it is not there; a file already there with its SHA-256 is kept. The names copied."""
    source = examples() / "data"
    into.mkdir(parents=True, exist_ok=True)
    copied = public.missing(into, (), names=SHIPPED)
    for name in copied:
        if public.missing(source, (), names=(name,)):
            raise RuntimeError(f"{name}: the package's copy is not in {source}")
        shutil.copyfile(source / name, into / name)
    return copied


def fetch(
    into: Path,
    refresh: bool = False,
    local: Path | None = None,
    failures: list[str] | None = None,
) -> Iterator[str]:
    """Fetches what is missing into the directory `into` (made where it is not there), a line of
    report a file: the fixed files from `local` (a directory that may hold them) or from their
    publishers, the EOP file when a week old or on `refresh`. With a list `failures`, a file that
    cannot be fetched is named in it and the others are still fetched; without one the first
    failure is raised."""
    into.mkdir(parents=True, exist_ok=True)
    for file in FILES:
        try:
            yield f"{file.name}: {fetch_file(into, file, refresh, local)}"
        except (OSError, RuntimeError) as e:
            if failures is None:
                raise
            failures.append(file.name)
            yield str(e) if str(e).startswith(file.name) else f"{file.name}: not fetched: {e}"


def directory() -> Path:
    """The data directory: the environment's (LUNEOR_DATA), else data/ under the current
    directory where that is one (a workspace), else a checkout's."""
    named = os.environ.get(ENVIRONMENT)
    if named:
        return Path(named)
    here = Path.cwd() / "data"
    return here if here.is_dir() else CHECKOUT


def use_workspace(workspace: Path) -> None:
    """Names the workspace's data/ as the data directory for this process, where it is there and
    the environment names none."""
    if (workspace / "data").is_dir():
        os.environ.setdefault(ENVIRONMENT, str((workspace / "data").resolve()))
