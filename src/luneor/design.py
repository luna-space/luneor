# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Design a low-thrust transfer with many revolutions between two orbits.

The design uses averaged dynamics: the state is the mean orbit and the mass, and the forces are
averages over each revolution. lunorbit changes the design into an optimisation problem with
collocation. The solver LUNOPT, which is a part of lunorbit, solves this problem.

The result is the transfer and its thrust law. The thrust law gives the direction of the thrust at
each point of each revolution. It comes from five costates, which are known at a small number of
nodes in time. The start and the target can be circular or eccentric orbits.

Example:
    from luneor import design

    case = design.Case(
        start=design.Orbit.from_altitudes(
            250, 35786, inclination_deg=6, argument_of_perigee_deg=178
        ),
        target=design.Target(a_km=42164.137, inclination_deg=0.0),
        spacecraft=design.Spacecraft(mass_kg=1000, thrust_mn=300, isp_s=1600),
    )
    transfer = design.fastest(case)
    print(transfer.summary())
    transfer.write("results/gto-geo")

Notes:
    - All orbits are in mean elements.
    - In Python, the name of a value contains its unit: `a_km`, `thrust_mn`. In a case file, the
      value has its unit: `thrust: 300 mN`.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

import lunorbit
import numpy as np
from lunorbit import config
from lunorbit.universe import Universe

from luneor import attitude as attitude_
from luneor import cases, machine, tables
from luneor.bodies import EARTH, G0_KM_S2, Body
from luneor.results import Results, provenance

if TYPE_CHECKING:
    from collections.abc import Callable

    from luneor.flown import Flown
    from luneor.resolved import Resolved

KIND = tables.DESIGN


class DesignError(RuntimeError):
    """luneor cannot do the design, or a calculation that starts from it. The message gives the
    reason.
    """


def _from_altitudes(perigee_km: float, apogee_km: float, body: Body) -> tuple[float, float]:
    """The semi-major axis and the eccentricity of an orbit's perigee and apogee altitudes."""
    if not 0.0 < perigee_km <= apogee_km:
        raise ValueError(
            f"The perigee altitude is {perigee_km} km and the apogee altitude is {apogee_km} km. "
            "The perigee altitude must be more than 0 km and not more than the apogee altitude."
        )
    rp, ra = body.radius_km + perigee_km, body.radius_km + apogee_km
    return 0.5 * (rp + ra), (ra - rp) / (ra + rp)


@dataclass(frozen=True)
class Orbit:
    """The mean elements of an orbit.

    Attributes:
        a_km: The semi-major axis [km].
        e: The eccentricity.
        inclination_deg: The inclination [deg].
        node_deg: The right ascension of the ascending node [deg]. For a start orbit, `None` makes
            it a free value, and the design finds it.
        argument_of_perigee_deg: The argument of perigee [deg].
    """

    a_km: float
    e: float = 0.0
    inclination_deg: float = 0.0
    node_deg: float | None = 0.0
    argument_of_perigee_deg: float = 0.0

    @classmethod
    def circular(
        cls, altitude_km: float, inclination_deg: float, node_deg: float = 0.0, body: Body = EARTH
    ) -> Orbit:
        """Return a circular orbit at an altitude.

        Arguments:
            altitude_km: The altitude above the equatorial radius of the body [km].
            inclination_deg: The inclination [deg].
            node_deg: The right ascension of the ascending node [deg].
            body: The central body. The default is the Earth.
        """
        return cls(body.radius_km + altitude_km, 0.0, inclination_deg, node_deg)

    @classmethod
    def from_altitudes(
        cls,
        perigee_altitude_km: float,
        apogee_altitude_km: float,
        inclination_deg: float,
        node_deg: float = 0.0,
        argument_of_perigee_deg: float = 0.0,
        body: Body = EARTH,
    ) -> Orbit:
        """Return an orbit from the altitudes of its perigee and its apogee.

        Arguments:
            perigee_altitude_km: The altitude of the perigee above the equatorial radius of the body
                [km].
            apogee_altitude_km: The altitude of the apogee above the equatorial radius of the body
                [km].
            inclination_deg: The inclination [deg].
            node_deg: The right ascension of the ascending node [deg].
            argument_of_perigee_deg: The argument of perigee [deg].
            body: The central body. The default is the Earth.

        Raises:
            ValueError: The perigee altitude is not positive, or it is more than the apogee
                altitude.

        Example:
            gto = design.Orbit.from_altitudes(250, 35786, inclination_deg=6)
        """
        a, e = _from_altitudes(perigee_altitude_km, apogee_altitude_km, body)
        return cls(a, e, inclination_deg, node_deg, argument_of_perigee_deg)

    def altitudes_km(self, body: Body = EARTH) -> tuple[float, float]:
        """Return the altitudes of the perigee and of the apogee above the equatorial radius
        [km].
        """
        return self.a_km * (1 - self.e) - body.radius_km, self.a_km * (1 + self.e) - body.radius_km


@dataclass(frozen=True)
class Range:
    """The permitted range of one element.

    Attributes:
        minimum: The minimum. `None` sets no minimum.
        maximum: The maximum. `None` sets no maximum.
    """

    minimum: float | None = None
    maximum: float | None = None

    def clamp(self, value: float) -> float:
        """Return the value in the range that is nearest to `value`."""
        if self.minimum is not None:
            value = max(value, self.minimum)
        if self.maximum is not None:
            value = min(value, self.maximum)
        return value


@dataclass(frozen=True)
class PathConstraints:
    """The limits on the mean orbit during the full transfer.

    Each limit is a `Range`. The default `None` sets no limit.

    Attributes:
        perigee_altitude_km: The altitude of the perigee [km].
        apogee_altitude_km: The altitude of the apogee [km].
        semi_major_axis_km: The semi-major axis [km].
        eccentricity: The eccentricity.
        inclination_deg: The inclination [deg].

    Notes:
        - The limits apply to the mean elements. The osculating perigee can be lower than the mean
          perigee, because of the short-period terms. In a low orbit, the difference is some
          kilometres. Add this margin to your limit.
        - The constraints apply at each point of the collocation mesh. If the transfer violates a
          limit between the points, luneor refines the mesh. The mesh tolerances of `Settings` are
          the permitted violation.
        - `Transfer.path_excursions` gives the largest violation between the points.
    """

    perigee_altitude_km: Range | None = None
    apogee_altitude_km: Range | None = None
    semi_major_axis_km: Range | None = None
    eccentricity: Range | None = None
    inclination_deg: Range | None = None

    # The case file's key, the attribute, lunorbit's function: in the file's order.
    KEYS = (
        ("perigee_altitude", "perigee_altitude_km", "perigee_radius"),
        ("apogee_altitude", "apogee_altitude_km", "apogee_radius"),
        ("semi_major_axis", "semi_major_axis_km", "semi_major_axis"),
        ("eccentricity", "eccentricity", "eccentricity"),
        ("inclination", "inclination_deg", "inclination"),
    )

    def bounded(self) -> tuple[tuple[str, Range], ...]:
        """Return the limits that are set, as pairs of the key in the case file and the range."""
        out = []
        for key, attribute, _ in self.KEYS:
            r = getattr(self, attribute)
            if r is not None:
                out.append((key, r))
        return tuple(out)


@dataclass(frozen=True)
class Target:
    """The orbit at the end of the transfer, in mean elements.

    You can give the semi-major axis, the eccentricity and the inclination as a value or as a range.
    For a range, set the value to `None` and give the `Range`. If you set the value to `None` and
    give no range, the element is free, and the design finds it.

    Attributes:
        a_km: The semi-major axis [km].
        inclination_deg: The inclination [deg].
        e: The eccentricity. The default is 0.
        argument_of_perigee_deg: The argument of perigee at the arrival [deg]. The default `None`
            makes it free.
        node_deg: The right ascension of the ascending node at the start of the transfer [deg]. The
            default `None` makes it free.
        tolerance_a_m: The tolerance of the semi-major axis [m].
        tolerance_e: The tolerance of the eccentricity.
        tolerance_inclination_deg: The tolerance of the inclination [deg]. The default is 1e-6 rad.
        drift: How the plane of the target moves. With `"j2"`, `node_deg` changes during the
            transfer at the J2 rate of the target orbit. With `"none"`, the plane does not move.
        a_range_km: The range of the semi-major axis [km].
        e_range: The range of the eccentricity.
        inclination_range_deg: The range of the inclination [deg].

    Raises:
        ValueError: `drift` is not `"j2"` or `"none"`.

    Notes:
        - The position of the spacecraft along the target orbit is always free.
        - An equatorial target has no ascending node. Its argument of perigee is the longitude of
          perigee.
        - The plane moves only if the forces of the case include J2.
    """

    a_km: float | None
    inclination_deg: float | None
    e: float | None = 0.0
    argument_of_perigee_deg: float | None = None
    node_deg: float | None = None
    tolerance_a_m: float = 1.0
    tolerance_e: float = 1e-6
    tolerance_inclination_deg: float = math.degrees(1e-6)
    drift: str = "j2"
    a_range_km: Range | None = None
    e_range: Range | None = None
    inclination_range_deg: Range | None = None

    def aimed(self, start: Orbit) -> tuple[float, float, float]:
        """Return the elements of the target for the estimates before the design.

        If an element is free, the function uses the value of the start orbit. If it has a range,
        the function uses the value in the range that is nearest to the start orbit.

        Arguments:
            start: The start orbit.

        Returns:
            The semi-major axis [km], the eccentricity and the inclination [deg].
        """

        def one(value: float | None, span: Range | None, own: float) -> float:
            if value is not None:
                return value
            return own if span is None else span.clamp(own)

        return (
            one(self.a_km, self.a_range_km, start.a_km),
            one(self.e, self.e_range, start.e),
            one(self.inclination_deg, self.inclination_range_deg, start.inclination_deg),
        )

    def __post_init__(self) -> None:
        if self.drift not in ("j2", "none"):
            raise ValueError(f"drift is '{self.drift}'. It must be 'j2' or 'none'.")

    @classmethod
    def circular(
        cls,
        altitude_km: float,
        inclination_deg: float,
        node_deg: float | None = None,
        body: Body = EARTH,
    ) -> Target:
        """Return a circular target at an altitude.

        Arguments:
            altitude_km: The altitude above the equatorial radius of the body [km].
            inclination_deg: The inclination [deg].
            node_deg: The right ascension of the ascending node at the start of the transfer [deg].
                The default `None` makes it free.
            body: The central body. The default is the Earth.
        """
        return cls(body.radius_km + altitude_km, inclination_deg, node_deg=node_deg)

    @classmethod
    def from_altitudes(
        cls,
        perigee_altitude_km: float,
        apogee_altitude_km: float,
        inclination_deg: float,
        argument_of_perigee_deg: float | None = None,
        node_deg: float | None = None,
        body: Body = EARTH,
    ) -> Target:
        """Return a target from the altitudes of its perigee and its apogee.

        Arguments:
            perigee_altitude_km: The altitude of the perigee above the equatorial radius of the body
                [km].
            apogee_altitude_km: The altitude of the apogee above the equatorial radius of the body
                [km].
            inclination_deg: The inclination [deg].
            argument_of_perigee_deg: The argument of perigee at the arrival [deg]. The default
                `None` makes it free.
            node_deg: The right ascension of the ascending node at the start of the transfer [deg].
                The default `None` makes it free.
            body: The central body. The default is the Earth.

        Raises:
            ValueError: The perigee altitude is not positive, or it is more than the apogee
                altitude.
        """
        a, e = _from_altitudes(perigee_altitude_km, apogee_altitude_km, body)
        return cls(a, inclination_deg, e, argument_of_perigee_deg, node_deg)


@dataclass(frozen=True)
class Spacecraft:
    """The mass and the engine of the spacecraft.

    Attributes:
        mass_kg: The mass at the start of the transfer [kg].
        thrust_mn: The thrust [mN]. It is constant.
        isp_s: The specific impulse [s]. It is constant.
    """

    mass_kg: float
    thrust_mn: float
    isp_s: float

    @property
    def exhaust_km_s(self) -> float:
        """The exhaust velocity [km/s]."""
        return G0_KM_S2 * self.isp_s


#: Where the coasts of a thrust fraction go.
PLACEMENTS = tables.PLACEMENTS
ECLIPSES = tables.ECLIPSES  # not "off": YAML 1.1 reads it as false
DEVICES = tables.DEVICES


