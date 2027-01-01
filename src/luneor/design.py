# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The design tool: the fastest many-revolution low-thrust transfer between two orbits.

A transfer is designed on orbit-averaged dynamics (the mean elements over each revolution, J2's
secular rates) by lunorbit's collocation on its sparse SQP (lunorbit spec 0028 increment 4). The
thrust is on throughout and its direction follows the primer vector of five costates given at nodes
in time, so the answer is both a transfer and the law that flies it. Either orbit may be eccentric.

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

Orbits are mean elements. In Python the names carry the units (`a_km`, `thrust_mn`); in a case
file the values do (`apogee_altitude: 35786 km`, `thrust: 300 mN`, lunorbit's unit grammar).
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
    """A case the tool cannot design: the reason is in the message."""


def _from_altitudes(perigee_km: float, apogee_km: float, body: Body) -> tuple[float, float]:
    """The semi-major axis and the eccentricity of an orbit's perigee and apogee altitudes."""
    if not 0.0 < perigee_km <= apogee_km:
        raise ValueError(
            f"perigee {perigee_km} km and apogee {apogee_km} km: 0 < perigee <= apogee"
        )
    rp, ra = body.radius_km + perigee_km, body.radius_km + apogee_km
    return 0.5 * (rp + ra), (ra - rp) / (ra + rp)


@dataclass(frozen=True)
class Orbit:
    """An orbit's mean elements: the semi-major axis [km], the eccentricity, and the inclination,
    the node (right ascension of the ascending node) and the argument of perigee [deg]. The start's
    node may be free (None): the design chooses it, the launcher's to deliver (`solve`)."""

    a_km: float
    e: float = 0.0
    inclination_deg: float = 0.0
    node_deg: float | None = 0.0
    argument_of_perigee_deg: float = 0.0

    @classmethod
    def circular(
        cls, altitude_km: float, inclination_deg: float, node_deg: float = 0.0, body: Body = EARTH
    ) -> Orbit:
        """A circular orbit at an altitude above the body's equatorial radius."""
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
        """An orbit of perigee and apogee altitudes, such as a GTO of 250 x 35786 km."""
        a, e = _from_altitudes(perigee_altitude_km, apogee_altitude_km, body)
        return cls(a, e, inclination_deg, node_deg, argument_of_perigee_deg)

    def altitudes_km(self, body: Body = EARTH) -> tuple[float, float]:
        """The perigee's and the apogee's altitudes."""
        return self.a_km * (1 - self.e) - body.radius_km, self.a_km * (1 + self.e) - body.radius_km


@dataclass(frozen=True)
class Range:
    """An element's range (lunorbit spec 0028 (58)): its minimum and maximum, either None where
    open."""

    minimum: float | None = None
    maximum: float | None = None

    def clamp(self, value: float) -> float:
        """The value within the range."""
        if self.minimum is not None:
            value = max(value, self.minimum)
        if self.maximum is not None:
            value = min(value, self.maximum)
        return value


@dataclass(frozen=True)
class PathConstraints:
    """Path constraints (lunorbit spec 0028 (82), (83)): each a range held at every
    point of the collocation's mesh, None where not bounded. On the mean elements, as the averaged
    state's: the osculating perigee dips below the mean one by the short-period terms (kilometres in
    LEO), a margin the case states. The mesh is refined until they hold between the points too,
    within the mesh tolerances (the altitudes and a within the semi-major axis's)."""

    perigee_altitude_km: Range | None = None
    apogee_altitude_km: Range | None = None
    semi_major_axis_km: Range | None = None
    eccentricity: Range | None = None
    inclination_deg: Range | None = None

    #: The case file's key, the attribute, lunorbit's function: in the file's order.
    KEYS = (
        ("perigee_altitude", "perigee_altitude_km", "perigee_radius"),
        ("apogee_altitude", "apogee_altitude_km", "apogee_radius"),
        ("semi_major_axis", "semi_major_axis_km", "semi_major_axis"),
        ("eccentricity", "eccentricity", "eccentricity"),
        ("inclination", "inclination_deg", "inclination"),
    )

    def bounded(self) -> tuple[tuple[str, Range], ...]:
        """The constraints given, (case key, range), in the file's order."""
        out = []
        for key, attribute, _ in self.KEYS:
            r = getattr(self, attribute)
            if r is not None:
                out.append((key, r))
        return tuple(out)


@dataclass(frozen=True)
class Target:
    """The target's mean semi-major axis [km], inclination [deg] and eccentricity, each with a
    tolerance; its argument of perigee and node [deg] where given, else free (None). The phase is
    free. An equatorial target has no node: its argument of perigee is the longitude of perigee.

    The node is the target plane's at the start. With `drift` "j2" (the default, where the forces
    have J2) it moves at the target orbit's own J2 rate over the transfer, as a real plane does, so
    that an arrival later meets the plane where it has gone (lunorbit spec 0028 (39)); "none" keeps
    it fixed. The argument of perigee is the arrival's: a frozen-eccentricity orbit holds its
    perigee, J3 balancing J2, which the averaged dynamics do not carry yet.

    The semi-major axis, the inclination and the eccentricity may each be free (None) or within a
    range (None, and its `Range`) in place of a value (lunorbit spec 0028 (58)): the design chooses
    them. Where a value is needed before the design (the estimates, J2's drift), `aimed` gives the
    start's, within the range."""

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
        """The target's a [km], e and inclination [deg], each the start's where free and within
        its range where it has one (lunorbit's first guess aims the same way)."""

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
            raise ValueError(f"drift '{self.drift}': j2 or none")

    @classmethod
    def circular(
        cls,
        altitude_km: float,
        inclination_deg: float,
        node_deg: float | None = None,
        body: Body = EARTH,
    ) -> Target:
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
        a, e = _from_altitudes(perigee_altitude_km, apogee_altitude_km, body)
        return cls(a, inclination_deg, e, argument_of_perigee_deg, node_deg)


@dataclass(frozen=True)
class Spacecraft:
    """The mass at the start [kg], and the engine's constant thrust [mN] and specific impulse
    [s]."""

    mass_kg: float
    thrust_mn: float
    isp_s: float

    @property
    def exhaust_km_s(self) -> float:
        return G0_KM_S2 * self.isp_s


#: Where the coasts of a thrust fraction go (lunorbit spec 0028 (30)).
PLACEMENTS = tables.PLACEMENTS
ECLIPSES = tables.ECLIPSES  # not "off": YAML 1.1 reads it as false
DEVICES = tables.DEVICES


@dataclass(frozen=True)
class Operations:
    """How the thrust is flown over each revolution.

    thrust_fraction: the share of each revolution's time the engine thrusts (1: on throughout).
        Below one the thrust comes in arcs, the coasts placed by `coasts`.
    coasts: "nodes" (the default): thrust arcs centred on the orbit's nodes, the coasts at the
        antinodes, where a turn gains least: two arcs a revolution. "effectivity": the coasts where
        the thrust is least effective (the optimal placement; for eccentric orbits: near circular
        ones it makes the solver ill-conditioned, lunorbit spec 0028 test 30).
    eclipses: "coast" (the default): the engine off in the Earth's shadow
        (lunorbit spec 0028 (74) to (78)), the Sun's place at the start's epoch; the thrust fraction
        is the share of the time in the light. "thrust": the engine thrusts through the shadow.
    sun_exclusion_deg: the thrust's line held at least this angle off the Sun's line, towards the
        Sun or away from it, wherever the engine thrusts (lunorbit spec 0028 (88) to (90), a path
        constraint over each mesh point's revolution and places inside each interval; 10 deg
        the usual); 0: none.
    """

    thrust_fraction: float = 1.0
    coasts: str = "nodes"
    thrust_fraction_min: float = 0.05
    thrust_fraction_max: float = 0.95
    eclipses: str = "coast"
    sun_exclusion_deg: float = 0.0

    def __post_init__(self) -> None:
        if not 0.0 < self.thrust_fraction <= 1.0:
            raise ValueError(f"thrust fraction {self.thrust_fraction}: in (0, 1]")
        if self.coasts not in PLACEMENTS:
            raise ValueError(f"coasts '{self.coasts}': one of {', '.join(PLACEMENTS)}")
        if self.eclipses not in ECLIPSES:
            raise ValueError(f"eclipses '{self.eclipses}': one of {', '.join(ECLIPSES)}")
        if not 0.0 < self.thrust_fraction_min <= self.thrust_fraction_max < 1.0:
            raise ValueError(
                f"thrust fraction bounds {self.thrust_fraction_min} to {self.thrust_fraction_max}: "
                "within (0, 1), the lower not above the upper"
            )
        if not 0.0 <= self.sun_exclusion_deg <= 60.0:
            raise ValueError(f"Sun exclusion {self.sun_exclusion_deg} deg: within [0, 60]")

    @property
    def coasting(self) -> bool:
        return self.thrust_fraction < 1.0

    @property
    def shadowed(self) -> bool:
        """The engine off in the Earth's shadow."""
        return self.eclipses == "coast"

    @property
    def excluding(self) -> bool:
        """The thrust's line held off the Sun's."""
        return self.sun_exclusion_deg > 0.0


@dataclass(frozen=True)
class Objective:
    """What the design minimises.

    minimise: "time" (the default): the fastest transfer at the operations' thrust fraction, the
        arrival free. "propellant": the least propellant for a given duration (lunorbit spec 0028
        (36) to (38)), the thrust fraction free within the operations' bounds, so that the arrival
        is kept (the replan of a fixed arrival).
    duration_days: the given duration (with "propellant").
    fraction: with "propellant": one per law node ("nodes", the default), free to vary along the
        transfer, or "one" fraction for the whole transfer (an operator's "from now on, 83 %").
    """

    minimise: str = "time"
    duration_days: float | None = None
    fraction: str = "nodes"

    def __post_init__(self) -> None:
        if self.minimise not in ("time", "propellant"):
            raise ValueError(f"minimise '{self.minimise}': time or propellant")
        if self.fraction not in ("one", "nodes"):
            raise ValueError(f"fraction '{self.fraction}': one or nodes")
        given = self.duration_days is not None
        if given != (self.minimise == "propellant"):
            raise ValueError("a duration with the least propellant, and only with it")
        if given and not self.duration_days > 0.0:
            raise ValueError(f"duration {self.duration_days} days: positive")


@dataclass(frozen=True)
class Drag:
    """Drag in the averaged dynamics (lunorbit spec 0028 (69)): the spacecraft's c_D and area, and
    an exponential atmosphere rotating with the body (by default the full model's,
    `models/full.yaml`:
    6.967e-13 kg/m^3 at 500 km, a scale height of 63.822 km)."""

    cd: float
    area_m2: float
    reference_height_km: float = 500.0
    reference_density_kg_m3: float = 6.967e-13
    scale_height_km: float = 63.822


@dataclass(frozen=True)
class Forces:
    """What the averaged dynamics include besides the central body: J2's secular rates, and
    averaged numerically (lunorbit spec 0028 (67) to (71)) J3, drag, the Sun and the Moon (their
    places by lunorbit's low-precision series at the transfer's epoch, `Case.start_epoch`)."""

    j2: bool = True
    j3: bool = False
    drag: Drag | None = None
    sun: bool = False
    moon: bool = False  # about the Earth
    earth: bool = False  # about the Moon


@dataclass(frozen=True)
class Settings:
    """How the transfer is solved.

    nodes: the costate nodes, uniform in time (the law's freedom).
    intervals: the collocation's mesh, a multiple of nodes - 1; None chooses it from the expected
        duration (about two days an interval, at least four per node interval) and refines it.
    refine: double the mesh until the law flown by an integrator arrives where the collocation says
        within the mesh tolerances (at most three times): the transcription's error, measured. By
        default 100 m in a, 1e-5 in e and 0.001 deg in i, well below what the averaged model itself
        misses by against a flight in a full model (hundreds of metres): a tenth of the target's
        tolerances refined a 139-day transfer to 288 intervals for 15 s of its duration.
    samples: points over a revolution in the averaging; None: 64 with the thrust on throughout, 256
        with coasts (the switch needs them, lunorbit spec 0028 test 29).
    switch_width: the coasts' switch, smoothed over this share of its score's spread (lunorbit spec
    0028
        (32); the bias falls as its square, test 28).
    threads: 0 uses every core.
    device: where the collocation's points' partials and curvature are computed: "cpu" (the
        threads) or "gpu" (a CUDA device: lunorbit's wheel with CUDA, lunorbit spec 0029 increments
        2 and 5), every transfer but the attitude designed with it with coasts. The KKT system,
        the line search and the law flown stay on the CPU.
    time_limit_s: each solve's time limit (LUNOPT's `max_seconds`): the solver
    stops
        at the first iteration begun after it and answers with the best point met that meets the
        target, where the last does not or is worse (its stop `time`); None: no limit.
    place_rounds: with a Sun exclusion, the rounds of places added where the thrust's line crosses
        into it between the places it is held at (lunorbit spec 0028 (92)): it is held first at the
        law's nodes, and each round adds the worst sixteenth of each interval where it is crossed
        and solves again from the answer; 0: the nodes alone. (Held at every point from the start,
        a GTO to GEO at 15 deg stalled infeasible; from the nodes in 8 rounds it converges.)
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
    """How the design is solved again in its flight's model by multiple shooting
    (`luneor.resolved`, lunorbit spec 0030).

    segment_days: the segments' length (their inner boundaries fixed at the first guess's epochs).
    stages: the target approached in that many steps from where the first guess arrives (a real
        gravity field moves it off the target), each solved for the target alone, then the fastest.
    max_iterations, time_limit_s: the solve's limits (no time limit: none).
    rtol: the flights' tolerance, relative and absolute.
    """

    segment_days: float = 1.0
    stages: int = 8
    max_iterations: int = 200
    time_limit_s: float | None = None
    rtol: float = 1e-11


@dataclass(frozen=True)
class Flight:
    """Where the designed law is flown (`luneor.flown`).

    model: "j2" (the central body's point mass and J2, built in, no data files), or the path of an
        lunorbit model file (its span and the spacecraft's mass are set for the flight).
    epoch: the start, in TDB ("2027-01-01T00:00:00 TDB"): where the Earth's orientation and the
        Sun and the Moon are.
    true_longitude_deg: where on the start orbit the thrust starts (the osculating true longitude,
        node + argument of perigee + true anomaly).
    dynamics, axes: where the model file is a universe of lunorbit's (`kind: universe`): the one
        of its dynamics that is the model (none: its first about the body) and its axes that are
        the transfer's frame, taken at the start (none: its equator of the body).
    """

    model: str = BUILT_IN_MODEL
    epoch: str = "2027-01-01T00:00:00 TDB"
    true_longitude_deg: float = 0.0
    resolve: Resolve | None = None  # the design solved again in this model (`resolved`)
    dynamics: str | None = None
    axes: str | None = None


@dataclass(frozen=True)
class Case:
    """A transfer to design, and where its law is flown (None: it is not)."""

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
    #: The transfer's start (TDB): where the Sun and the Moon are; None: the flight's, or 2027.
    epoch: str | None = None
    path: PathConstraints = field(default_factory=PathConstraints)
    #: The attitude along the transfer (lunorbit spec 0029; `luneor.attitude`); None: none.
    attitude: attitude_.Attitude | None = None
    #: About the Moon, the transfer's frame (the Moon's equator at the start, lunorbit spec 0041
    #: (7)) as rows in ICRF; None: about the Earth, ICRF's axes.
    frame: tuple[tuple[float, float, float], ...] | None = None

    @property
    def about_moon(self) -> bool:
        return self.body.name == "Moon"

    @property
    def start_epoch(self) -> str:
        """The transfer's start (TDB): the case's, else its flight's, else 2027-01-01."""
        return self.epoch or (self.flight.epoch if self.flight else Flight.epoch)

    @property
    def coasting(self) -> bool:
        """The thrust off for part of each revolution: a fraction below one, or a free one."""
        return self.operations.coasting or self.objective.minimise == "propellant"

    @property
    def samples(self) -> int:
        """The points over a revolution: the settings', else 64, or 256 with coasts or eclipses (the
        shadow's edge resolved within 1e-3 of a revolution, lunorbit spec 0028 test 59) or with the
        Sun's line held off (its constraint the largest alignment over these points)."""
        if self.settings.samples is not None:
            return self.settings.samples
        o = self.operations
        return 256 if self.coasting or o.shadowed or o.excluding else 64


@dataclass(frozen=True)
class History:
    """The mean elements and the mass along the transfer, at the collocation's points. The node is
    NaN where the orbit is equatorial (below 1e-4 degrees), the argument of perigee also where it is
    circular (below 1e-9 of eccentricity)."""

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
    """The thrust law: the unit costates of (ln p, f, g, h, k) at the nodes' times, linear between
    them; the thrust's direction at each point of an orbit is their primer vector."""

    t_days: np.ndarray
    costates: np.ndarray  # nodes x 5

    NAMES = ("ln p", "f", "g", "h", "k")


@dataclass(frozen=True)
class ThrustProfile:
    """The thrust over a revolution with coasts (lunorbit spec 0028 (30)) or eclipses (74) at the
    start, the middle and the end of the transfer: the throttle (0 coasting or in the shadow, 1
    thrusting, smoothed between: the switch times the light) against the argument of latitude (the
    true longitude on an equatorial orbit), and the arcs counted."""

    t_days: tuple[float, float, float]
    angle: str  # "argument of latitude" or "true longitude"
    angle_deg: np.ndarray  # points
    throttle: np.ndarray  # 3 x points
    arcs: tuple[int, int, int]

    LABELS = ("start", "middle", "end")


def _arcs(throttle: np.ndarray) -> int:
    """The thrust arcs of a revolution: the switch's rises through one half, all the way round."""
    on = throttle >= 0.5
    return int(np.sum(~on & np.roll(on, -1)))


def with_fraction(
    model: lunorbit.transfer.AveragedModel, fraction: float
) -> lunorbit.transfer.AveragedModel:
    """The averaged model with another thrust fraction (its forces and pointing kept)."""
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
    """The transcription's error: the law flown by an integrator against the collocation's end
    (NaN where the law could not be flown)."""

    intervals: int
    miss_a_m: float
    miss_e: float
    miss_inclination_deg: float
    refinements: int


@dataclass(frozen=True)
class Iteration:
    """One iteration of lunorbit's SQP, as it reports it (spec 0028 revision 14): the point's
    objective (`value` in the case's terms: the duration in days, or the final mass in kg), its
    infeasibility (the largest constraint's violation over its tolerance: 1 or less is met) and
    stationarity (relative: 1e-6 or less is optimal); the step from it (its length in the
    unknowns' scales, `alpha` the share the line search took, 0 on the last row), `taken` (how the
    filter took the step: "f" for the objective, "h" for the violation, "" none), the KKT system's
    regularisation, whether the Hessian was evaluated anew; the evaluations so far and the seconds
    since the solve began; `mode` ("restoration": an iteration of the feasibility restoration,
    "fallback": of the feasibility fallback, "" otherwise). `solve`: which of the design's
    solves."""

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
        """The iteration's line of the log, under HEADING (lunorbit's own format)."""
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
        """The iteration's row of iterations.csv (the Hessian's flag as 1 or 0)."""
        return [
            int(v) if isinstance(v, bool) else v for v in (getattr(self, n) for n in self.COLUMNS)
        ]


@dataclass(frozen=True)
class Solve:
    """One solve of the design's: what it was (`label`), its mesh, the quantity its objective is
    (`value` of its iterations), its iterations, whether it converged and met the target, and why
    the solver stopped (`stop`, LUNOPT's: "converged"; "feasible", not converged but at the best
    point met that meets the target; "time", the time limit; "iterations", "stalled",
    "infeasible"; "" while it runs)."""

    label: str
    intervals: int
    quantity: str
    iterations: tuple[Iteration, ...]
    converged: bool
    met: bool
    stop: str = ""


@dataclass(frozen=True)
class Diagnosis:
    """What holds the last solve back, at its last point (lunorbit's diagnosis, spec 0028 (53)): the
    families of constraints and unknowns; the constraints violated (the worst first) and priced
    (the highest first: the prohibitive ones; a price is the objective's change were the
    constraint's target moved by its tolerance); the unknowns held at a bound, and those whose
    stationarity fails most; the constraints' Jacobian's rank, the constraints it finds dependent,
    the unknowns nothing depends on. `text`: lunorbit's account of it, for a log."""

    text: str
    least_squares: bool  # the multipliers the least-squares ones (a solve that stopped)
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
    """The solves of a design as they run: each iteration handed to `listener` as it ends (the
    command line's log), the solves kept for the transfer; each attitude point's
    solve handed to `attitudes` as it ends, with the number of points (the profile's, or each point
    alone before the joint solve)."""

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
        """A solve begins: the callable to hand lunorbit as its `progress`."""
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
        """The solve running (its iterations so far)."""
        return Solve(self._label, self._intervals, self._quantity, tuple(self._rows), False, False)

    def end(self, converged: bool, met: bool, stop: str = "") -> None:
        self.solves.append(replace(self.current(), converged=converged, met=met, stop=stop))


@dataclass(frozen=True)
class Transfer:
    """A designed transfer: the numbers, the history, the law, the solver's report, and notes on
    choices the tool made for the case."""

    case: Case
    duration_days: float
    delta_v_m_s: float
    propellant_kg: float
    revolutions: float
    edelbaum_delta_v_m_s: float | None  # between circles only
    converged: bool
    met: bool
    iterations: int
    history: History
    law: Law
    accuracy: Accuracy
    notes: tuple[str, ...] = ()
    thrust: ThrustProfile | None = None  # with coasts only
    fractions: np.ndarray = field(default_factory=lambda: np.zeros(0))  # the free fractions found
    start_node_free: bool = False  # the start's node chosen by the design (the case's was free)
    #: The target's argument of perigee taken as 0° by the design (the case's free, from a circle).
    perigee_chosen: bool = False
    solves: tuple[Solve, ...] = ()  # the solver's log, every solve of the design's in turn
    diagnosis: Diagnosis | None = None  # what holds the last solve back, at its last point
    stop: str = ""  # why the last solve's solver stopped (`Solve.stop`)
    #: The path constraints' worst excursions between the points (case key, km; e; deg), 0: none.
    path_excursions: tuple[tuple[str, float], ...] = ()
    #: The attitude along the transfer, where the case asks for it.
    attitude: attitude_.Profile | None = None

    def fraction_at(self, t_days: float) -> float:
        """The thrust fraction at a time: the free one found (linear between the law's nodes), else
        the operations'."""
        f = self.fractions
        if len(f) == 0:
            return self.case.operations.thrust_fraction
        if len(f) == 1:
            return float(f[0])
        return float(np.interp(t_days, self.law.t_days, f))

    @property
    def final_mass_kg(self) -> float:
        return self.case.spacecraft.mass_kg - self.propellant_kg

    def summary(self) -> str:
        status = "converged" if self.converged else "NOT converged (the numbers are not an optimum)"
        if self.met and self.stop == "time":
            status = (
                "stopped by the time limit at the best point met that meets the target (not an "
                "optimum)"
            )
        elif self.met and self.stop == "feasible":
            status = "NOT converged: the best point met that meets the target (not an optimum)"
        if not self.met:
            status = "the target NOT reached"
        h = self.history
        edelbaum = (
            f"; Edelbaum's Δv {self.edelbaum_delta_v_m_s:.3f} m/s"
            if self.edelbaum_delta_v_m_s is not None
            else ""
        )
        coasting = ""
        o = self.case.operations
        if self.thrust is not None and self.case.coasting:
            where = "at the antinodes" if o.coasts == "nodes" else "where least effective"
            arcs = "/".join(str(a) for a in sorted(set(self.thrust.arcs)))
            share = "the time in the light" if o.shadowed else "each revolution"
            coasting = (
                f"thrust {self.fraction_text()} of {share} ({arcs} arcs, the coasts {where}); "
            )
        if o.shadowed:
            coasting += "the engine off in eclipses; "
        if o.excluding:
            coasting += f"the thrust's line held {o.sun_exclusion_deg:g} deg off the Sun's; "
        if self.case.objective.minimise == "propellant":
            coasting = f"the least propellant for {self.duration_days:.3f} days: " + coasting
        return (
            f"{self.case.name}: {self.duration_days:.3f} days, Δv {self.delta_v_m_s:.3f} m/s, "
            f"propellant {self.propellant_kg:.3f} kg, {self.revolutions:.1f} revolutions; "
            f"{coasting}"
            f"a {h.a_km[0]:.1f} -> {h.a_km[-1]:.1f} km, e {h.e[0]:.4f} -> {h.e[-1]:.4f}, "
            f"i {h.inclination_deg[0]:.3f} -> {h.inclination_deg[-1]:.3f} deg{edelbaum}; "
            f"{status} in {self.iterations} iterations on {self.accuracy.intervals} intervals"
            f"{self.path_text()}"
            f"{'; ' + self.attitude.text() if self.attitude is not None else ''}"
        )

    def path_text(self) -> str:
        """The path constraints in words: held at every point, and how far beyond between them."""
        if not self.path_excursions:
            return ""
        units = {"eccentricity": "", "inclination": " deg", "sun_exclusion": " deg"}
        beyond = [
            f"{key.replace('_', ' ')} {v:.3g}{units.get(key, ' km')}"
            for key, v in self.path_excursions
            if v > 0.0
        ]
        names = ", ".join(key.replace("_", " ") for key, _ in self.path_excursions)
        between = "; between them beyond by " + ", ".join(beyond) if beyond else ""
        return f"; the path constraints ({names}) held at every point{between}"

    def fraction_text(self) -> str:
        """The thrust fraction as text: the operations', the free one found, or its range."""
        f = self.fractions
        if len(f) == 0:
            return f"{100 * self.case.operations.thrust_fraction:g} %"
        if len(f) == 1:
            return f"{100 * f[0]:.2f} %"
        return (
            f"{100 * f[0]:.1f} % falling to {100 * f[-1]:.1f} %"
            if f[-1] < f[0]
            else (f"{100 * f[0]:.1f} % rising to {100 * f[-1]:.1f} %")
        )

    def to_dict(self) -> dict:
        """The transfer as plain data (the transfer file's content, without the history)."""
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
        """Writes the results directory: transfer.json (the numbers and the law), history.csv and
        law.csv (the data behind the plots) and report.html; with the law flown
        (`luneor.flown`), its numbers in transfer.json, flight.csv and its section of the
        report; with the design solved again in the full dynamics (`luneor.resolved`), its
        numbers in transfer.json (`resolved`), its solver's log in resolved_iterations.csv and its
        section of the report. Returns the directory."""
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


def _size(section: config.Values, body: Body) -> tuple[float, float]:
    """An orbit's semi-major axis [km] and eccentricity: altitude (a circle), semi_major_axis with
    eccentricity, or perigee_altitude with apogee_altitude (the table's `one_of`)."""
    way = section.chosen("size")
    if way == "altitude":
        return body.radius_km + section["altitude"], 0.0
    if way == "semi_major_axis":
        a = section["semi_major_axis"]
        if a <= body.radius_km:  # the table's limit is the one of every body, 0
            raise cases.fail(section, way, f"above the body's radius, {body.radius_km:g} km")
        return a, section["eccentricity"]
    perigee, apogee = section["perigee_altitude"], section["apogee_altitude"]
    if apogee < perigee:
        raise cases.fail(section, "apogee_altitude", f"at least the perigee's {perigee:g} km")
    return _from_altitudes(perigee, apogee, body)


def _target_size(
    section: config.Values, body: Body
) -> tuple[float | None, float | None, Range | None, Range | None]:
    """The target's semi-major axis [km] and eccentricity, each a value, free or a range (lunorbit
    spec 0028 (58)): `altitude` (a circle unless `eccentricity` is given; a range of altitudes is a
    range of a), `semi_major_axis` with `eccentricity`, or perigee and apogee altitudes (given)."""
    way = section.chosen("size")
    if way == "perigee_altitude":
        a, e = _size(section, body)
        return a, e, None, None
    offset = body.radius_km if way == "altitude" else 0.0
    a, a_range = _element(section[way], offset)
    if a is not None and a <= body.radius_km:
        raise cases.fail(section, way, f"above the body's radius, {body.radius_km:g} km")
    e, e_range = 0.0, None
    if section.has("eccentricity"):
        e, e_range = _element(section["eccentricity"])
        if way == "altitude" and e is not None:  # an altitude is a circle's: a given e goes with a
            raise cases.fail(
                section,
                "eccentricity",
                "with altitude (a circle), free or a range only; a given eccentricity goes with "
                "semi_major_axis",
            )
    return a, e, a_range, e_range


def case_of(document: cases.Document) -> Case:
    """The design case of a parsed case file (`kind: design`): read by its table
    (`tables.DESIGN_CASE`), then the checks across its keys."""
    cases.refuse_renamed(document, RENAMED, RENAMED_IN)
    return case_from(cases.read(document, tables.DESIGN_CASE), document)


def case_from(top: config.Values, document: cases.Document) -> Case:
    """The design case of what its table read (a design case file, or a sweep's design in place):
    the checks across its keys, the model file relative to `document`."""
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
            ("moon", "no Moon's pull about the Moon: the Earth's is `earth`"),
            ("drag", "no atmosphere about the Moon"),
        ):
            if f[key]:
                raise cases.fail(f, key, why)
    elif f["earth"]:
        raise cases.fail(f, "earth", "the Earth's pull about the Moon alone (body: moon)")
    forces = Forces(
        j2=f["j2"], j3=f["j3"], drag=drag, sun=f["sun"], moon=f["moon"], earth=f["earth"]
    )
    o = top["operations"]
    lowest, highest = o["thrust_fraction_min"], o["thrust_fraction_max"]
    if not 0.0 < lowest <= highest < 1.0:
        raise cases.fail(
            o, "thrust_fraction_max", "the bounds within (0 %, 100 %), the lower not above"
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
        raise cases.fail(j, "duration", "given with 'minimise: propellant', and only with it")
    objective = Objective(
        minimise=j["minimise"], duration_days=j["duration"], fraction=j["fraction"]
    )
    path_ = _path(top["path"])
    g = top["settings"]
    if 0 < g["samples"] < 8:
        raise cases.fail(g, "samples", f"at least 8, not {g['samples']}")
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
            f"the transfer starts at {epoch} (start.epoch): fly it from there",
        )
    if settings.intervals is not None and settings.intervals % (settings.nodes - 1):
        raise cases.fail(g, "intervals", f"a multiple of nodes - 1 = {settings.nodes - 1}")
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
    """A target's element (lunorbit spec 0028 (58)) as read (`free=True, range=True`): its value
    plus `offset` (a circle's altitude its a), free (None, no range), or a range of `min` and `max`,
    either open (None, its range)."""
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
    transfer on the device (lunorbit spec 0029 increment 5); the attitude designed with the
    transfer (option joint) takes continuous thrust alone there."""
    if not lunorbit.cuda:
        return (
            "gpu: this lunorbit is built without CUDA (install its wheel with CUDA, "
            "lunorbit-<version>+cuda13: the README, 'On another machine')"
        )
    if not machine.gpus():
        return "gpu: no CUDA device here (an NVIDIA driver for CUDA 13 and a device)"
    continuous = not (
        operations.coasting or operations.shadowed or objective.minimise == "propellant"
    )
    if attitude is not None and attitude.option == "joint" and not continuous:
        return (
            "gpu: the attitude designed with the transfer (attitude.option: joint) takes "
            "continuous thrust alone on the device (thrust_fraction 100 %, eclipses: thrust, "
            "minimise: time): use cpu, or the profile"
        )
    return None


def flight_of(
    f: config.Values, document: cases.Document, default_epoch: str | None = None
) -> Flight:
    """The flight section (`tables.FLIGHT`; an operations case's `truth`, `tables.TRUTH`): the
    model (j2, or a model file relative to the case file), the epoch (TDB; the start's, else
    Flight's) and the true longitude where the thrust starts; a design's flight may say how the
    design is solved again in its model (`resolve`)."""
    model = f["model"]
    if model != BUILT_IN_MODEL:
        path = Path(model)
        path = path if path.is_absolute() else (document.path.parent / path).resolve()
        if not path.is_file():
            raise cases.fail(f, "model", f"no model file {path} (or '{BUILT_IN_MODEL}', built in)")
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
    """About the Moon (lunorbit spec 0041 section 3): the Moon's gm, radius, J2 and J3 from the
    flight's universe (its dynamics about the Moon and their field, GL1800F's), and the transfer's
    frame, the Moon's equator at the start (`lunorbit.transfer.moon_equator_axes`, from the
    universe's principal axes)."""
    if flight is None or flight.model == BUILT_IN_MODEL or not _is_universe(flight.model):
        raise cases.fail(
            top,
            "body",
            "about the Moon the flight's model is a universe with dynamics about the Moon "
            "(flight.model): the Moon's constants and axes are its",
        )
    if flight.axes is not None:
        raise cases.fail(
            top["flight"],
            "axes",
            "about the Moon the transfer's frame is the Moon's equator at the start, the design's "
            "and the flight's alike (lunorbit spec 0041 (7))",
        )
    from luneor import bodies

    universe = Universe.load(flight.model)
    about = [d.name for d in universe.dynamics if d.center == "Moon"]
    name = flight.dynamics or (about[0] if about else None)
    if name is None or name not in about:
        raise cases.fail(
            top["flight"],
            "dynamics" if flight.dynamics else "model",
            f"{Path(flight.model).name}: no dynamics about the Moon"
            + (f" named {flight.dynamics}" if flight.dynamics else ""),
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
    """Reads a design case file."""
    return case_of(cases.load(path))


# The design.


def averaged_drag(case: Case) -> lunorbit.transfer.AveragedDrag | None:
    """The case's drag as lunorbit's averaged model takes it (km, kg/km^3), rotating with the
    body."""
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
    """The case's Sun and Moon as lunorbit's averaged model takes them (about the Moon the Sun and
    the Earth, in the Moon's equator at the start, `Case.frame`): at the transfer's epoch, in
    ICRF's axes (the transfer's frame, the equator at the start, is 0.15 deg from them in 2027:
    within the series' accuracy, lunorbit spec 0028 test 55); with the engine off in eclipses, the
    Sun's place even without their pull; with the attitude, the epoch for the Sun's direction
    (neither pulls unless the forces say so: the rates the same)."""
    f = case.forces
    o = case.operations
    epoch = lunorbit.Epoch(case.start_epoch)
    if case.about_moon:
        # Lunorbit spec 0041 (5) to (7): the Sun and the Earth about the Moon by the series, turned
        # into the transfer's frame, the Moon's equator at the start (the Earth's gm lunorbit's).
        return lunorbit.transfer.AveragedBodies(
            epoch, sun=f.sun, earth=f.earth, center="moon", frame=np.asarray(case.frame)
        )
    if not (f.sun or f.moon or o.shadowed or o.excluding or case.attitude is not None):
        return None
    return lunorbit.transfer.AveragedBodies(epoch, sun=f.sun, moon=f.moon)


def setup_of(case: Case) -> lunorbit.transfer.TransferSetup:
    """The case as lunorbit's transfer setup: the averaged model, the start's averaged state, the
    target. A free start node (the target's given): the start given by its elements, its node free
    (lunorbit spec 0028 (56)), x0 at node 0 the first guess's start, which lunorbit turns onto the
    target's plane; the solve finds the node."""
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
                f"{case.name}: the start's node and the target's are free: "
                "every start node is as good"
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
    """The costate of ln p of lunorbit's first guess (its spec 0028 (13)): -1 where the target's
    semi-major axis (as aimed) is below the start's, a spiral down, else +1."""
    return -1.0 if case.target.aimed(case.start)[0] < case.start.a_km else 1.0


def path_constraints(case: Case) -> list[lunorbit.transfer.PathConstraint]:
    """The case's path constraints as lunorbit's (spec 0028 (82)), in `PathConstraints.bounded`'s
    order: the altitudes as radii (the body's equatorial radius added), the inclination in
    radians; then the Sun's line held off (`operations.sun_exclusion`, spec 0028 (88) to (90))."""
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
        f"The Sun exclusion held at {len(places)} places: the law's {nodes} nodes and "
        f"{len(places) - nodes} added in {t.place_rounds} rounds where the thrust's line crossed "
        "into it between them (lunorbit spec 0028 (92))."
    )


def _path_excursions(case: Case, excursions) -> tuple[tuple[str, float], ...]:
    """lunorbit's excursions between the points (spec 0028 (83)) by the case's keys, in its units
    (km; e; deg)."""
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
    """The target's node and argument of perigee rates [rad/s]: the node's own J2 rate (lunorbit
    spec 0028 (39)) where it drifts, the forces have J2 and the node is given; the perigee's zero
    (the arrival's, see `Target`)."""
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
    """The Δv the first guess expects (lunorbit spec 0028 (26)): Edelbaum's between circles of the
    two semi-major axes, with the eccentricity's change at about 0.65 v Δe."""
    a, e, _ = case.target.aimed(case.start)
    mean_speed = math.sqrt(case.body.mu_km3_s2 / (0.5 * (case.start.a_km + a)))
    eccentricity = 0.65 * mean_speed * abs(e - case.start.e) * 1e3
    return math.hypot(_edelbaum_m_s(case), eccentricity)


def light_share(case: Case) -> float:
    """The start's share of each revolution in the light where the engine is off in eclipses
    (lunorbit spec 0028 (77): the thrust on throughout, floored at a quarter); 1 otherwise."""
    if not case.operations.shadowed:
        return 1.0
    setup = setup_of(case)
    model = with_fraction(setup.model, 1.0)
    rates = lunorbit.transfer.averaged_rates(model, setup.x0, np.array([1.0, 0.0, 0.0, 0.0, 0.0]))
    return min(1.0, max(0.25, -float(rates[5]) * model.exhaust / model.thrust))


def expected_duration_days(case: Case) -> float:
    """The duration the first guess expects: the rocket equation's time thrusting for the expected
    Δv, over the thrust fraction and, with the engine off in eclipses, the start's share in the
    light; the objective's duration where it gives one."""
    sc = case.spacecraft
    c = sc.exhaust_km_s
    dv = expected_delta_v_m_s(case) * 1e-3
    thrusting = sc.mass_kg * c * (1.0 - math.exp(-dv / c)) / (sc.thrust_mn * 1e-6) / 86400.0
    return case.objective.duration_days or thrusting / (
        case.operations.thrust_fraction * light_share(case)
    )


def initial_intervals(case: Case) -> int:
    """The mesh for the expected duration (the rocket equation on the expected Δv, over the thrust
    fraction): about two days an interval, at least four per node interval, a multiple of
    nodes - 1."""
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
            "From a circular start every argument of perigee costs the same (J2 turns the perigee "
            "uniformly): the target's argument of perigee was taken as 0°."
        )
        case = replace(case, target=replace(t, argument_of_perigee_deg=0.0))
    seed = switch_on_eccentricity(case)
    if case.about_moon and seed > SWITCH_ON_LIMIT:
        notes.append(
            f"The engine is {seed / 2.0:.2%} of the Moon's gravity at the start's apolune: "
            f"switched on there it leaves the orbit an eccentricity of about {seed:.3f} that the "
            "averaged design does not hold, and on an inclined orbit the Earth's pull grows it "
            "(lunorbit spec 0041 section 3.4). Fly the law and solve it again in the full dynamics "
            "(flight.resolve), or start the spiral lower."
        )
    return case, tuple(notes)


#: Above this switch-on eccentricity (2 F / (m g) at the start's apolune) a design about the Moon
#: notes that its law flown leaves it (lunorbit spec 0041 section 3.4: at 0.0031, from 5000 km at
#: 0.3 mm/s^2, the flight ends with a mean e of 0.007 and the re-solve converges; at 0.0078, from
#: 8000 km, with 0.025; at 0.028, from 15000 km, with 0.15).
SWITCH_ON_LIMIT = 5e-3


def switch_on_eccentricity(case: Case) -> float:
    """2 F / (m g) at the start's apolune: the eccentricity the engine leaves an orbit when it
    switches on there, which the averaged design does not hold (lunorbit spec 0041 section 3.4)."""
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
    """The design without the Sun's line held off, as the first guess of the design with it
    (lunorbit spec 0028 test 73: from a cold start its rows stall on a GTO, where the law's
    near-radial stretch has to turn around the Sun's line). A free start node found here is where
    the next solve starts."""
    s = case.settings
    setup.path = [c for c in path_constraints(case) if c.function != "sun_angle"]
    if progress is not None:
        progress(f"solving on {intervals} intervals without the Sun's line, as the first guess")
    heard = log.begin(f"{stage}{intervals} intervals, without the Sun's line", intervals, case)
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
        "The start's node is free, and so is the target's: every start node costs the same; "
        "0° was taken."
    )
    if f.sun or f.moon:
        note = (
            "The start's node is free, and so is the target's: every start node costs nearly the "
            "same (the Sun and the Moon make it differ, though little); 0° was taken."
        )
    return replace(t, notes=(*t.notes, note), start_node_free=True)


