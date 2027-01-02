# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Get the public data files of the models, and find the data directory.

The models in `models/` use these files:

- The model of the Earth, `models/full.yaml`: the ephemeris DE432s, the IERS tables, the Earth
  orientation and the gravity field EIGEN-5C.
- The model of the Moon, `models/moon.yaml`: the ephemeris DE440 with its constants, the orientation
  of the Moon and its gravity field.
- The built-in model with eclipses: the ephemeris DE432s.

DE432s comes with luneor. `luneor init` copies it to the directory `data/` of a workspace, and gets
the other files from their publishers. In a checkout of the repository, `python3
scripts/fetch_data.py` gets them.

Notes:
    - luneor uses the SHA-256 of each file to make sure that the file is correct.
    - The file with the Earth orientation, `finals2000A.all`, changes each day, so it has no fixed
      SHA-256. Its predictions end approximately one year after the date of the file.
    - If a publisher does not answer, luneor continues with the other files.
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
    """Return the directory that contains the examples `cases/`, `models/` and `data/`.

    It is the checkout of the repository, if luneor runs from one. If not, it is the directory in
    the installed package.
    """
    root = CHECKOUT.parent
    return root if (root / "pyproject.toml").is_file() else PACKAGED


#: The models' files in lunorbit's catalogue: the Earth's, the Moon's and DE432s.
FILES = tuple(f for f in public.FILES if {"earth", "moon", "de432s"} & set(f.sets))
#: How old the EOP file may be before it is fetched again.
EOP_AGE_DAYS = 7.0
#: What an error says where a model's data file is not there.
HOW_TO_FETCH = (
    "To get the data files of the models, run 'luneor init' in the workspace, or "
    "'python3 scripts/fetch_data.py' in a checkout."
)


def fetch_file(into: Path, file: public.DataFile, refresh: bool, local: Path | None) -> str:
    """Put one data file into a directory.

    Arguments:
        into: The directory.
        file: The entry of the file in the catalogue `lunorbit.data.FILES`.
        refresh: With `True`, the function gets a file without a fixed SHA-256 again.
        local: A directory that can contain the file. The function copies the file from there, if it
            is there and is correct.

    Returns:
        What the function did: `"present"`, `"fetched"`, or `"copied from"` with the directory.
    """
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
    """Copy the data files that come with luneor into a directory.

    The function does not copy a file that is already there and is correct.

    Arguments:
        into: The directory. The function makes it if it does not exist.

    Returns:
        The names of the files that the function copied.

    Raises:
        RuntimeError: The installed package does not contain the file.
    """
    source = examples() / "data"
    into.mkdir(parents=True, exist_ok=True)
    copied = public.missing(into, (), names=SHIPPED)
    for name in copied:
        if public.missing(source, (), names=(name,)):
            raise RuntimeError(
                f"{name}: this file comes with luneor, but {source} does not contain a correct "
                "copy. Install luneor again."
            )
        shutil.copyfile(source / name, into / name)
    return copied


def fetch(
    into: Path,
    refresh: bool = False,
    local: Path | None = None,
    failures: list[str] | None = None,
) -> Iterator[str]:
    """Get the data files of the models that are not in a directory.

    The function is a generator. It gets each file when you read the next line.

    Arguments:
        into: The directory. The function makes it if it does not exist.
        refresh: With `True`, the function gets the file with the Earth orientation again. With
            `False`, it gets this file again if it is more than one week old.
        local: A directory that can contain the files. The function copies a file from there, if it
            is there and is correct.
        failures: A list for the names of the files that the function did not get. The function then
            continues with the other files.

    Returns:
        One line of text for each file, with its name and what the function did.

    Raises:
        lunorbit.Error: The function did not get a file, and `failures` is `None`.

    Example:
        from pathlib import Path

        from luneor import data

        missing = []
        for line in data.fetch(Path("data"), failures=missing):
            print(line)
    """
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
    """Return the data directory.

    It is the first of these:

    - the directory in the environment variable `LUNEOR_DATA`, if the variable has a value
    - the directory `data/` in the current directory, if it exists
    - the directory `data/` of the checkout of the repository.
    """
    named = os.environ.get(ENVIRONMENT)
    if named:
        return Path(named)
    here = Path.cwd() / "data"
    return here if here.is_dir() else CHECKOUT


def use_workspace(workspace: Path) -> None:
    """Use the directory `data/` of a workspace as the data directory of this process.

    The function changes nothing if the workspace has no directory `data/`, or if the environment
    variable `LUNEOR_DATA` has a value.

    Arguments:
        workspace: The directory of the workspace.
    """
    if (workspace / "data").is_dir():
        os.environ.setdefault(ENVIRONMENT, str((workspace / "data").resolve()))