@dataclass(frozen=True)
class Operations:
    """When the engine is on during each revolution.

    Attributes:
        thrust_fraction: The part of the time of each revolution with the engine on. It is more than
            0 and not more than 1. If it is less than 1, the engine has coasts in each revolution.
        coasts: Where the coasts are. `"nodes"` puts the thrust arcs at the ascending node and the
            descending node. Use it for almost circular orbits. `"effectivity"` puts the coasts
            where the thrust has the smallest effect. Use it for eccentric orbits.
        thrust_fraction_min: The minimum of the thrust fraction, if it is a free value
            (`Objective`).
        thrust_fraction_max: The maximum of the thrust fraction, if it is a free value.
        eclipses: With `"coast"`, the engine is off in the shadow of the central body. Then the
            thrust fraction is a part of the time in sunlight. With `"thrust"`, the engine is also
            on in the shadow.
        sun_exclusion_deg: The minimum angle between the thrust and the Sun line, from 0 to 60
            [deg]. The Sun line is the line from the spacecraft to the Sun. 10 degrees is a usual
            value. The default 0 sets no limit.

    Raises:
        ValueError: A value is not in its range, or a text is not one of the options.

    Notes:
        - The Sun exclusion applies to a thrust to the Sun and to a thrust away from the Sun, each
          time that the engine is on. It is a constraint on the thrust law and does not switch the
          engine off.
        - With almost circular orbits, `"effectivity"` can prevent convergence of the solver.
    """

    thrust_fraction: float = 1.0
    coasts: str = "nodes"
    thrust_fraction_min: float = 0.05
    thrust_fraction_max: float = 0.95
    eclipses: str = "coast"
    sun_exclusion_deg: float = 0.0

    def __post_init__(self) -> None:
        if not 0.0 < self.thrust_fraction <= 1.0:
            raise ValueError(
                f"thrust_fraction is {self.thrust_fraction}. It must be more than 0 and not more "
                "than 1."
            )
        if self.coasts not in PLACEMENTS:
            raise ValueError(
                f"coasts is '{self.coasts}'. It must be one of: {', '.join(PLACEMENTS)}."
            )
        if self.eclipses not in ECLIPSES:
            raise ValueError(
                f"eclipses is '{self.eclipses}'. It must be one of: {', '.join(ECLIPSES)}."
            )
        if not 0.0 < self.thrust_fraction_min <= self.thrust_fraction_max < 1.0:
            raise ValueError(
                f"thrust_fraction_min is {self.thrust_fraction_min} and thrust_fraction_max is "
                f"{self.thrust_fraction_max}. Both must be more than 0 and less than 1, and the "
                "minimum must not be more than the maximum."
            )
        if not 0.0 <= self.sun_exclusion_deg <= 60.0:
            raise ValueError(
                f"sun_exclusion_deg is {self.sun_exclusion_deg}. It must be from 0 to 60 degrees."
            )

    @property
    def coasting(self) -> bool:
        """`True` if the thrust fraction is less than 1."""
        return self.thrust_fraction < 1.0

    @property
    def shadowed(self) -> bool:
        """`True` if the engine is off in the shadow of the central body."""
        return self.eclipses == "coast"

    @property
    def excluding(self) -> bool:
        """`True` if the case has a Sun exclusion."""
        return self.sun_exclusion_deg > 0.0


@dataclass(frozen=True)
class Objective:
    """The quantity that the design minimises.

    Attributes:
        minimise: With `"time"`, the design finds the fastest transfer with the thrust fraction of
            `Operations`. With `"propellant"`, it finds the transfer with the least propellant for a
            given duration. Then the thrust fraction is a free value between the limits of
            `Operations`.
        duration_days: The duration of the transfer [days]. You must give it with `"propellant"`.
            You cannot give it with `"time"`.
        fraction: The form of a free thrust fraction. `"nodes"` gives one fraction for each costate
            node, and the fraction is linear in time between the nodes. `"one"` gives one fraction
            for the full transfer.

    Raises:
        ValueError: A text is not one of the options, or `duration_days` does not agree with
            `minimise`.
    """

    minimise: str = "time"
    duration_days: float | None = None
    fraction: str = "nodes"

    def __post_init__(self) -> None:
        if self.minimise not in ("time", "propellant"):
            raise ValueError(f"minimise is '{self.minimise}'. It must be 'time' or 'propellant'.")
        if self.fraction not in ("one", "nodes"):
            raise ValueError(f"fraction is '{self.fraction}'. It must be 'one' or 'nodes'.")
        given = self.duration_days is not None
        if given != (self.minimise == "propellant"):
            raise ValueError(
                f"minimise is '{self.minimise}' and duration_days is {self.duration_days}. Give "
                "duration_days if minimise is 'propellant', and only then."
            )
        if given and not self.duration_days > 0.0:
            raise ValueError(f"duration_days is {self.duration_days}. It must be more than 0.")


@dataclass(frozen=True)
class Drag:
    """The drag in the averaged dynamics.

    The density of the atmosphere is an exponential function of the height. The atmosphere rotates
    with the body. The default atmosphere is the one of the file `models/full.yaml`.

    Attributes:
        cd: The drag coefficient.
        area_m2: The area of the spacecraft [m^2].
        reference_height_km: The height at which you give the density [km].
        reference_density_kg_m3: The density at the reference height [kg/m^3].
        scale_height_km: The scale height of the atmosphere [km].
    """

    cd: float
    area_m2: float
    reference_height_km: float = 500.0
    reference_density_kg_m3: float = 6.967e-13
    scale_height_km: float = 63.822


@dataclass(frozen=True)
class Forces:
    """The forces of the averaged dynamics. The point mass of the central body is always included.

    Attributes:
        j2: The secular effect of the J2 term of the central body.
        j3: The effect of the J3 term of the central body.
        drag: The drag. The default `None` sets no drag.
        sun: The gravity of the Sun.
        moon: The gravity of the Moon, for a transfer about the Earth.
        earth: The gravity of the Earth, for a transfer about the Moon.

    Notes:
        The positions of the Sun, the Moon and the Earth come from analytical series of low
        precision. The transfer starts at `Case.start_epoch`.
    """

    j2: bool = True
    j3: bool = False
    drag: Drag | None = None
    sun: bool = False
    moon: bool = False
    earth: bool = False


@dataclass(frozen=True)
class Settings:
    """The settings of the optimisation problem and of the solver.

    Attributes:
        nodes: The number of costate nodes. The nodes have equal distances in time. With more nodes,
            the thrust law can change faster.
        intervals: The number of intervals of the collocation mesh. It must be a multiple of `nodes
            - 1`. With `None`, luneor selects it from the expected duration: approximately one
            interval for two days, and a minimum of four intervals between two costate nodes.
        refine: With `True`, luneor examines the mesh after each run of the solver. If the mesh is
            not accurate, luneor doubles the number of intervals and solves again, a maximum of
            three times.
        samples: The number of points on each revolution for the averages. With `None`, it is 64. It
            is 256 if the case has coasts, eclipses or a Sun exclusion.
        switch_width: The width of the smooth switch between thrust and coast. The unit is the
            standard deviation, over the revolution, of the function that places the coasts. The
            error that the smooth switch causes decreases with the square of the width.
        threads: The number of CPU threads. 0 uses all the cores.
        device: Where lunorbit calculates the derivatives at the points of the mesh. `"cpu"` uses
            the CPU threads. `"gpu"` uses an NVIDIA GPU.
        max_iterations: The maximum number of iterations in each run of the solver.
        time_limit_s: The time limit of each run of the solver [s]. `None` sets no limit.
        mesh_tolerance_a_m: The permitted error of the mesh in the semi-major axis [m].
        mesh_tolerance_e: The permitted error of the mesh in the eccentricity.
        mesh_tolerance_inclination_deg: The permitted error of the mesh in the inclination [deg].
        place_rounds: The maximum number of rounds that add places for the Sun exclusion.

    Notes:
        - To find the error of the mesh, luneor propagates the thrust law in the averaged dynamics
          with an integrator. Then it compares the last state with the last state of the
          collocation.
        - At the time limit, the solver stops after the current iteration. The result is then the
          best point that reaches the target, if there is one.
        - The Sun exclusion applies first at the costate nodes only. After each round, luneor finds
          the places between them where the thrust violates the limit. It adds these places and
          solves again.
        - With `Attitude.option` set to `"joint"`, the GPU supports only continuous thrust.
    """

    nodes: int = 10
    intervals: int | None = None
    refine: bool = True
    samples: int | None = None
    switch_width: float = 0.05
    threads: int = 0
    device: str = "cpu"
    max_iterations: int = 200
    time_limit_s: float | None = None
    mesh_tolerance_a_m: float = 100.0
    mesh_tolerance_e: float = 1e-5
    mesh_tolerance_inclination_deg: float = 1e-3
    place_rounds: int = 12


#: The model the law is flown in when the case names none: the averaged dynamics' own forces.
BUILT_IN_MODEL = tables.BUILT_IN_MODEL


@dataclass(frozen=True)
class Resolve:
    """How luneor solves the design again with multiple shooting (`luneor.resolved`).

    Attributes:
        segment_days: The duration of each segment [days].
        stages: The number of stages. In the full dynamics, the first guess does not end at the
            target. The stages move the target in steps from the end of the first guess to the true
            target.
        max_iterations: The maximum number of iterations of the solver.
        time_limit_s: The time limit of the solver [s]. `None` sets no limit.
        rtol: The relative and the absolute tolerance of the propagation.
    """

    segment_days: float = 1.0
    stages: int = 8
    max_iterations: int = 200
    time_limit_s: float | None = None
    rtol: float = 1e-11


@dataclass(frozen=True)
class Flight:
    """The model in which luneor propagates the thrust law after the design (`luneor.flown`).

    Attributes:
        model: `"j2"` is the built-in model: the point mass and J2 of the central body. You can also
            give the path of a model file or of a universe document of lunorbit.
        epoch: The epoch of the start, in TDB.
        true_longitude_deg: The position on the start orbit at which the transfer starts [deg]. It
            is the osculating true longitude: the sum of the ascending node, the argument of perigee
            and the true anomaly.
        resolve: The settings to solve the design again in this model. With the default `None`,
            luneor does not solve it again.
        dynamics: Only for a universe document: the name of the dynamics to use. With the default
            `None`, luneor uses the first dynamics about the central body.
        axes: Only for a universe document: the name of the axes of the transfer. luneor uses their
            directions at the start. With the default `None`, luneor uses the first equator axes of
            the central body, or ICRF if the document has none. For a transfer about the Moon, do
            not set it.

    Notes:
        - luneor sets the span of the model to the duration of the flight, and the mass to the mass
          of the case.
        - If the engine is off in eclipses, the built-in model also needs the ephemeris `de432s.bsp`
          for the position of the Sun. This file comes with luneor.
    """

    model: str = BUILT_IN_MODEL
    epoch: str = "2027-01-01T00:00:00 TDB"
    true_longitude_deg: float = 0.0
    resolve: Resolve | None = None
    dynamics: str | None = None
    axes: str | None = None