def fastest(case: Case) -> Transfer:
    """The fastest transfer of the case (its objective the least time)."""
    if case.objective.minimise != "time":
        raise DesignError(f"{case.name}: the objective is the least propellant: design.solve")
    return solve(case)


def solve(
    case: Case,
    progress: Callable[[str], None] | None = None,
    iterations: Callable[[Solve, Iteration], None] | None = None,
    attitudes: Callable[[attitude_.PointSolve, int], None] | None = None,
) -> Transfer:
    """The transfer the case's objective asks: the fastest, or the least propellant for its
    duration. `progress` hears each stage ("solving on 36 intervals", ...).
    `iterations` hears each of the solver's iterations as it ends, with the solve it belongs to
    (the command line's log). The transfer keeps every solve's iterations and
    the diagnosis of the last at its last point (`solves`, `diagnosis`). `attitudes` hears each
    attitude profile point's solve as it ends (`attitude.option: profile`), with the number of
    points; their iterations are the profile's (`Transfer.attitude`). With `option: joint` it hears
    each point's attitude solved alone, the joint solve's first guess (their records are not kept:
    the points carry the joint solve's).

    Raises DesignError where the solver fails outright; a solve that stops without converging is
    returned with `converged` false (its summary says so). A free start node: lunorbit finds it
    (`setup_of`)."""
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
        raise DesignError("at least two nodes")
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
            f"The start's node is free: {node:.4f}° at the start, where the transfer meets the "
            "target's plane at the arrival (found by the solve: lunorbit's start as a boundary).",
        )
    if solved.operations.excluding and not t.met:
        notes = (
            *notes,
            "The thrust's line could not be held off the Sun's line: a law of more nodes "
            "(settings.nodes) can turn around it (a GTO's near-radial stretch needs about ten; "
            "lunorbit spec 0028 test 73).",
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
    """The case's attitude (lunorbit spec 0029): the profile on the designed transfer, or the
    transfer and the attitude designed together on the final mesh (which then replaces the
    transfer). Returns the transfer, the profile, the law flown's misses and the path's
    excursions."""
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
        )
        log.end(bool(r.converged), bool(r.met), r.stop)
    except lunorbit.Error as e:
        raise DesignError(f"{case.name}: the attitude: {e}") from e
    joined = r.transfer
    return joined, profile, _misses(setup, joined), _path_excursions(case, joined.path_excursions)
