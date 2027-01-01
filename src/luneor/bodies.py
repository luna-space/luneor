# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The central bodies' constants the tools use: the Earth's as lunorbit's tests have them, the
Moon's from the field a universe names (`moon_of`)."""

import math
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Body:
    """A central body: its gravitational parameter, equatorial radius, J2 and J3 (unnormalised),
    its rotation rate [rad/s] (its atmosphere's) and its flattening."""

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
    """A spherical harmonics table of PDS's SHADR form (GL1800F's): its reference radius [km], its
    gravitational parameter [km^3/s^2], and J2 and J3 unnormalised (J_n = -sqrt(2 n + 1) C_n0, the
    table's coefficients fully normalised)."""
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
        raise ValueError(f"{path}: not a spherical harmonics table with C20 and C30")
    return radius, gm, -math.sqrt(5.0) * c[2], -math.sqrt(7.0) * c[3]


def moon_of(universe, dynamics: str) -> Body:
    """The Moon as a universe's dynamics about it has it (lunorbit's `Universe.load`, its
    gm resolved): the body's gm, and the radius, J2 and J3 of its field (the dynamics'
    SphericalHarmonics term of the Moon; without one the body's radius and no J2)."""
    moon = next((b for b in universe.bodies if b.name == "Moon"), None)
    about = next((d for d in universe.dynamics if d.name == dynamics), None)
    if moon is None or about is None:
        raise ValueError(f"no Moon or no dynamics {dynamics!r} in the universe")
    fields = [
        f for f in about.forces if type(f).__name__ == "SphericalHarmonics" and f.body == "Moon"
    ]
    if not fields:
        return Body("Moon", mu_km3_s2=float(moon.gm), radius_km=float(moon.radius), j2=0.0)
    radius, _, j2, j3 = zonals(fields[0].field)
    return Body("Moon", mu_km3_s2=float(moon.gm), radius_km=radius, j2=j2, j3=j3)
