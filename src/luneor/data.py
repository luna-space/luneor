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
checkout); a publisher that does not answer leaves its files out and the rest are still fetched.

The fixed files are checked by their SHA-256. The IERS EOP file (finals2000A.all) changes daily and
has no fixed hash; its predictions reach about a year ahead.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

#: The environment variable naming the data directory (a workspace's data/), set by the command
#: line from the case's workspace where it is not set already.
ENVIRONMENT = "LUNEOR_DATA"
#: A checkout's data/ (scripts/fetch_data.py), where the package is installed from one.
CHECKOUT = Path(__file__).resolve().parents[2] / "data"

#: The example cases/, models/ and data/ of an installed package: scripts/build_wheel.sh copies
#: the repository's there.
PACKAGED = Path(__file__).resolve().parent / "workspace"

#: The data files that come with the package and the repository (data/): what the example case
#: needs. Each is one of FIXED, as its publisher distributes it.
SHIPPED = ("de432s.bsp",)


def examples() -> Path:
    """The folder of the example cases/, models/ and data/: a checkout's own (its package may hold
    copies from a wheel's build), or the installed package's."""
    root = CHECKOUT.parent
    return root if (root / "pyproject.toml").is_file() else PACKAGED


NAIF = "https://naif.jpl.nasa.gov/pub/naif/generic_kernels"

#: name, URL, SHA-256.
FIXED = [
    (
        "de432s.bsp",
        "https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/de432s.bsp",
        "363f32e14f5255359ac32c4d38080cf28ab55564a5e16696a75f63394b666e9b",
    ),
    (
        "tab5.2a.txt",
        "https://iers-conventions.obspm.fr/content/chapter5/additional_info/tab5.2a.txt",
        "19549252df9eb77c8237dbf5b749de82b7fd7713a8b60b35371538cd36b6aa1d",
    ),
    (
        "tab5.2b.txt",
        "https://iers-conventions.obspm.fr/content/chapter5/additional_info/tab5.2b.txt",
        "1f17a3a6ad0b468705b3323bfe72d0320ce996798ec7cba0cdde4405d88f14d9",
    ),
    (
        "tab5.2d.txt",
        "https://iers-conventions.obspm.fr/content/chapter5/additional_info/tab5.2d.txt",
        "fe94c83e1ef6f92b15b3f007779ae70c0984c06ee45d5511b4c821ee9a0ecded",
    ),
    (
        "EIGEN-5C.gfc",
        "https://icgem.gfz.de/getmodel/gfc/"
        "fc51e0803271a9355bd55be4eea2790049c50a2e0a96a2077503da1df7db3bd0/EIGEN-5C.gfc",
        "a32fb2d9a87500543f67b7965218e6e834f21b7e12c26875f57d909fa3861659",
    ),
    (
        "de440s.bsp",
        f"{NAIF}/spk/planets/de440s.bsp",
        "c1c7feeab882263fc493a9d5a5b2ddd71b54826cdf65d8d17a76126b260a49f2",
    ),
    (
        "gm_de440.tpc",
        f"{NAIF}/pck/gm_de440.tpc",
        "924ddf4fb9ead9fe8a1aa55780bcabde40b09d00065d58226e24b68d8092f140",
    ),
    (
        "pck00011.tpc",
        f"{NAIF}/pck/pck00011.tpc",
        "3dff7b1dbeceaa01f25467767d3fa25816051c85d162d1edf04acb310ee28bb1",
    ),
    (
        "moon_pa_de440_200625.bpc",
        f"{NAIF}/pck/moon_pa_de440_200625.bpc",
        "60cd55aa401ea2ea97360636f567554bfe4e37bb829f901b4460a455dfaf783f",
    ),
    (
        "moon_de440_250416.tf",
        f"{NAIF}/fk/satellites/moon_de440_250416.tf",
        "a47c71e9c9f33796bdafb2c9d69a7ee447b6016ecad80f71cd6f3e479f9cf768",
    ),
    (
        "gl1800f_200_sha.tab",
        "https://pds-geosciences.wustl.edu/grail/grail-l-lgrs-5-rdr-v1/grail_1001/shadr/"
        "jggrx_1800f_sha.tab",
        "ff8fc2dd17ed2863862dda21b17542b399e8bb1af7ae0abaccfbb7ed45edefdb",
    ),
]
#: The files that are the first bytes of their URL's: GL1800F to degree 200 of its 1800 (the table's
#: records are in the order of the degrees; the whole of it is 198 MB).
FIRST_BYTES = {"gl1800f_200_sha.tab": 2476844}
EOP = ("finals2000A.all", "https://datacenter.iers.org/data/9/finals2000A.all")
EOP_AGE_DAYS = 7.0


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, target: Path, first: int | None = None) -> None:
    """Downloads into a temporary file beside the target, then renames it: the whole file, or its
    `first` bytes alone."""
    if not url.startswith("https://"):
        raise RuntimeError(f"{url}: https only")
    part = target.with_suffix(target.suffix + ".part")
    # The URLs are this file's constants, https only (checked above).
    headers = {"User-Agent": "python-urllib"}
    if first is not None:
        headers["Range"] = f"bytes=0-{first - 1}"
    request = urllib.request.Request(url, headers=headers)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=30) as response, part.open("wb") as out:  # noqa: S310
            if first is None:
                shutil.copyfileobj(response, out)
            else:
                out.write(response.read(first))  # a server may ignore the range
    except OSError:
        part.unlink(missing_ok=True)
        raise
    part.replace(target)


def fetch_fixed(into: Path, name: str, url: str, expected: str, local: Path | None = None) -> str:
    target = into / name
    if target.is_file() and sha256(target) == expected:
        return "present"
    if local is not None and (local / name).is_file() and sha256(local / name) == expected:
        shutil.copyfile(local / name, target)
        return f"copied from {local}"
    download(url, target, FIRST_BYTES.get(name))
    if sha256(target) != expected:
        target.unlink()
        raise RuntimeError(f"{name}: the download's SHA-256 is not {expected}")
    return f"downloaded from {url}"


def fetch_eop(into: Path, refresh: bool) -> str:
    name, url = EOP
    target = into / name
    if target.is_file() and not refresh:
        age = (time.time() - target.stat().st_mtime) / 86400.0
        if age < EOP_AGE_DAYS:
            return f"present ({age:.1f} days old)"
    download(url, target)
    return f"downloaded from {url}"


def copy_shipped(into: Path) -> list[str]:
    """Copies the data files that come with the package (SHIPPED) into the directory `into`, made
    where it is not there; a file already there with its SHA-256 is kept. The names copied."""
    source = examples() / "data"
    expected = {name: digest for name, _, digest in FIXED}
    into.mkdir(parents=True, exist_ok=True)
    copied = []
    for name in SHIPPED:
        target = into / name
        if target.is_file() and sha256(target) == expected[name]:
            continue
        if not (source / name).is_file() or sha256(source / name) != expected[name]:
            raise RuntimeError(f"{name}: the package's copy is not in {source}")
        shutil.copyfile(source / name, target)
        copied.append(name)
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
    for name, url, expected in FIXED:
        try:
            yield f"{name}: {fetch_fixed(into, name, url, expected, local)}"
        except (OSError, RuntimeError) as e:
            if failures is None:
                raise
            failures.append(name)
            yield f"{name}: not fetched ({e})"
    try:
        yield f"{EOP[0]}: {fetch_eop(into, refresh)}"
    except (OSError, RuntimeError) as e:
        if failures is None:
            raise
        failures.append(EOP[0])
        yield f"{EOP[0]}: not fetched ({e})"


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