@dataclass(frozen=True)
class Case:
    """A transfer to design.

    Attributes:
        start: The start orbit.
        target: The target orbit.
        spacecraft: The mass and the engine.
        forces: The forces of the averaged dynamics.
        settings: The settings of the solver.
        name: The name of the transfer in the results.
        body: The central body. The default is the Earth.
        flight: The model in which luneor propagates the thrust law after the design. With the
            default `None`, luneor does the design only.
        operations: When the engine is on during each revolution.
        objective: The quantity that the design minimises.
        epoch: The epoch of the start, in TDB. It sets the positions of the Sun and the Moon. With
            the default `None`, luneor uses `start_epoch`.
        path: The limits on the mean orbit during the transfer.
        attitude: The settings of the attitude (`luneor.attitude`). With the default `None`, luneor
            does not calculate the attitude.
        frame: Only for a transfer about the Moon: the axes of the equator of the Moon at the start.
            Each row is one axis in ICRF. `read_case` sets it.
    """

    start: Orbit
    target: Target
    spacecraft: Spacecraft
    forces: Forces = field(default_factory=Forces)
    settings: Settings = field(default_factory=Settings)
    name: str = "transfer"
    body: Body = EARTH
    flight: Flight | None = None
    operations: Operations = field(default_factory=Operations)
    objective: Objective = field(default_factory=Objective)
    epoch: str | None = None
    path: PathConstraints = field(default_factory=PathConstraints)
    attitude: attitude_.Attitude | None = None
    frame: tuple[tuple[float, float, float], ...] | None = None

    @property
    def about_moon(self) -> bool:
        """`True` if the central body is the Moon."""
        return self.body.name == "Moon"

    @property
    def start_epoch(self) -> str:
        """The epoch of the start, in TDB.

        It is `epoch`. If `epoch` is `None`, it is the epoch of the flight. If there is no flight,
        it is 2027-01-01T00:00:00 TDB.
        """
        return self.epoch or (self.flight.epoch if self.flight else Flight.epoch)

    @property
    def coasting(self) -> bool:
        """`True` if the thrust fraction is less than 1, or if it is a free value."""
        return self.operations.coasting or self.objective.minimise == "propellant"

    @property
    def samples(self) -> int:
        """The number of points on each revolution for the averages (`Settings.samples`)."""
        if self.settings.samples is not None:
            return self.settings.samples
        o = self.operations
        return 256 if self.coasting or o.shadowed or o.excluding else 64


@dataclass(frozen=True)
class History:
    """The mean elements and the mass along the transfer.

    Each attribute is an array with one value for each point of the collocation mesh.

    Attributes:
        t_days: The time from the start [days].
        a_km: The semi-major axis [km].
        e: The eccentricity.
        inclination_deg: The inclination [deg].
        node_deg: The right ascension of the ascending node [deg]. It is NaN if the inclination is
            less than 1e-4 degrees.
        argument_of_perigee_deg: The argument of perigee [deg]. It is NaN if the inclination is less
            than 1e-4 degrees or the eccentricity is less than 1e-9.
        perigee_altitude_km: The altitude of the perigee [km].
        apogee_altitude_km: The altitude of the apogee [km].
        mass_kg: The mass [kg].
    """

    t_days: np.ndarray
    a_km: np.ndarray
    e: np.ndarray
    inclination_deg: np.ndarray
    node_deg: np.ndarray
    argument_of_perigee_deg: np.ndarray
    perigee_altitude_km: np.ndarray
    apogee_altitude_km: np.ndarray
    mass_kg: np.ndarray

    COLUMNS = (
        "t_days",
        "a_km",
        "e",
        "inclination_deg",
        "node_deg",
        "argument_of_perigee_deg",
        "perigee_altitude_km",
        "apogee_altitude_km",
        "mass_kg",
    )


@dataclass(frozen=True)
class Law:
    """The thrust law of a transfer.

    The costates are five numbers, one for each of ln p, f, g, h and k. These are the equinoctial
    elements of the mean orbit. The costates are linear in time between the nodes. At each point of
    a revolution, the costates give the direction of the thrust.

    Attributes:
        t_days: The time of each costate node from the start [days].
        costates: The costates, with one row for each node and five columns. Each row is a unit
            vector.
    """

    t_days: np.ndarray
    costates: np.ndarray

    NAMES = ("ln p", "f", "g", "h", "k")


@dataclass(frozen=True)
class ThrustProfile:
    """The thrust during three revolutions: at the start, in the middle and at the end of the
    transfer.

    `Transfer.thrust` contains it if the engine has coasts, if it is off in eclipses, or if the case
    has a Sun exclusion.

    Attributes:
        t_days: The time of each of the three revolutions from the start [days].
        angle: The name of the angle in `angle_deg`: `"argument of latitude"`, or `"true longitude"`
            for an equatorial orbit.
        angle_deg: The position on the revolution [deg].
        throttle: The part of the full thrust at each position, with one row for each revolution. 0
            is a coast, and 1 is the full thrust. The switch between them is smooth.
        arcs: The number of thrust arcs in each of the three revolutions.
    """

    t_days: tuple[float, float, float]
    angle: str
    angle_deg: np.ndarray
    throttle: np.ndarray
    arcs: tuple[int, int, int]

    LABELS = ("start", "middle", "end")


def _arcs(throttle: np.ndarray) -> int:
    """The thrust arcs of a revolution: the switch's rises through one half, all the way round."""
    on = throttle >= 0.5
    return int(np.sum(~on & np.roll(on, -1)))


def with_fraction(
    model: lunorbit.transfer.AveragedModel, fraction: float
) -> lunorbit.transfer.AveragedModel:
    """Return a copy of an averaged model with a different thrust fraction.

    Arguments:
        model: The averaged model of lunorbit.
        fraction: The new thrust fraction, from 0 to 1.
    """
    return lunorbit.transfer.AveragedModel(
        mu=model.mu,
        thrust=model.thrust,
        exhaust=model.exhaust,
        j2=model.j2,
        radius=model.radius,
        samples=model.samples,
        fraction=fraction,
        switch_width=model.switch_width,
        placement=model.placement,
        pointing=list(model.pointing),
        j3=model.j3,
        drag=model.drag,
        bodies=model.bodies,
        eclipses=model.eclipses,
        shadow_width=model.shadow_width,
        sun_exclusion=model.sun_exclusion,
        exclusion_width=model.exclusion_width,
    )


