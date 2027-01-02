# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The constants of the central bodies.

`EARTH` contains the constants of the Earth. About the Moon, `moon_of` gets the constants from a
universe document of lunorbit.
"""

import math
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Body:
    """The constants of a central body.

    Attributes:
        name: The name.
        mu_km3_s2: The gravitational parameter [km^3/s^2].
        radius_km: The equatorial radius [km].
        j2: The J2 term of the gravity field, not normalised.
        j3: The J3 term of the gravity field, not normalised.
        rotation_rad_s: The rotation rate of the body and its atmosphere [rad/s].
        flattening: The flattening of the ellipsoid.
    """

    name: str
    mu_km3_s2: float
    radius_km: float
    j2: float
    j3: float = 0.0
    rotation_rad_s: float = 0.0
    flattening: float = 0.0


#: The Earth as lunorbit's tests have it (EIGEN-5C's GM, radius, C20 and C30; WGS 84's flattening;
#: the Earth's rotation rate of the IERS).
EARTH = Body(
    "Earth",
    mu_km3_s2=398600.4415,
    radius_km=6378.137,
    j2=1.0826359e-3,
    j3=-2.53254e-6,
    rotation_rad_s=7.292115e-5,
    flattening=1.0 / 298.257223563,
)

#: Standard gravity [km/s^2]: the exhaust velocity is g0 Isp.
G0_KM_S2 = 9.80665e-3


def zonals(path: str | Path) -> tuple[float, float, float, float]:
    """Read the first terms of a gravity field from a file in the SHADR format.

    Arguments:
        path: The path of the file.

    Returns:
        The reference radius [km], the gravitational parameter [km^3/s^2], J2 and J3. J2 and J3 are
        not normalised.

    Raises:
        ValueError: The file does not contain C20 and C30.
    """
    radius = gm = None
    c = {}
    with open(path, encoding="ascii") as f:
        for k, line in enumerate(f):
            values = [v.strip() for v in line.split(",")]
            if k == 0:
                radius, gm = float(values[0]), float(values[1])
                continue
            n, m = int(values[0]), int(values[1])
            if m == 0 and n in (2, 3):
                c[n] = float(values[2])
            if n > 3:
                break
    if radius is None or set(c) != {2, 3}:
        raise ValueError(
            f"{path}: the file is not a gravity field in the SHADR format with C20 and C30."
        )
    return radius, gm, -math.sqrt(5.0) * c[2], -math.sqrt(7.0) * c[3]


def moon_of(universe, dynamics: str) -> Body:
    """Return the constants of the Moon from a universe.

    The radius, J2 and J3 come from the gravity field of the dynamics. Without a gravity field, the
    radius is that of the body, and J2 and J3 are 0.

    Arguments:
        universe: The universe of lunorbit.
        dynamics: The name of the dynamics about the Moon.

    Raises:
        ValueError: The universe has no body with the name `Moon`, or no dynamics with this name.
    """
    moon = next((b for b in universe.bodies if b.name == "Moon"), None)
    about = next((d for d in universe.dynamics if d.name == dynamics), None)
    if moon is None or about is None:
        raise ValueError(
            "The universe has no body with the name 'Moon', or no dynamics with the name "
            f"{dynamics!r}."
        )
    fields = [
        f for f in about.forces if type(f).__name__ == "SphericalHarmonics" and f.body == "Moon"
    ]
    if not fields:
        return Body("Moon", mu_km3_s2=float(moon.gm), radius_km=float(moon.radius), j2=0.0)
    radius, _, j2, j3 = zonals(fields[0].field)
    return Body("Moon", mu_km3_s2=float(moon.gm), radius_km=radius, j2=j2, j3=j3)