def _profile(
    setup: lunorbit.transfer.TransferSetup, t: lunorbit.transfer.CollocatedTransfer, law: Law
) -> ThrustProfile:
    """The thrust over a revolution at the collocation's first, middle and last points, under the
    law's costates there (linear between the nodes, as the law is) and its fraction there."""
    picks = (0, len(t.times) // 2, len(t.times) - 1)
    days = []
    rows = []
    arcs = []
    angle = "argument of latitude"
    order = None
    angle_deg = None
    for k in picks:
        x = t.states[k]
        day = t.times[k] / 86400.0
        costates = np.array([np.interp(day, law.t_days, law.costates[:, j]) for j in range(5)])
        model = setup.model
        if len(t.fractions) == 1:
            model = with_fraction(model, float(t.fractions[0]))
        elif len(t.fractions) > 1:
            model = with_fraction(model, float(np.interp(day, law.t_days, t.fractions)))
        profile = lunorbit.transfer.thrust_profile(
            model, x, costates, points=720, time=float(t.times[k])
        )
        longitude = np.asarray(profile["true_longitude"])
        equatorial = math.hypot(x[3], x[4]) < math.tan(math.radians(1e-4) / 2.0)
        if equatorial:
            angle = "true longitude"
            u = np.mod(longitude, 2.0 * math.pi)
        else:
            u = np.mod(longitude - math.atan2(x[4], x[3]), 2.0 * math.pi)
        order = np.argsort(u)
        angle_deg = np.degrees(u[order])
        throttle = (
            np.asarray(profile["throttle"])
            * np.asarray(profile["light"])
            * np.asarray(profile["exclusion"])
        )[order]
        days.append(day)
        rows.append(throttle)
        arcs.append(_arcs(throttle))
    return ThrustProfile(
        t_days=(days[0], days[1], days[2]),
        angle=angle,
        angle_deg=angle_deg,
        throttle=np.vstack(rows),
        arcs=(arcs[0], arcs[1], arcs[2]),
    )


@dataclass(frozen=True)
class Accuracy:
    """The error of the collocation mesh.

    luneor propagates the thrust law in the averaged dynamics with an integrator. The errors are the
    differences between the last state of this propagation and the last state of the collocation.
    They are NaN if the propagation failed.

    Attributes:
        intervals: The number of intervals of the last mesh.
        miss_a_m: The error in the semi-major axis [m].
        miss_e: The error in the eccentricity.
        miss_inclination_deg: The error in the inclination [deg].
        refinements: The number of times that luneor refined the mesh.
    """

    intervals: int
    miss_a_m: float
    miss_e: float
    miss_inclination_deg: float
    refinements: int


@dataclass(frozen=True)
class Iteration:
    """One iteration of the solver.

    Attributes:
        solve: The index of the run of the solver, as in `Transfer.solves`.
        iteration: The number of the iteration.
        value: The objective in the units of the case: the duration [days] or the final mass [kg].
        objective: The objective of the solver. It is the duration [s], or the final mass divided by
            the initial mass, with a negative sign.
        infeasibility: The largest violation of a constraint, divided by its tolerance. If it is 1
            or less, the point satisfies all the constraints.
        stationarity: The relative error of the conditions for an optimum. If it is 1e-6 or less,
            the point is optimal.
        step: The length of the step from this point, in the scales of the free values.
        alpha: The part of the step that the solver used. It is 0 in the last iteration.
        taken: Why the solver accepted the step. `"f"` is a better objective, and `"h"` is a smaller
            violation of the constraints. It is empty if there is no step.
        regularisation: The value that the solver added to the Hessian.
        hessian: `True` if the solver calculated a new Hessian after the step.
        evaluations: The number of evaluations of the constraints from the start of the run.
        seconds: The time from the start of the run [s].
        mode: `"restoration"` if the solver only decreases the violation of the constraints.
            `"fallback"` if the run did not converge and the solver looks for a point that reaches
            the target. It is empty in a usual iteration.
    """

    COLUMNS = (
        "solve",
        "iteration",
        "value",
        "objective",
        "infeasibility",
        "stationarity",
        "step",
        "alpha",
        "taken",
        "regularisation",
        "hessian",
        "evaluations",
        "seconds",
        "mode",
    )
    HEADING = (
        " iter        objective  infeasible  stationary      step     alpha  regularised  H  evals"
        "     time"
    )

    solve: int
    iteration: int
    value: float
    objective: float
    infeasibility: float
    stationarity: float
    step: float
    alpha: float
    taken: str
    regularisation: float
    hessian: bool
    evaluations: int
    seconds: float
    mode: str = ""

    def line(self) -> str:
        """Return the iteration as one line of the log, for the columns of `HEADING`."""
        mode = f"  {self.mode}" if self.mode else ""
        taken = self.taken or " "
        return (
            f"{self.iteration:5}  {self.objective:15.8e}  {self.infeasibility:10.2e}  "
            f"{self.stationarity:10.2e}  {self.step:8.2e}  {self.alpha:6.4f} {taken:1}  "
            f"{self.regularisation:11.2e}  {'*' if self.hessian else ' '}  "
            f"{self.evaluations:5}  {self.seconds:6.2f} s{mode}"
        )

    __str__ = line

    def row(self) -> list:
        """Return the iteration as one row of `iterations.csv`, in the order of `COLUMNS`."""
        return [
            int(v) if isinstance(v, bool) else v for v in (getattr(self, n) for n in self.COLUMNS)
        ]


@dataclass(frozen=True)
class Solve:
    """One run of the solver. A design can have more than one run, for example to refine the mesh.

    Attributes:
        label: What the run solves, for example `"45 intervals"`.
        intervals: The number of intervals of the mesh.
        quantity: The name and the unit of `Iteration.value`: `"duration, days"` or `"final mass,
            kg"`.
        iterations: The iterations.
        converged: `True` if the solver found an optimum.
        met: `True` if the result reaches the target.
        stop: Why the solver stopped.
            - `"converged"`: The solver found an optimum.
            - `"feasible"`: The run did not converge. The result is the best point that reaches the
              target.
            - `"time"`: The run reached the time limit.
            - `"iterations"`: The run reached the maximum number of iterations.
            - `"stalled"`: The solver found no better point.
            - `"infeasible"`: The solver found no point that satisfies the constraints.
            - Empty text: The run is not complete.
    """

    label: str
    intervals: int
    quantity: str
    iterations: tuple[Iteration, ...]
    converged: bool
    met: bool
    stop: str = ""


@dataclass(frozen=True)
class Diagnosis:
    """What prevents convergence of the last run of the solver, at its last point.

    Each family contains the constraints or the free values of one type. For example, the
    constraints of the dynamics on all the intervals are one family.

    Attributes:
        text: The full diagnosis as text, for a log.
        least_squares: `True` if the multipliers are least-squares estimates. lunorbit uses them if
            the solver stopped before it converged.
        constraints: The number of constraints.
        rank: The rank of the Jacobian of the constraints. If it is less than `constraints`, some
            constraints depend on others.
        constraint_families: For each family of constraints: `family`, `count`, the largest
            `violation` and its constraint `worst`, the highest `price` and its constraint
            `priciest`.
        unknown_families: For each family of free values: `family`, `count`, the number of values
            `at_bounds`, the largest `residual` and its free value `unsettled`.
        violated: The constraints that the point violates, with the largest violation first. Each
            has `name`, `violation`, `multiplier` and `price`.
        priced: The constraints with the highest prices, with the highest price first. The keys are
            those of `violated`.
        at_bounds: The free values that are at a limit. Each has `name`, `value`, `residual` and
            `bound`.
        unsettled: The free values with the largest errors in the conditions for an optimum. The
            keys are those of `at_bounds`.
        dependent: The names of the constraints that depend on other constraints.
        unused: The names of the free values that have no effect.

    Notes:
        The price of a constraint is the change of the objective if its target moves by its
        tolerance. The constraints with the highest prices are the most difficult to satisfy.
    """

    text: str
    least_squares: bool
    constraints: int
    rank: int
    constraint_families: tuple[dict, ...]
    unknown_families: tuple[dict, ...]
    violated: tuple[dict, ...]
    priced: tuple[dict, ...]
    at_bounds: tuple[dict, ...]
    unsettled: tuple[dict, ...]
    dependent: tuple[str, ...]
    unused: tuple[str, ...]

    @staticmethod
    def of(d: lunorbit.problem.SqpDiagnosis) -> Diagnosis:
        """Return the diagnosis from the object of lunorbit."""

        def constraint(c: lunorbit.problem.SqpConstraintReport) -> dict:
            return {
                "name": c.name,
                "violation": c.violation,
                "multiplier": c.multiplier,
                "price": c.price,
            }

        def unknown(u: lunorbit.problem.SqpUnknownReport) -> dict:
            return {"name": u.name, "value": u.value, "residual": u.residual, "bound": u.bound}

        return Diagnosis(
            text=str(d),
            least_squares=bool(d.least_squares),
            constraints=int(d.constraints),
            rank=int(d.rank),
            constraint_families=tuple(
                {
                    "family": f.family,
                    "count": f.count,
                    "violation": f.violation,
                    "worst": f.worst,
                    "price": f.price,
                    "priciest": f.priciest,
                }
                for f in d.constraint_families
            ),
            unknown_families=tuple(
                {
                    "family": f.family,
                    "count": f.count,
                    "at_bounds": f.at_bounds,
                    "residual": f.residual,
                    "unsettled": f.unsettled,
                }
                for f in d.unknown_families
            ),
            violated=tuple(constraint(c) for c in d.violated),
            priced=tuple(constraint(c) for c in d.priced),
            at_bounds=tuple(unknown(u) for u in d.at_bounds),
            unsettled=tuple(unknown(u) for u in d.unsettled),
            dependent=tuple(d.dependent),
            unused=tuple(d.unused),
        )


class Log:
    """The runs of the solver during a design. `solve` makes this object and uses it.

    Arguments:
        listener: A function that the log calls after each iteration. Its arguments are the `Solve`
            and the `Iteration`.
        attitudes: A function that the log calls each time that the attitude at one point is
            complete. Its arguments are the `PointSolve` and the number of points.

    Attributes:
        solves: The complete runs of the solver.
    """

    def __init__(
        self,
        listener: Callable[[Solve, Iteration], None] | None = None,
        attitudes: Callable[[attitude_.PointSolve, int], None] | None = None,
    ) -> None:
        self.listener = listener
        self.attitudes = attitudes
        self.solves: list[Solve] = []
        self._label = ""
        self._intervals = 0
        self._quantity = ""
        self._scale = 1.0
        self._rows: list[Iteration] = []

    def begin(self, label: str, intervals: int, case: Case) -> Callable[[object], None]:
        """Start the record of a run of the solver.

        Arguments:
            label: What the run solves.
            intervals: The number of intervals of the mesh.
            case: The case. Its objective sets the unit of `Iteration.value`.

        Returns:
            The function to give to lunorbit as its argument `progress`.
        """
        self._label = label
        self._intervals = intervals
        self._rows = []
        if case.objective.minimise == "time":
            self._quantity, self._scale = "duration, days", 1.0 / 86400.0
        else:  # the objective is the final mass over the start's, negated
            self._quantity, self._scale = "final mass, kg", -case.spacecraft.mass_kg
        return self._heard

    def _heard(self, it: lunorbit.problem.SqpIteration) -> None:
        row = Iteration(
            solve=len(self.solves),
            iteration=it.iteration,
            value=it.objective * self._scale,
            objective=it.objective,
            infeasibility=it.infeasibility,
            stationarity=it.stationarity,
            step=it.step,
            alpha=it.alpha,
            taken=it.taken.strip(),
            regularisation=it.regularisation,
            hessian=bool(it.hessian),
            evaluations=it.evaluations,
            seconds=it.seconds,
            mode="restoration" if it.restoration else "fallback" if it.fallback else "",
        )
        self._rows.append(row)
        if self.listener is not None:
            self.listener(self.current(), row)

    def current(self) -> Solve:
        """Return the run that is not complete, with its iterations until now."""
        return Solve(self._label, self._intervals, self._quantity, tuple(self._rows), False, False)

    def end(self, converged: bool, met: bool, stop: str = "") -> None:
        """Complete the record of the run, and add it to `solves`.

        Arguments:
            converged: `True` if the solver found an optimum.
            met: `True` if the result reaches the target.
            stop: Why the solver stopped.
        """
        self.solves.append(replace(self.current(), converged=converged, met=met, stop=stop))


@dataclass(frozen=True)
class Transfer:
    """A designed transfer.

    Before you use the numbers, make sure that `converged` and `met` are `True`. If not, the
    transfer is not an optimum.

    Attributes:
        case: The case. It contains the choices of the design, for example the ascending node that
            the design found.
        duration_days: The duration [days].
        delta_v_m_s: The Δv [m/s].
        propellant_kg: The propellant [kg].
        revolutions: The number of revolutions.
        edelbaum_delta_v_m_s: The Δv of Edelbaum's transfer between two circles [m/s]. It is `None`
            if the start or the target is not a circle, or if an element of the target has no value.
        converged: `True` if the solver found an optimum.
        met: `True` if the transfer reaches the target.
        iterations: The number of iterations in the last run of the solver.
        history: The mean elements and the mass along the transfer.
        law: The thrust law.
        accuracy: The error of the collocation mesh.
        notes: The choices that luneor made for the case, and warnings.
        thrust: The thrust during three revolutions. It is `None` if the case has no coasts, no
            eclipses and no Sun exclusion.
        fractions: The free thrust fractions that the design found: one value, or one for each
            costate node. It is empty if the fraction was not free.
        start_node_free: `True` if the ascending node of the start was free. `case.start` contains
            the node that the design found.
        perigee_chosen: `True` if the argument of perigee of the target was free and the design used
            0 degrees. This occurs with a circular start and an eccentric target.
        solves: All the runs of the solver, with their iterations.
        diagnosis: What prevents convergence of the last run of the solver.
        stop: Why the solver stopped in the last run, as in `Solve.stop`.
        path_excursions: The largest violation of each path constraint between the points of the
            mesh, as pairs of the key and the violation. The unit is km or deg, and the eccentricity
            has no unit. 0 is no violation.
        attitude: The attitude along the transfer, if the case asks for it.
    """

    case: Case
    duration_days: float
    delta_v_m_s: float
    propellant_kg: float
    revolutions: float
    edelbaum_delta_v_m_s: float | None
    converged: bool
    met: bool
    iterations: int
    history: History
    law: Law
    accuracy: Accuracy
    notes: tuple[str, ...] = ()
    thrust: ThrustProfile | None = None
    fractions: np.ndarray = field(default_factory=lambda: np.zeros(0))
    start_node_free: bool = False
    perigee_chosen: bool = False
    solves: tuple[Solve, ...] = ()
    diagnosis: Diagnosis | None = None
    stop: str = ""
    path_excursions: tuple[tuple[str, float], ...] = ()
    attitude: attitude_.Profile | None = None

    def fraction_at(self, t_days: float) -> float:
        """Return the thrust fraction at a time.

        Arguments:
            t_days: The time from the start [days].
        """
        f = self.fractions
        if len(f) == 0:
            return self.case.operations.thrust_fraction
        if len(f) == 1:
            return float(f[0])
        return float(np.interp(t_days, self.law.t_days, f))

    @property
    def final_mass_kg(self) -> float:
        """The mass at the end of the transfer [kg]."""
        return self.case.spacecraft.mass_kg - self.propellant_kg

    def summary(self) -> str:
        """Return the results as text, with one sentence on each line."""
        h, o, n = self.history, self.case.operations, f"{self.iterations} iterations"
        mesh = f"{n} on {self.accuracy.intervals} intervals"
        best = "The result is the best point that reaches the target. It is not an optimum."
        if not self.met:
            status = [f"The transfer does NOT reach the target, after {mesh}."]
        elif self.stop == "time":
            status = [f"The time limit stopped the solver after {mesh}.", best]
        elif self.stop == "feasible":
            status = [f"The solver did NOT converge in {mesh}.", best]
        elif not self.converged:
            status = [f"The solver did NOT converge in {mesh}.", "The result is not an optimum."]
        else:
            status = [f"The solver converged in {mesh}."]
        lines = [
            f"{self.case.name}: {self.duration_days:.3f} days, Δv {self.delta_v_m_s:.3f} m/s, "
            f"propellant {self.propellant_kg:.3f} kg, {self.revolutions:.1f} revolutions.",
            f"Start orbit: a {h.a_km[0]:.1f} km, e {h.e[0]:.4f}, i {h.inclination_deg[0]:.3f} deg.",
            f"End orbit: a {h.a_km[-1]:.1f} km, e {h.e[-1]:.4f}, "
            f"i {h.inclination_deg[-1]:.3f} deg.",
        ]
        if self.edelbaum_delta_v_m_s is not None:
            lines.append(f"The Δv of Edelbaum's transfer is {self.edelbaum_delta_v_m_s:.3f} m/s.")
        if self.case.objective.minimise == "propellant":
            lines.append(
                f"The transfer uses the least propellant for {self.duration_days:.3f} days."
            )
        if self.thrust is not None and self.case.coasting:
            where = (
                "halfway between the nodes"
                if o.coasts == "nodes"
                else "where the thrust has the smallest effect"
            )
            arcs = " or ".join(str(a) for a in sorted(set(self.thrust.arcs)))
            share = "the time in the light" if o.shadowed else "each revolution"
            lines += [
                f"The engine is on for {self.fraction_text()} of {share}, in {arcs} "
                f"thrust arc{'' if arcs == '1' else 's'}.",
                f"The coasts are {where}.",
            ]
        if o.shadowed:
            lines.append("The engine is off in eclipses.")
        if o.excluding:
            lines.append(f"The thrust is at least {o.sun_exclusion_deg:g} deg from the Sun line.")
        lines += status
        if self.path_excursions:
            lines.append(self.path_text())
        if self.attitude is not None:
            lines.append(self.attitude.text())
        return "\n".join(lines)

    def path_text(self) -> str:
        """Return the sentences of the summary about the path constraints. The text is empty if
        there are none.
        """
        if not self.path_excursions:
            return ""
        units = {"eccentricity": "", "inclination": " deg", "sun_exclusion": " deg"}
        beyond = [
            f"{key.replace('_', ' ')} {v:.3g}{units.get(key, ' km')}"
            for key, v in self.path_excursions
            if v > 0.0
        ]
        names = ", ".join(key.replace("_", " ") for key, _ in self.path_excursions)
        text = f"The transfer satisfies the path constraints at all points ({names})."
        if beyond:
            text += f" The largest violation between the points: {', '.join(beyond)}."
        return text

    def fraction_text(self) -> str:
        """Return the thrust fraction as text: one value, or the values at the start and at the
        end.
        """
        f = self.fractions
        if len(f) == 0:
            return f"{100 * self.case.operations.thrust_fraction:g} %"
        if len(f) == 1:
            return f"{100 * f[0]:.2f} %"
        return f"{100 * f[0]:.1f} % (at the start) to {100 * f[-1]:.1f} % (at the end)"

    def to_dict(self) -> dict:
        """Return the transfer as a dictionary, as in `transfer.json`. It does not contain the
        history.
        """
        h = self.history
        return {
            "name": self.case.name,
            "case": {
                "start": asdict(self.case.start),
                "target": asdict(self.case.target),
                "spacecraft": asdict(self.case.spacecraft),
                "forces": asdict(self.case.forces),
                "settings": asdict(self.case.settings),
                "body": asdict(self.case.body),
                "flight": None if self.case.flight is None else asdict(self.case.flight),
                "operations": asdict(self.case.operations),
                "objective": asdict(self.case.objective),
                "path": asdict(self.case.path),
                "attitude": None if self.case.attitude is None else asdict(self.case.attitude),
            },
            "fractions": self.fractions.tolist(),
            "start_node_free": self.start_node_free,
            "samples": self.case.samples,
            "thrust_arcs": None if self.thrust is None else list(self.thrust.arcs),
            "duration_days": self.duration_days,
            "delta_v_m_s": self.delta_v_m_s,
            "propellant_kg": self.propellant_kg,
            "final_mass_kg": self.final_mass_kg,
            "revolutions": self.revolutions,
            "edelbaum_delta_v_m_s": self.edelbaum_delta_v_m_s,
            "path": {
                "constraints": {
                    key: {"min": r.minimum, "max": r.maximum} for key, r in self.case.path.bounded()
                },
                "excursions": dict(self.path_excursions),
            },
            "solver": {
                "converged": self.converged,
                "met": self.met,
                "stop": self.stop,
                "iterations": self.iterations,
                "solves": [
                    {
                        "label": v.label,
                        "intervals": v.intervals,
                        "quantity": v.quantity,
                        "iterations": len(v.iterations),
                        "converged": v.converged,
                        "met": v.met,
                        "stop": v.stop,
                    }
                    for v in self.solves
                ],
                "diagnosis": None if self.diagnosis is None else _diagnosis_dict(self.diagnosis),
            },
            "accuracy": asdict(self.accuracy),
            "attitude": None if self.attitude is None else self.attitude.summary(),
            "notes": list(self.notes),
            "law": {
                "costates_of": list(Law.NAMES),
                "t_days": self.law.t_days.tolist(),
                "costates": self.law.costates.tolist(),
            },
            "end": {
                "a_km": float(h.a_km[-1]),
                "e": float(h.e[-1]),
                "inclination_deg": float(h.inclination_deg[-1]),
                "node_deg": float(h.node_deg[-1]),
                "argument_of_perigee_deg": float(h.argument_of_perigee_deg[-1]),
                "mass_kg": float(h.mass_kg[-1]),
            },
        }

    def write(
        self,
        directory: str | Path,
        case_file: cases.Document | None = None,
        flown: Flown | None = None,
        resolved: Resolved | None = None,
    ) -> Path:
        """Write the results to a directory.

        The function writes these files:

        - `report.html`: The report, with charts. You can read it without a network connection.
        - `transfer.json`: The numbers, the thrust law, and the versions of luneor and lunorbit.
        - `history.csv`: The mean elements and the mass.
        - `law.csv`: The costates at the nodes.
        - `iterations.csv`: The iterations of the solver.
        - `thrust.csv`: The thrust during three revolutions, if `thrust` is not `None`.
        - `attitude.json` and `attitude.csv`: The attitude, if `attitude` is not `None`. With the
          option `"profile"`, there is also `attitude_iterations.csv`.
        - `flight.csv`: The mean elements of the flight, if you give `flown`.
        - `resolved_iterations.csv`: The iterations of the multiple shooting, if you give
          `resolved`.

        Arguments:
            directory: The directory. The function makes it if it does not exist.
            case_file: The case file. `transfer.json` then records its path and its checksum.
            flown: The flight from `luneor.flown.fly`. Its results are added to the report and to
                `transfer.json`.
            resolved: The result of `luneor.resolved.resolve`. Its results are added to the report
                and to `transfer.json`.

        Returns:
            The path of the directory.
        """
        from luneor import reports  # plotly only where a report is written

        out = Results(directory)
        content = {"provenance": provenance(case_file), "transfer": self.to_dict()}
        parts = {"design": self, "flight": flown, "resolved": resolved}
        content["texts"] = {name: p.summary() for name, p in parts.items() if p is not None}
        if flown is not None:
            content["flight"] = flown.to_dict()
            out.write_csv("flight.csv", list(flown.COLUMNS), flown.rows())
        if resolved is not None:
            content["resolved"] = resolved.to_dict()
            out.write_csv("resolved_iterations.csv", list(resolved.COLUMNS), resolved.rows())
        out.write_json("transfer.json", content)
        h = self.history
        columns = [getattr(h, name).tolist() for name in History.COLUMNS]
        out.write_csv("history.csv", list(History.COLUMNS), zip(*columns, strict=True))
        out.write_csv(
            "iterations.csv",
            list(Iteration.COLUMNS),
            (it.row() for v in self.solves for it in v.iterations),
        )
        out.write_csv(
            "law.csv",
            ["t_days", *[f"lambda_{n.replace(' ', '')}" for n in Law.NAMES]],
            (
                [t, *row]
                for t, row in zip(self.law.t_days.tolist(), self.law.costates.tolist(), strict=True)
            ),
        )
        if self.thrust is not None:
            p = self.thrust
            out.write_csv(
                "thrust.csv",
                [p.angle.replace(" ", "_") + "_deg", *[f"throttle_{label}" for label in p.LABELS]],
                (
                    [a, *row]
                    for a, row in zip(p.angle_deg.tolist(), p.throttle.T.tolist(), strict=True)
                ),
            )
        if self.attitude is not None:
            out.write_json("attitude.json", self.attitude.to_json())
            out.write_csv("attitude.csv", list(attitude_.Profile.COLUMNS), self.attitude.rows())
            if self.attitude.attitude.option == "profile":
                out.write_csv(
                    "attitude_iterations.csv",
                    list(attitude_.ITERATION_COLUMNS),
                    self.attitude.iteration_rows(),
                )
        out.write_text("report.html", reports.design_report(self, flown, resolved))
        return out.directory


# The case file.


#: Keys of the first case files (units in the keys, until 2026-11-21) and their new name and unit,
#: for the message that refuses them (`cases.refuse_renamed`).
RENAMED = {
    "altitude_km": ("altitude", "km"),
    "a_km": ("semi_major_axis", "km"),
    "e": ("eccentricity", ""),
    "perigee_altitude_km": ("perigee_altitude", "km"),
    "apogee_altitude_km": ("apogee_altitude", "km"),
    "inclination_deg": ("inclination", "deg"),
    "node_deg": ("node", "deg"),
    "argument_of_perigee_deg": ("argument_of_perigee", "deg"),
    "tolerance_a_m": ("tolerances.semi_major_axis", "m"),
    "tolerance_e": ("tolerances.eccentricity", ""),
    "tolerance_inclination_deg": ("tolerances.inclination", "deg"),
    "mass_kg": ("mass", "kg"),
    "thrust_mn": ("thrust", "mN"),
    "isp_s": ("specific_impulse", "s"),
    "true_longitude_deg": ("true_longitude", "deg"),
    "thrust_fraction_percent": ("thrust_fraction", "%"),
}
#: The sections whose keys had units in them.
RENAMED_IN = ("start", "target", "spacecraft", "operations", "flight")


def _not_above_the_radius(a_km: float, body: Body) -> str:
    """The error of a semi-major axis that is not above the body's radius."""
    return f"{a_km:.10g} km must be more than the radius of the body, {body.radius_km:g} km"


def _size(section: config.Values, body: Body) -> tuple[float, float]:
    """An orbit's semi-major axis [km] and eccentricity: altitude (a circle), semi_major_axis with
    eccentricity, or perigee_altitude with apogee_altitude (the table's `one_of`)."""
    way = section.chosen("size")
    if way == "altitude":
        return body.radius_km + section["altitude"], 0.0
    if way == "semi_major_axis":
        a = section["semi_major_axis"]
        if a <= body.radius_km:  # the table's limit is the one of every body, 0
            raise cases.fail(section, way, _not_above_the_radius(a, body))
        return a, section["eccentricity"]
    perigee, apogee = section["perigee_altitude"], section["apogee_altitude"]
    if apogee < perigee:
        raise cases.fail(
            section,
            "apogee_altitude",
            f"{apogee:.10g} km must be at least the perigee altitude, {perigee:.10g} km",
        )
    return _from_altitudes(perigee, apogee, body)


def _target_size(
    section: config.Values, body: Body
) -> tuple[float | None, float | None, Range | None, Range | None]:
    """The target's semi-major axis [km] and eccentricity, each a value, free or a range: `altitude`
    (a circle unless `eccentricity` is given; a range of altitudes is a range of a),
    `semi_major_axis` with `eccentricity`, or perigee and apogee altitudes (given)."""
    way = section.chosen("size")
    if way == "perigee_altitude":
        a, e = _size(section, body)
        return a, e, None, None
    offset = body.radius_km if way == "altitude" else 0.0
    a, a_range = _element(section[way], offset)
    if a is not None and a <= body.radius_km:
        raise cases.fail(section, way, _not_above_the_radius(a, body))
    e, e_range = 0.0, None
    if section.has("eccentricity"):
        e, e_range = _element(section["eccentricity"])
        if way == "altitude" and e is not None:  # an altitude is a circle's: a given e goes with a
            raise cases.fail(
                section,
                "eccentricity",
                f"{e:g} is a value. With 'altitude', the eccentricity must be 'free' or a range. "
                "To give a value, use 'semi_major_axis' in place of 'altitude'",
            )
    return a, e, a_range, e_range


def case_of(document: cases.Document) -> Case:
    """Return the case from a parsed case file of the kind `design`.

    Arguments:
        document: The parsed case file.

    Raises:
        luneor.cases.CaseError: The file has an error. The message gives the place of each error.
    """
    cases.refuse_renamed(document, RENAMED, RENAMED_IN)
    return case_from(cases.read(document, tables.DESIGN_CASE), document)


def case_from(top: config.Values, document: cases.Document) -> Case:
    """Return the case from the values that the table of a design case read.

    Arguments:
        top: The values.
        document: The case file. The path of the model file is relative to it.

    Raises:
        luneor.cases.CaseError: Two values do not agree, or a value is not possible.
    """
    name = top["name"] or document.path.stem
    s = top["start"]
    epoch = s["epoch"]
    flight = None
    if top["flight"] is not None:
        flight = flight_of(top["flight"], document, default_epoch=epoch)
    body, frame = EARTH, None
    if top["body"] == "moon":
        body, frame = _about_the_moon(top, flight, epoch or (flight.epoch if flight else None))
    a, e = _size(s, body)
    start = Orbit(
        a_km=a,
        e=e,
        inclination_deg=s["inclination"],
        node_deg=None if s["node"] is config.FREE else s["node"],
        argument_of_perigee_deg=s["argument_of_perigee"],
    )
    t = top["target"]
    a, e, a_range, e_range = _target_size(t, body)
    inclination, inclination_range = _element(t["inclination"])
    tol = t["tolerances"]
    target = Target(
        a_km=a,
        inclination_deg=inclination,
        e=e,
        argument_of_perigee_deg=t["argument_of_perigee"],
        node_deg=None if t["node"] is config.FREE else t["node"],
        a_range_km=a_range,
        e_range=e_range,
        inclination_range_deg=inclination_range,
        tolerance_a_m=tol["semi_major_axis"],
        tolerance_e=tol["eccentricity"],
        tolerance_inclination_deg=tol["inclination"],
        drift=t["drift"],
    )
    c = top["spacecraft"]
    spacecraft = Spacecraft(mass_kg=c["mass"], thrust_mn=c["thrust"], isp_s=c["specific_impulse"])
    f = top["forces"]
    d = f["drag"]
    drag = None
    if d is not None:
        drag = Drag(
            cd=d["cd"],
            area_m2=d["area"],
            reference_height_km=d["reference_height"],
            reference_density_kg_m3=d["reference_density"],
            scale_height_km=d["scale_height"],
        )
    if body is not EARTH:
        for key, why in (
            (
                "moon",
                "the Moon is the central body of this case. Remove this key. For the gravity of "
                "the Earth, set 'earth: true'",
            ),
            ("drag", "the Moon has no atmosphere. Remove this section"),
        ):
            if f[key]:
                raise cases.fail(f, key, why)
    elif f["earth"]:
        raise cases.fail(
            f, "earth", "this force is possible only for a transfer about the Moon ('body: moon')"
        )
    forces = Forces(
        j2=f["j2"], j3=f["j3"], drag=drag, sun=f["sun"], moon=f["moon"], earth=f["earth"]
    )
    o = top["operations"]
    lowest, highest = o["thrust_fraction_min"], o["thrust_fraction_max"]
    if not 0.0 < lowest <= highest < 1.0:
        raise cases.fail(
            o,
            "thrust_fraction_max",
            f"thrust_fraction_min is {100 * lowest:g} % and thrust_fraction_max is "
            f"{100 * highest:g} %. Both must be more than 0 % and less than 100 %, and the minimum "
            "must not be more than the maximum",
        )
    operations = Operations(
        thrust_fraction=o["thrust_fraction"],
        coasts=o["coasts"],
        thrust_fraction_min=lowest,
        thrust_fraction_max=highest,
        eclipses=o["eclipses"],
        sun_exclusion_deg=o["sun_exclusion"],
    )
    j = top["objective"]
    if (j["duration"] is not None) != (j["minimise"] == "propellant"):
        raise cases.fail(
            j, "duration", "give a duration with 'minimise: propellant', and only with it"
        )
    objective = Objective(
        minimise=j["minimise"], duration_days=j["duration"], fraction=j["fraction"]
    )
    path_ = _path(top["path"])
    g = top["settings"]
    if 0 < g["samples"] < 8:
        raise cases.fail(
            g, "samples", f"{g['samples']} must be at least 8. With 0, luneor selects the number"
        )
    mesh = g["mesh_tolerances"]
    settings = Settings(
        nodes=g["nodes"],
        intervals=g["intervals"] or None,
        refine=g["refine"],
        samples=g["samples"] or None,
        switch_width=g["switch_width"],
        threads=g["threads"],
        device=g["device"],
        max_iterations=g["max_iterations"],
        time_limit_s=g["time_limit"],
        mesh_tolerance_a_m=mesh["semi_major_axis"],
        mesh_tolerance_e=mesh["eccentricity"],
        mesh_tolerance_inclination_deg=mesh["inclination"],
        place_rounds=g["place_rounds"],
    )
    attitude = None if top["attitude"] is None else attitude_.attitude_of(top["attitude"])
    if settings.device == "gpu" and (refused := _gpu_refused(operations, objective, attitude)):
        raise cases.fail(g, "device", refused)
    if epoch is not None and flight is not None and flight.epoch != epoch:
        raise cases.fail(
            top["flight"],
            "epoch",
            f"{flight.epoch} is not the epoch of the start, {epoch} (start.epoch). Give the same "
            "epoch, or remove this key",
        )
    if settings.intervals is not None and settings.intervals % (settings.nodes - 1):
        raise cases.fail(
            g,
            "intervals",
            f"{settings.intervals} must be a multiple of nodes - 1 = {settings.nodes - 1}",
        )
    return Case(
        start,
        target,
        spacecraft,
        forces,
        settings,
        name,
        body,
        flight,
        operations,
        objective,
        epoch,
        path_,
        attitude,
        frame,
    )


def _path(section: config.Values) -> PathConstraints:
    """The case's path constraints: each a range of `min` and `max`, either one open."""

    def bounds(key: str) -> Range | None:
        r = section[key]
        return None if r is None else Range(r.min, r.max)

    return PathConstraints(
        perigee_altitude_km=bounds("perigee_altitude"),
        apogee_altitude_km=bounds("apogee_altitude"),
        semi_major_axis_km=bounds("semi_major_axis"),
        eccentricity=bounds("eccentricity"),
        inclination_deg=bounds("inclination"),
    )


def _element(
    value: float | config.Range | object, offset: float = 0.0
) -> tuple[float | None, Range | None]:
    """A target's element as read (`free=True, range=True`): its value plus `offset` (a circle's
    altitude its a), free (None, no range), or a range of `min` and `max`, either open (None, its
    range)."""
    if value is config.FREE:
        return None, None
    if isinstance(value, config.Range):
        low = None if value.min is None else offset + value.min
        high = None if value.max is None else offset + value.max
        return None, Range(low, high)
    return offset + value, None


def _gpu_refused(
    operations: Operations, objective: Objective, attitude: attitude_.Attitude | None
) -> str | None:
    """Why the case cannot be solved on the GPU here, or None. The collocation's points take every
    transfer on the device; the attitude designed with the transfer (option joint) takes continuous
    thrust alone there."""
    if not lunorbit.cuda:
        return (
            "'gpu' is not possible, because the installed lunorbit is built without CUDA. Install "
            "lunorbit from PyPI, or use 'cpu'"
        )
    if not machine.gpus():
        return (
            "'gpu' is not possible, because lunorbit found no GPU. You must have an NVIDIA GPU and "
            "a driver for CUDA 13 (580 or later). If you do not have them, use 'cpu'"
        )
    continuous = not (
        operations.coasting or operations.shadowed or objective.minimise == "propellant"
    )
    if attitude is not None and attitude.option == "joint" and not continuous:
        return (
            "'gpu' is not possible with 'attitude.option: joint' if the engine has coasts. Use "
            "'cpu', or 'attitude.option: profile'. For continuous thrust, set 'thrust_fraction: "
            "100 %', 'eclipses: thrust' and 'minimise: time'"
        )
    return None


def flight_of(
    f: config.Values, document: cases.Document, default_epoch: str | None = None
) -> Flight:
    """Return the flight from the section `flight` of a case file.

    Arguments:
        f: The values of the section.
        document: The case file. The path of the model file is relative to it.
        default_epoch: The epoch of the start, if the section has no epoch.

    Raises:
        luneor.cases.CaseError: The model file does not exist.
    """
    model = f["model"]
    if model != BUILT_IN_MODEL:
        path = Path(model)
        path = path if path.is_absolute() else (document.path.parent / path).resolve()
        if not path.is_file():
            raise cases.fail(
                f,
                "model",
                f"the file {path} does not exist. Give a model file, or '{BUILT_IN_MODEL}' for the "
                "built-in model",
            )
        model = str(path)
    epoch = f["epoch"] or default_epoch or Flight.epoch
    resolve = None
    r = f.get("resolve")
    if r is not None:
        resolve = Resolve(
            segment_days=r["segment"],
            stages=r["stages"],
            max_iterations=r["max_iterations"],
            time_limit_s=r["time_limit"],
            rtol=r["tolerance"],
        )
    return Flight(
        model=model,
        epoch=epoch,
        true_longitude_deg=f["true_longitude"],
        resolve=resolve,
        dynamics=f["dynamics"],
        axes=f["axes"],
    )


def _about_the_moon(
    top: config.Values, flight: Flight | None, epoch: str | None
) -> tuple[Body, tuple[tuple[float, float, float], ...]]:
    """About the Moon: the Moon's gm, radius, J2 and J3 from the flight's universe (its dynamics
    about the Moon and their field, GL1800F's), and the transfer's frame, the Moon's equator at the
    start (`lunorbit.transfer.moon_equator_axes`, from the universe's principal axes)."""
    if flight is None or flight.model == BUILT_IN_MODEL or not _is_universe(flight.model):
        raise cases.fail(
            top,
            "body",
            "for a transfer about the Moon, 'flight.model' must be a universe document with "
            "dynamics about the Moon. luneor reads the constants and the axes of the Moon from it",
        )
    if flight.axes is not None:
        raise cases.fail(
            top["flight"],
            "axes",
            "remove this key. For a transfer about the Moon, luneor always uses the axes of the "
            "equator of the Moon at the start",
        )
    from luneor import bodies

    universe = Universe.load(flight.model)
    about = [d.name for d in universe.dynamics if d.center == "Moon"]
    name = flight.dynamics or (about[0] if about else None)
    if name is None or name not in about:
        raise cases.fail(
            top["flight"],
            "dynamics" if flight.dynamics else "model",
            f"{Path(flight.model).name} has no dynamics about the Moon"
            + (f" with the name '{flight.dynamics}'" if flight.dynamics else ""),
        )
    try:
        moon = bodies.moon_of(universe, name)
        start = lunorbit.Epoch(epoch or Flight.epoch)
        rows = np.asarray(lunorbit.transfer.moon_equator_axes(universe, start))
    except (ValueError, lunorbit.Error) as e:
        raise cases.fail(top["flight"], "model", str(e)) from e
    return moon, tuple(tuple(float(v) for v in row) for row in rows)


def _is_universe(path: str | Path) -> bool:
    """Whether a model file is a universe document of lunorbit's (`kind: universe`)."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return False
    return any(line.strip() == "kind: universe" for line in text.splitlines())


def read_case(path: str | Path) -> Case:
    """Read a design case file.

    Arguments:
        path: The path of the file.

    Raises:
        luneor.cases.CaseError: The file has an error. The message gives the line and the column of
            each error.

    Example:
        case = design.read_case("cases/gto-geo.yaml")
    """
    return case_of(cases.load(path))


# The design.


def averaged_drag(case: Case) -> lunorbit.transfer.AveragedDrag | None:
    """Return the drag of the case for the averaged model of lunorbit, or `None`."""
    d = case.forces.drag
    if d is None:
        return None
    return lunorbit.transfer.AveragedDrag(
        cd_area=d.cd * d.area_m2 * 1e-6,
        reference_height=d.reference_height_km,
        reference_density=d.reference_density_kg_m3 * 1e9,
        scale_height=d.scale_height_km,
        rotation=case.body.rotation_rad_s,
        flattening=case.body.flattening,
    )


def averaged_bodies(case: Case) -> lunorbit.transfer.AveragedBodies | None:
    """Return the Sun and the Moon of the case for the averaged model of lunorbit, or `None`.

    About the Moon, they are the Sun and the Earth, in the axes `Case.frame`. The result also
    contains a body without its gravity, if the case needs only its position. For example, eclipses
    need the position of the Sun.
    """
    f = case.forces
    o = case.operations
    epoch = lunorbit.Epoch(case.start_epoch)
    if case.about_moon:
        # The Sun and the Earth about the Moon by the series, turned into the transfer's frame, the
        # Moon's equator at the start (the Earth's gm lunorbit's).
        return lunorbit.transfer.AveragedBodies(
            epoch, sun=f.sun, earth=f.earth, center="moon", frame=np.asarray(case.frame)
        )
    if not (f.sun or f.moon or o.shadowed or o.excluding or case.attitude is not None):
        return None
    return lunorbit.transfer.AveragedBodies(epoch, sun=f.sun, moon=f.moon)


def setup_of(case: Case) -> lunorbit.transfer.TransferSetup:
    """Return the case as the `TransferSetup` of lunorbit.

    If the ascending node of the start is free, the setup gives the start orbit as a target with a
    free node. Then the solver finds the node.

    Raises:
        DesignError: The ascending nodes of the start and of the target are both free.
    """
    body, sc = case.body, case.spacecraft
    model = lunorbit.transfer.AveragedModel(
        mu=body.mu_km3_s2,
        thrust=sc.thrust_mn * 1e-6,
        exhaust=sc.exhaust_km_s,
        j2=body.j2 if case.forces.j2 else 0.0,
        radius=body.radius_km,
        samples=case.samples,
        fraction=case.operations.thrust_fraction,
        switch_width=case.settings.switch_width,
        placement=case.operations.coasts,
        j3=body.j3 if case.forces.j3 else 0.0,
        drag=averaged_drag(case),
        bodies=averaged_bodies(case),
        eclipses=case.operations.shadowed,
    )
    o = case.start
    start = None
    if o.node_deg is None:
        if case.target.node_deg is None:
            raise DesignError(
                f"{case.name}: the ascending nodes of the start and of the target are both free. "
                "Give one of them."
            )
        start = lunorbit.transfer.TransferTarget(
            a=o.a_km,
            i=math.radians(o.inclination_deg),
            e=o.e,
            aop=math.radians(o.argument_of_perigee_deg) if o.e > 0.0 else None,
            tolerance_a=1e-6,
            tolerance_e=1e-9,
            tolerance_i=1e-9,
        )
    x0 = lunorbit.transfer.averaged_state(
        o.a_km,
        o.e,
        math.radians(o.inclination_deg),
        math.radians(o.node_deg or 0.0),
        math.radians(o.argument_of_perigee_deg),
        sc.mass_kg,
    )
    t = case.target
    node_rate, perigee_rate = target_drift(case)
    span = (
        (t.a_range_km or Range()).minimum,
        (t.a_range_km or Range()).maximum,
        (t.e_range or Range()).minimum,
        (t.e_range or Range()).maximum,
        (t.inclination_range_deg or Range()).minimum,
        (t.inclination_range_deg or Range()).maximum,
    )
    radians = [None if v is None else math.radians(v) for v in span[4:]]
    target = lunorbit.transfer.TransferTarget(
        a=t.a_km,
        i=None if t.inclination_deg is None else math.radians(t.inclination_deg),
        e=t.e,
        a_min=span[0],
        a_max=span[1],
        e_min=span[2],
        e_max=span[3],
        i_min=radians[0],
        i_max=radians[1],
        aop=None if t.argument_of_perigee_deg is None else math.radians(t.argument_of_perigee_deg),
        raan=None if t.node_deg is None else math.radians(t.node_deg),
        tolerance_a=t.tolerance_a_m * 1e-3,
        tolerance_e=t.tolerance_e,
        tolerance_i=math.radians(t.tolerance_inclination_deg),
        node_rate=node_rate,
        perigee_rate=perigee_rate,
    )
    o = case.objective
    if o.minimise == "propellant":
        return lunorbit.transfer.TransferSetup(
            model,
            x0,
            target,
            nodes=case.settings.nodes,
            duration=o.duration_days * 86400.0,
            fraction=o.fraction,
            fraction_min=case.operations.thrust_fraction_min,
            fraction_max=case.operations.thrust_fraction_max,
            start=start,
            path=path_constraints(case),
            gauge=gauge(case),
        )
    return lunorbit.transfer.TransferSetup(
        model,
        x0,
        target,
        nodes=case.settings.nodes,
        start=start,
        path=path_constraints(case),
        gauge=gauge(case),
    )


def gauge(case: Case) -> float:
    """Return the sign of the first costate in the first guess: -1 to go down, and 1 to go up."""
    return -1.0 if case.target.aimed(case.start)[0] < case.start.a_km else 1.0


def path_constraints(case: Case) -> list[lunorbit.transfer.PathConstraint]:
    """Return the limits of the case as the path constraints of lunorbit.

    The altitudes become radii, and the inclination is in radians. The Sun exclusion is the last
    constraint.
    """
    out: list[lunorbit.transfer.PathConstraint] = []
    functions = {key: function for key, _, function in PathConstraints.KEYS}
    for key, r in case.path.bounded():
        if key in ("perigee_altitude", "apogee_altitude"):
            shift = case.body.radius_km

            def convert(v: float | None, shift: float = shift) -> float | None:
                return None if v is None else v + shift
        elif key == "inclination":

            def convert(v: float | None) -> float | None:
                return None if v is None else math.radians(v)
        else:

            def convert(v: float | None) -> float | None:
                return v

        out.append(
            lunorbit.transfer.PathConstraint(
                functions[key], min=convert(r.minimum), max=convert(r.maximum)
            )
        )
    if case.operations.excluding:  # at the law's nodes, refined in rounds (`Settings.place_rounds`)
        nodes = case.settings.nodes
        out.append(
            lunorbit.transfer.PathConstraint(
                "sun_angle",
                min=math.radians(case.operations.sun_exclusion_deg),
                places=[j / (nodes - 1) for j in range(nodes)],
            )
        )
    return out


def _sun_places(
    case: Case, setup: lunorbit.transfer.TransferSetup, t: lunorbit.transfer.CollocatedTransfer
) -> str:
    """With a Sun exclusion, the places the design's last solve held it at taken into the setup
    (the attitude's joint solve holds it there, without rounds) and a note of them."""
    places = list(t.places[-1])
    path = list(setup.path)
    sun = path[-1]
    path[-1] = lunorbit.transfer.PathConstraint(
        "sun_angle", min=sun.min, margin=sun.margin, places=places
    )
    setup.path = path
    nodes = case.settings.nodes
    return (
        f"The Sun exclusion applies at {len(places)} places: the {nodes} costate nodes and "
        f"{len(places) - nodes} places between them. luneor added the places between the nodes "
        f"where the thrust violated the limit (rounds: {t.place_rounds})."
    )


def _path_excursions(case: Case, excursions) -> tuple[tuple[str, float], ...]:
    """lunorbit's excursions between the points by the case's keys, in its units (km; e; deg)."""
    keys = [key for key, _ in case.path.bounded()]
    if case.operations.excluding:
        keys.append("sun_exclusion")
    out = []
    for key, v in zip(keys, excursions, strict=True):
        angle = key in ("inclination", "sun_exclusion")
        out.append((key, math.degrees(float(v)) if angle else float(v)))
    return tuple(out)


def _path_held(case: Case, excursions: tuple[tuple[str, float], ...]) -> bool:
    """Whether the path constraints hold between the points within the mesh tolerances. The Sun's
    line is not refined for by the mesh: lunorbit adds places where it is crossed between them (its
    rounds, `Settings.place_rounds`), and what is left is reported."""
    s = case.settings
    tolerance = {
        "eccentricity": s.mesh_tolerance_e,
        "inclination": s.mesh_tolerance_inclination_deg,
    }
    return all(
        v <= tolerance.get(key, s.mesh_tolerance_a_m * 1e-3)
        for key, v in excursions
        if key != "sun_exclusion"
    )


def target_drift(case: Case) -> tuple[float, float]:
    """Return the rates of the ascending node and of the argument of perigee of the target [rad/s].

    The rate of the node is 0 if the node is free, if the drift is `"none"`, or if the forces do not
    include J2. The rate of the argument of perigee is always 0, because its value applies at the
    arrival.
    """
    t = case.target
    if t.drift == "none" or not case.forces.j2:
        return 0.0, 0.0
    model = lunorbit.transfer.AveragedModel(
        mu=case.body.mu_km3_s2,
        thrust=1e-9,
        exhaust=1.0,
        j2=case.body.j2,
        radius=case.body.radius_km,
    )
    a, e, inclination = t.aimed(case.start)  # a free or ranged element: the start's, within it
    node, perigee = lunorbit.transfer.j2_rates(model, a, e, math.radians(inclination))
    del perigee  # the perigee is the arrival's
    return node if t.node_deg is not None else 0.0, 0.0


def _edelbaum_m_s(case: Case) -> float:
    a, _, inclination = case.target.aimed(case.start)
    di = math.radians(inclination - case.start.inclination_deg)
    dv, _ = lunorbit.transfer.edelbaum(case.body.mu_km3_s2, case.start.a_km, a, di)
    return dv * 1e3


def expected_delta_v_m_s(case: Case) -> float:
    """Return an estimate of the Δv before the design [m/s].

    The estimate contains Edelbaum's Δv between two circles with the semi-major axes of the start
    and the target. It also contains the Δv to change the eccentricity, approximately 0.65 v Δe.
    """
    a, e, _ = case.target.aimed(case.start)
    mean_speed = math.sqrt(case.body.mu_km3_s2 / (0.5 * (case.start.a_km + a)))
    eccentricity = 0.65 * mean_speed * abs(e - case.start.e) * 1e3
    return math.hypot(_edelbaum_m_s(case), eccentricity)


def light_share(case: Case) -> float:
    """Return the part of a revolution on the start orbit that is in sunlight.

    The result is 1 if the engine is also on in eclipses. The result is never less than 0.25,
    because luneor uses it to estimate the duration.
    """
    if not case.operations.shadowed:
        return 1.0
    setup = setup_of(case)
    model = with_fraction(setup.model, 1.0)
    rates = lunorbit.transfer.averaged_rates(model, setup.x0, np.array([1.0, 0.0, 0.0, 0.0, 0.0]))
    return min(1.0, max(0.25, -float(rates[5]) * model.exhaust / model.thrust))


def expected_duration_days(case: Case) -> float:
    """Return an estimate of the duration before the design [days].

    The estimate uses the rocket equation with `expected_delta_v_m_s`, the thrust fraction and
    `light_share`. If the objective has a duration, the function returns that duration.
    """
    sc = case.spacecraft
    c = sc.exhaust_km_s
    dv = expected_delta_v_m_s(case) * 1e-3
    thrusting = sc.mass_kg * c * (1.0 - math.exp(-dv / c)) / (sc.thrust_mn * 1e-6) / 86400.0
    return case.objective.duration_days or thrusting / (
        case.operations.thrust_fraction * light_share(case)
    )


def initial_intervals(case: Case) -> int:
    """Return the number of mesh intervals that luneor selects for the case.

    There is approximately one interval for two days of the expected duration. There are at least
    four intervals between two costate nodes.
    """
    days = expected_duration_days(case)
    per_node = max(4, math.ceil(days / 2.0 / (case.settings.nodes - 1)))
    return per_node * (case.settings.nodes - 1)


def _misses(
    setup: lunorbit.transfer.TransferSetup, t: lunorbit.transfer.CollocatedTransfer
) -> tuple[float, float, float]:
    """The law flown by the integrator against the collocation's end: a, e, i. Unknown (NaN) where
    the law cannot be flown (an early iterate of a solve that did not converge)."""
    try:
        fractions = t.fractions if len(t.fractions) else None
        flown = lunorbit.transfer.averaged_elements(
            lunorbit.transfer.law_end(setup, t.nodes, t.duration, fractions=fractions)
        )
    except lunorbit.Error:
        return math.nan, math.nan, math.nan
    end = lunorbit.transfer.averaged_elements(t.end)
    return (
        abs(flown["a"] - end["a"]) * 1e3,
        abs(flown["e"] - end["e"]),
        math.degrees(abs(flown["i"] - end["i"])),
    )


def _revolutions(times: np.ndarray, a_km: np.ndarray, mu: float) -> float:
    """The number of revolutions, the mean motion integrated by Simpson's rule on the
    collocation's points (mesh points and midpoints alternate)."""
    n = np.sqrt(mu / a_km**3)
    h = times[2::2] - times[:-2:2]
    turns = np.sum(h / 6.0 * (n[:-2:2] + 4.0 * n[1::2] + n[2::2]))
    return float(turns / (2.0 * math.pi))


def _settled(case: Case) -> tuple[Case, tuple[str, ...]]:
    """The case as solved, and notes on the choices made for it. From a circular start, every
    argument of perigee of an eccentric target costs the same (J2 turns the perigee uniformly): the
    optimum is a circle of points, which no solver converges on, so one is taken. About the Moon,
    where the engine is too strong a share of the gravity at the start for the average to hold
    (`switch_on_eccentricity`), a note says so."""
    notes: list[str] = []
    t = case.target
    if t.e is not None and t.e > 0.0 and t.argument_of_perigee_deg is None and case.start.e == 0.0:
        notes.append(
            "The start orbit is circular, so all the arguments of perigee of the target cost the "
            "same. The design uses an argument of perigee of 0°. To use a different one, set "
            "target.argument_of_perigee."
        )
        case = replace(case, target=replace(t, argument_of_perigee_deg=0.0))
    seed = switch_on_eccentricity(case)
    if case.about_moon and seed > SWITCH_ON_LIMIT:
        notes.append(
            "At the apolune of the start orbit, the acceleration of the thrust is "
            f"{seed / 2.0:.2%} of the gravity of the Moon. When the engine starts there, the orbit "
            f"gets an eccentricity of approximately {seed:.3f}. The averaged design does not "
            "include this eccentricity. On an inclined orbit, the gravity of the Earth then "
            "increases it. Solve the transfer again in the full dynamics (flight.resolve), or use "
            "a lower start orbit."
        )
    return case, tuple(notes)


#: Above this switch-on eccentricity (2 F / (m g) at the start's apolune) a design about the Moon
#: notes that its law flown leaves it (at 0.0031, from 5000 km at 0.3 mm/s^2, the flight ends with
#: a mean e of 0.007 and the re-solve converges; at 0.0078, from 8000 km, with 0.025; at 0.028,
#: from 15000 km, with 0.15).
SWITCH_ON_LIMIT = 5e-3


def switch_on_eccentricity(case: Case) -> float:
    """Return the eccentricity that the orbit gets when the engine starts.

    It is 2 F / (m g) at the apogee of the start orbit, with the thrust F, the mass m and the local
    gravity g. The averaged design does not include this eccentricity. About the Moon, if it is more
    than 0.005, luneor adds a note to the transfer.
    """
    o, sc = case.start, case.spacecraft
    r = o.a_km * (1.0 + o.e)
    gravity = case.body.mu_km3_s2 / (r * r)  # km/s^2
    return 2.0 * sc.thrust_mn * 1e-6 / sc.mass_kg / gravity


def _history(case: Case, t: lunorbit.transfer.CollocatedTransfer) -> History:
    elements = [lunorbit.transfer.averaged_elements(x) for x in t.states]
    a = np.array([el["a"] for el in elements])
    e = np.array([el["e"] for el in elements])
    inclination = np.degrees([el["i"] for el in elements])
    # The node is undefined on an equatorial orbit, the argument of perigee on a circular one too.
    equatorial = inclination < 1e-4
    node = np.where(equatorial, np.nan, np.degrees(np.unwrap([el["raan"] for el in elements])))
    argp = np.array([el["aop"] for el in elements])
    argp = np.where((e < 1e-9) | equatorial, np.nan, np.degrees(np.mod(argp, 2.0 * math.pi)))
    r = case.body.radius_km
    return History(
        t_days=t.times / 86400.0,
        a_km=a,
        e=e,
        inclination_deg=inclination,
        node_deg=node,
        argument_of_perigee_deg=argp,
        perigee_altitude_km=a * (1.0 - e) - r,
        apogee_altitude_km=a * (1.0 + e) - r,
        mass_kg=t.states[:, 5].copy(),
    )


def _without_the_sun(
    case: Case,
    setup: lunorbit.transfer.TransferSetup,
    intervals: int,
    progress: Callable[[str], None] | None,
    log: Log,
    stage: str,
) -> dict:
    """The design without the Sun's line held off, as the first guess of the design with it (from a
    cold start its rows stall on a GTO, where the law's near-radial stretch has to turn around the
    Sun's line). A free start node found here is where the next solve starts."""
    s = case.settings
    setup.path = [c for c in path_constraints(case) if c.function != "sun_angle"]
    if progress is not None:
        progress(f"solving on {intervals} intervals without the Sun exclusion, as the first guess")
    heard = log.begin(f"{stage}{intervals} intervals, without the Sun exclusion", intervals, case)
    try:
        t = lunorbit.transfer.collocated_transfer(
            setup,
            intervals=intervals,
            threads=s.threads,
            max_iterations=s.max_iterations,
            max_seconds=s.time_limit_s,
            progress=heard,
            device=s.device,
        )
    except lunorbit.Error as e:
        raise DesignError(f"{case.name}: {e}") from e
    finally:
        setup.path = path_constraints(case)
    log.end(bool(t.converged), bool(t.met), t.stop)
    if setup.start is not None:
        setup.x0 = np.asarray(t.states[0], dtype=float)
    return _guess_of(t)


def _guess_of(t: lunorbit.transfer.CollocatedTransfer) -> dict:
    """A solved transfer as the first guess of the next solve (a refined mesh): its law's nodes,
    its duration and its free fractions, with the trust region closed (lunorbit's warm solve opens
    it, which suits a neighbouring problem's optimum, not a coarser mesh's)."""
    fractions = np.asarray(t.fractions, dtype=float)
    return {
        "guess_nodes": np.asarray(t.nodes, dtype=float),
        "guess_duration": float(t.duration),
        "guess_fractions": fractions if len(fractions) else None,
        "warm": False,
    }


def _diagnosis_dict(d: Diagnosis) -> dict:
    out = asdict(d)
    for key, value in out.items():
        if isinstance(value, tuple):
            out[key] = list(value)
    return out


def _any_start_node(case: Case, progress: Callable[[str], None] | None, log: Log) -> Transfer:
    """The start's node free and the target's too: J2, J3 and the drag turn every plane about the
    pole alike, so every start node costs the same; the Sun and the Moon make it differ, though
    little (2e-5 of the reference raise's duration between 0° and 30°). 0° is taken."""
    t = _solve(replace(case, start=replace(case.start, node_deg=0.0)), progress, log)
    f = case.forces
    note = (
        "The ascending nodes of the start and of the target are both free. All the start nodes "
        "cost the same, so the design uses 0°."
    )
    if f.sun or f.moon:
        note = (
            "The ascending nodes of the start and of the target are both free. All the start nodes "
            "cost almost the same, so the design uses 0°. Only the Sun and the Moon make a small "
            "difference."
        )
    return replace(t, notes=(*t.notes, note), start_node_free=True)


def fastest(case: Case) -> Transfer:
    """Design the fastest transfer.

    Arguments:
        case: The case. Its objective must be the time.

    Returns:
        The transfer. Make sure that `converged` and `met` are `True`.

    Raises:
        DesignError: The objective of the case is the propellant, or the solver failed.

    Example:
        transfer = design.fastest(design.read_case("cases/gto-geo.yaml"))
        print(transfer.summary())
    """
    if case.objective.minimise != "time":
        raise DesignError(
            f"{case.name}: the objective is the least propellant. Use design.solve in place of "
            "design.fastest."
        )
    return solve(case)


def solve(
    case: Case,
    progress: Callable[[str], None] | None = None,
    iterations: Callable[[Solve, Iteration], None] | None = None,
    attitudes: Callable[[attitude_.PointSolve, int], None] | None = None,
) -> Transfer:
    """Design the transfer for the objective of the case.

    Arguments:
        case: The case.
        progress: A function that luneor calls at the start of each stage, with a text such as
            `"solving on 45 intervals"`.
        iterations: A function that luneor calls after each iteration of the solver. Its arguments
            are the `Solve` and the `Iteration`.
        attitudes: A function that luneor calls each time that the attitude at one point is
            complete. Its arguments are the `luneor.attitude.PointSolve` and the number of points.

    Returns:
        The transfer. If the solver stops before it converges, the function does not raise an error.
        Make sure that `converged` and `met` are `True`.

    Raises:
        DesignError: The design is not possible, or the solver failed.

    Example:
        transfer = design.solve(case)
        if not (transfer.converged and transfer.met):
            print(transfer.stop)
            print(transfer.diagnosis.text)

    Notes:
        With `Attitude.option` set to `"joint"`, `attitudes` receives the first guess: the attitude
        at each point of the transfer without the joint solution. The transfer does not keep these
        records.
    """
    log = Log(iterations, attitudes)
    t = _solve(case, progress, log)
    return replace(t, solves=tuple(log.solves))


def _solve(
    case: Case, progress: Callable[[str], None] | None, log: Log, stage: str = ""
) -> Transfer:
    if case.start.node_deg is None and case.target.node_deg is None:
        return _any_start_node(case, progress, log)
    solved, notes = _settled(case)
    s = solved.settings
    if s.nodes < 2:
        raise DesignError(f"{case.name}: settings.nodes is {s.nodes}. It must be at least 2.")
    try:
        setup = setup_of(solved)
    except lunorbit.Error as e:
        raise DesignError(f"{case.name}: {e}") from e
    intervals = s.intervals or initial_intervals(solved)
    refinements = 0
    guess = {}
    if solved.operations.excluding:
        guess = _without_the_sun(solved, setup, intervals, progress, log, stage)
    while True:
        refined = ", the mesh refined" if refinements else ""
        if progress is not None:
            progress(f"solving on {intervals} intervals{refined}")
        heard = log.begin(f"{stage}{intervals} intervals{refined}", intervals, solved)
        try:
            t = lunorbit.transfer.collocated_transfer(
                setup,
                intervals=intervals,
                threads=s.threads,
                max_iterations=s.max_iterations,
                max_seconds=s.time_limit_s,
                progress=heard,
                diagnosis=True,
                device=s.device,
                place_rounds=s.place_rounds if solved.operations.excluding else 0,
                **guess,
            )
        except lunorbit.Error as e:
            raise DesignError(f"{case.name}: {e}") from e
        log.end(bool(t.converged), bool(t.met), t.stop)
        if setup.start is not None:  # the start found: the law flown and a refined mesh start there
            setup.x0 = np.asarray(t.states[0], dtype=float)
        miss_a, miss_e, miss_i = _misses(setup, t)
        excursions = _path_excursions(solved, t.path_excursions)
        accurate = (
            miss_a <= s.mesh_tolerance_a_m
            and miss_e <= s.mesh_tolerance_e
            and miss_i <= s.mesh_tolerance_inclination_deg
            and _path_held(solved, excursions)
        )
        if accurate or not s.refine or refinements == 3 or not t.met:
            break
        intervals *= 2
        refinements += 1
        guess = _guess_of(
            t
        )  # a refined mesh starts from the coarser one's law, duration and fractions
    if solved.operations.excluding:
        notes = (*notes, _sun_places(solved, setup, t))
    profile = None
    if solved.attitude is not None:
        t, profile, (miss_a, miss_e, miss_i), excursions = _attitude(
            solved, setup, t, intervals, progress, log, stage, (miss_a, miss_e, miss_i), excursions
        )
    free = case.start.node_deg is None
    if free:  # found by the solve, against the target's plane drifting to the arrival
        x = t.states[0]
        node = math.degrees(math.atan2(x[4], x[3])) % 360.0
        solved = replace(solved, start=replace(solved.start, node_deg=node))
        notes = (
            *notes,
            "The ascending node of the start is free. The design found a node of "
            f"{node:.4f}° at the start. With this node, the transfer reaches the plane of the "
            "target at the arrival.",
        )
    if solved.operations.excluding and not t.met:
        notes = (
            *notes,
            "The design cannot keep the thrust away from the Sun line. Use more costate nodes "
            "(settings.nodes), so that the thrust law can turn around this line. A transfer from a "
            "GTO needs approximately 10 nodes.",
        )
    history = _history(solved, t)
    law = Law(
        t_days=np.linspace(0.0, t.duration / 86400.0, t.nodes.shape[0]), costates=t.nodes.copy()
    )
    given = (solved.target.a_km, solved.target.e, solved.target.inclination_deg)
    circles = solved.start.e == 0.0 and solved.target.e == 0.0 and None not in given
    return Transfer(
        case=solved,
        duration_days=t.duration / 86400.0,
        delta_v_m_s=t.delta_v * 1e3,
        propellant_kg=t.propellant,
        revolutions=_revolutions(t.times, history.a_km, solved.body.mu_km3_s2),
        edelbaum_delta_v_m_s=_edelbaum_m_s(solved) if circles else None,
        converged=bool(t.converged),
        met=bool(t.met),
        iterations=t.iterations,
        stop=t.stop,
        history=history,
        law=law,
        accuracy=Accuracy(intervals, miss_a, miss_e, miss_i, refinements),
        notes=notes,
        thrust=_profile(setup, t, law)
        if solved.coasting or solved.operations.shadowed or solved.operations.excluding
        else None,
        fractions=np.asarray(t.fractions, dtype=float).copy(),
        diagnosis=None if t.diagnosis is None else Diagnosis.of(t.diagnosis),
        start_node_free=free,
        perigee_chosen=case.target.argument_of_perigee_deg is None
        and solved.target.argument_of_perigee_deg is not None,
        path_excursions=excursions,
        attitude=profile,
    )


def _attitude(
    case: Case, setup, t, intervals: int, progress, log: Log, stage: str, misses, excursions
):
    """The case's attitude: the profile on the designed transfer, or the transfer and the attitude
    designed together on the final mesh (which then replaces the transfer). Returns the transfer,
    the profile, the law flown's misses and the path's excursions."""
    a = case.attitude
    if progress is not None:
        count = len(attitude_.kept(int(t.states.shape[0]), a.points))
        points = f", {count} points" if a.option == "profile" else ""
        progress(f"the attitude along the transfer ({a.option}{points})")
    s = case.settings
    try:
        if a.option == "profile":
            profile = attitude_.profile(
                a, setup, t, s.threads, log.attitudes, s.max_iterations, s.time_limit_s
            )
            return t, profile, misses, excursions
        heard = log.begin(f"{stage}{intervals} intervals with the attitude", intervals, case)
        r, profile = attitude_.joint(
            a,
            setup,
            intervals,
            s.threads,
            s.time_limit_s,
            heard,
            device=s.device,
            first=log.attitudes,
            days=np.asarray(t.times, dtype=float) / 86400.0,
            max_iterations=s.max_iterations,
        )
        log.end(bool(r.converged), bool(r.met), r.stop)
    except lunorbit.Error as e:
        raise DesignError(f"{case.name}: luneor cannot solve the attitude: {e}") from e
    joined = r.transfer
    return joined, profile, _misses(setup, joined), _path_excursions(case, joined.path_excursions)
