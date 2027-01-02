# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Propagate the thrust law of a design in the full dynamics of a model.

The design uses averaged dynamics. `fly` propagates the same thrust law with the forces of a model,
for example J2 only, or a gravity field with drag and the Sun. The result shows the effects that the
averages do not include.

The calculation has these steps:

- luneor finds the osculating state at the start. The mean elements of this state are those of the
  start orbit.
- lunorbit propagates the transfer. The direction of the thrust comes from the thrust law and the
  osculating state.
- luneor calculates the mean elements of the flight at each revolution, and compares them with the
  design.
- luneor calculates the mean elements of the orbit after the thrust stops. This is the orbit that
  the transfer reached.

Example:
    from luneor import design, flown

    case = design.read_case("cases/gto-geo.yaml")  # its section `flight` gives the model
    transfer = design.fastest(case)
    result = flown.fly(transfer)
    print(result.summary())

Notes:
    - The mean elements are averages of the osculating elements over the revolution before and the
      revolution after an epoch. luneor propagates the orbit without thrust to calculate them.
    - The design does not give the position in the last revolution at which the thrust stops. For
      this reason, the orbit that the transfer reached also contains short-period terms of the
      thrust. In GEO, with 300 mN and 1000 kg, they are of the order of 100 km in the semi-major
      axis.
    - To find a transfer that reaches the target in the full dynamics, use `luneor.resolved`.
"""

from __future__ import annotations

import dataclasses
import math
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import lunorbit
import numpy as np
from lunorbit.universe import Universe

from luneor import data, design

#: The integrator's tolerances for the flight and the conversions.
RTOL = 1e-11
#: The model's span beyond the flight each way [days]: a revolution and a quarter of coasting at
#: either end (a day at GEO), with room; at least two of the case's longest revolution
#: (`margin_days`: 3.6 days at 100 000 km).
MARGIN_DAYS = 3.0


@dataclass(frozen=True)
class Elements:
    """The mean or the osculating elements of an orbit.

    Attributes:
        a_km: The semi-major axis [km].
        e: The eccentricity.
        inclination_deg: The inclination [deg].
        node_deg: The right ascension of the ascending node [deg]. For mean elements, it is NaN if
            the inclination is less than 1e-4 degrees.
        argument_of_perigee_deg: The argument of perigee [deg]. For mean elements, it is NaN if the
            inclination is less than 1e-4 degrees or the eccentricity is less than 1e-9.
    """

    a_km: float
    e: float
    inclination_deg: float
    node_deg: float
    argument_of_perigee_deg: float

    @classmethod
    def of(cls, state: np.ndarray) -> Elements:
        """Return the elements of an averaged state.

        Arguments:
            state: The averaged state: p [km], f, g, h, k and the mass [kg].
        """
        el = lunorbit.transfer.averaged_elements(np.asarray(state, dtype=float))
        i = math.degrees(el["i"])
        equatorial = i < 1e-4
        node = math.nan if equatorial else math.degrees(el["raan"]) % 360.0
        circular = el["e"] < 1e-9
        argp = math.nan if equatorial or circular else math.degrees(el["aop"]) % 360.0
        return cls(el["a"], el["e"], i, node, argp)


def _angle(a: float, b: float) -> float:
    """a - b in degrees, wrapped to (-180, 180]; NaN where either is."""
    return math.remainder(a - b, 360.0)


@dataclass(frozen=True)
class Flown:
    """The flight: the result of the propagation of the thrust law in a model.

    The arrays have one value for each revolution of the flight.

    Attributes:
        flight: The settings of the propagation.
        model: The description of the model.
        frame: The description of the axes of the transfer.
        start_osculating: The osculating elements at the start.
        start_icrf: The osculating state at the start in ICRF: the position [km] and the velocity
            [km/s].
        start_iterations: The number of iterations to find the osculating state at the start.
        t_days: The time of each revolution from the start [days].
        flown_a_km: The mean semi-major axis of the flight [km].
        flown_e: The mean eccentricity of the flight.
        flown_inclination_deg: The mean inclination of the flight [deg].
        designed_a_km: The semi-major axis of the design [km].
        designed_e: The eccentricity of the design.
        designed_inclination_deg: The inclination of the design [deg].
        mass_kg: The mass [kg].
        end_epoch: The epoch at which the thrust stops.
        end_icrf: The osculating state at which the thrust stops, in ICRF [km, km/s].
        reached: The mean elements of the orbit after the thrust stops.
        designed_end: The mean elements at the end of the design.
        target: The target at the arrival. Its ascending node includes the drift during the
            transfer.
        steps: The number of steps of the integrator.
        seconds: The calculation time [s].
        end_mass_kg: The mass at the end [kg].
        dynamics: The name of the dynamics, if the model is a universe document.
        switch: How the engine switches. `"engine"`: the engine is fully on or fully off, and the
            mass is the mass that this engine uses. `"design"`: the engine follows the smooth switch
            of the design, and the mass is the mass of the design.
        on_days: The time with the engine on [days], only with the switch `"engine"`. If not, it is
            NaN.
    """

    flight: design.Flight
    model: str
    frame: str
    start_osculating: Elements
    start_icrf: np.ndarray
    start_iterations: int
    t_days: np.ndarray
    flown_a_km: np.ndarray
    flown_e: np.ndarray
    flown_inclination_deg: np.ndarray
    designed_a_km: np.ndarray
    designed_e: np.ndarray
    designed_inclination_deg: np.ndarray
    mass_kg: np.ndarray
    end_epoch: str
    end_icrf: np.ndarray
    reached: Elements
    designed_end: Elements
    target: design.Target
    steps: int
    seconds: float
    end_mass_kg: float = math.nan
    dynamics: str = ""
    switch: str = "design"
    on_days: float = math.nan

    COLUMNS = (
        "t_days",
        "a_flown_km",
        "a_designed_km",
        "e_flown",
        "e_designed",
        "inclination_flown_deg",
        "inclination_designed_deg",
        "mass_kg",
    )

    @property
    def difference_a_m(self) -> np.ndarray:
        """The semi-major axis of the flight minus that of the design, at each revolution [m]."""
        return (self.flown_a_km - self.designed_a_km) * 1e3

    @property
    def difference_e(self) -> np.ndarray:
        """The eccentricity of the flight minus that of the design, at each revolution."""
        return self.flown_e - self.designed_e

    @property
    def difference_inclination_deg(self) -> np.ndarray:
        """The inclination of the flight minus that of the design, at each revolution [deg]."""
        return self.flown_inclination_deg - self.designed_inclination_deg

    def last(self) -> tuple[float, float, float]:
        """Return the differences between the flight and the design at the last revolution.

        Returns:
            The differences in the semi-major axis [m], the eccentricity and the inclination [deg].
        """
        return (
            float(self.difference_a_m[-1]),
            float(self.difference_e[-1]),
            float(self.difference_inclination_deg[-1]),
        )

    def largest(self) -> tuple[float, float, float]:
        """Return the largest differences between the flight and the design, with their signs.

        Returns:
            The differences in the semi-major axis [m], the eccentricity and the inclination [deg].
        """

        def signed(x: np.ndarray) -> float:
            return float(x[int(np.argmax(np.abs(x)))])

        return (
            signed(self.difference_a_m),
            signed(self.difference_e),
            signed(self.difference_inclination_deg),
        )

    def reached_minus_target(self) -> dict[str, float | None]:
        """Return the differences between the orbit that the transfer reached and the target.

        Returns:
            A dictionary with the keys `a_m`, `e` and `inclination_deg`. If the target has an
            argument of perigee or an ascending node, there are also `argument_of_perigee_deg` and
            `node_deg`. For an element with a range, the value is the distance from the range, and 0
            is in the range. For a free element, the value is `None`.
        """
        r, t = self.reached, self.target

        def off(value: float, given: float | None, span: design.Range | None) -> float | None:
            # A free element: none; a range's: how far outside it (0 within).
            if given is not None:
                return value - given
            return None if span is None else value - span.clamp(value)

        a = off(r.a_km, t.a_km, t.a_range_km)
        out = {
            "a_m": None if a is None else a * 1e3,
            "e": off(r.e, t.e, t.e_range),
            "inclination_deg": off(r.inclination_deg, t.inclination_deg, t.inclination_range_deg),
        }
        if t.argument_of_perigee_deg is not None and t.e is not None and t.e > 0.0:
            out["argument_of_perigee_deg"] = _angle(
                r.argument_of_perigee_deg, t.argument_of_perigee_deg
            )
        if t.node_deg is not None and (t.inclination_deg is None or t.inclination_deg > 0.0):
            out["node_deg"] = _angle(r.node_deg, t.node_deg)
        return out

    def reached_minus_designed(self) -> dict[str, float]:
        """Return the differences between the orbit that the transfer reached and the end of the
        design.

        Returns:
            A dictionary with the keys `a_m`, `e` and `inclination_deg`.
        """
        r, d = self.reached, self.designed_end
        return {
            "a_m": (r.a_km - d.a_km) * 1e3,
            "e": r.e - d.e,
            "inclination_deg": r.inclination_deg - d.inclination_deg,
        }

    def summary(self) -> str:
        """Return the results as text, with one sentence on each line."""
        a, e, i = self.last()
        miss = self.reached_minus_target()  # none where the target leaves the element free
        of = {
            "a_m": ("a", "+.1f", " m"),
            "e": ("e", "+.2e", ""),
            "inclination_deg": ("i", "+.2e", " deg"),
        }
        off = ", ".join(
            f"{name} {format(miss[key], form)}{unit}" if miss[key] is not None else f"{name} free"
            for key, (name, form, unit) in of.items()
        )
        lines = [
            f"Propagation in {Path(self.model).name}: {len(self.t_days)} revolutions.",
            f"The last revolution minus the design: a {a:+.1f} m, e {e:+.2e}, i {i:+.2e} deg.",
            f"The end orbit minus the target: {off}.",
        ]
        if self.switch == "engine":
            duration = self.t_end_days()
            share = self.on_days / duration if duration > 0.0 else math.nan
            lines.append(f"The engine is off in the shadow. It is on for {share:.1%} of the time.")
        return "\n".join(lines)

    def t_end_days(self) -> float:
        """Return the duration of the flight, from the start to the end of the thrust [days]."""
        return (lunorbit.Epoch(self.end_epoch) - lunorbit.Epoch(self.flight.epoch)) / 86400.0

    def rows(self) -> list[list[float]]:
        """Return the rows of `flight.csv`, one for each revolution, in the order of `COLUMNS`."""
        columns = [
            self.t_days,
            self.flown_a_km,
            self.designed_a_km,
            self.flown_e,
            self.designed_e,
            self.flown_inclination_deg,
            self.designed_inclination_deg,
            self.mass_kg,
        ]
        return [list(row) for row in zip(*(c.tolist() for c in columns), strict=True)]

    def to_dict(self) -> dict:
        """Return the flight as a dictionary, as in `transfer.json`. It does not contain the
        revolutions.
        """
        a, e, i = self.last()
        la, le, li = self.largest()
        return {
            "flight": asdict(self.flight),
            "model": self.model,
            "frame": self.frame,
            "start": {
                "osculating": asdict(self.start_osculating),
                "icrf_km_km_s": self.start_icrf.tolist(),
                "iterations": self.start_iterations,
            },
            "revolutions": len(self.t_days),
            "last_revolution_minus_design": {"a_m": a, "e": e, "inclination_deg": i},
            "largest_minus_design": {"a_m": la, "e": le, "inclination_deg": li},
            "end": {
                "epoch": self.end_epoch,
                "icrf_km_km_s": self.end_icrf.tolist(),
                "mass_kg": self.end_mass_kg,
            },
            "dynamics": self.dynamics,
            "switch": self.switch,
            "on_days": None if math.isnan(self.on_days) else self.on_days,
            "reached": asdict(self.reached),
            "designed_end": asdict(self.designed_end),
            "reached_minus_target": self.reached_minus_target(),
            "reached_minus_designed_end": self.reached_minus_designed(),
            "steps": self.steps,
            "seconds": self.seconds,
        }


def de432s() -> Path:
    """Return the path of the ephemeris `de432s.bsp` in the data directory.

    The built-in model uses it for the position of the Sun, which it needs for the shadow of the
    Earth.
    """
    return data.directory() / "de432s.bsp"


#: The built-in shadow's radiation pressure area [km^2]: 1 mm^2, a pull of 3e-14 km/s^2 on 150 kg.
SHADOW_AREA_KM2 = 1e-12


def margin_days(case: design.Case) -> float:
    """Return the time that the span of a model must include before and after the flight [days].

    luneor propagates the orbit before the start and after the end to calculate the mean elements.
    The margin is two revolutions of the larger orbit, with a minimum of 3 days.
    """
    a = max(case.start.a_km, case.target.aimed(case.start)[0])
    period = 2.0 * math.pi * math.sqrt(a**3 / case.body.mu_km3_s2) / 86400.0
    return max(MARGIN_DAYS, 2.0 * period)


def model_of(
    case: design.Case,
    flight: design.Flight,
    t0: lunorbit.Epoch,
    days: float,
    adjust: Callable[[lunorbit.model.ModelDescription], None] | None = None,
) -> lunorbit.model.Model:
    """Return the built model of lunorbit for a flight.

    The built-in model contains the point mass and J2. If the engine is off in eclipses, it also
    contains the shadow of the Earth. For a model file, luneor sets the span to the flight and the
    mass to the mass of the case.

    Arguments:
        case: The case.
        flight: The settings of the propagation.
        t0: The epoch of the start.
        days: The duration of the flight [days].
        adjust: A function that can change the description of the model before lunorbit builds it.
            luneor does not call it for the built-in model.
    """
    body = case.body
    if flight.model == design.BUILT_IN_MODEL:
        earth = lunorbit.model.Body(
            name="Earth", naif_id=399, gm=body.mu_km3_s2, radius=body.radius_km, j2=body.j2
        )
        forces = [
            lunorbit.universe.PointMass(body="Earth"),
            lunorbit.universe.ZonalJ2(body="Earth"),
        ]
        bodies = [earth]
        if case.operations.shadowed:
            earth.shape = lunorbit.universe.Shape(equatorial_radius=body.radius_km, flattening=0.0)
            bodies.append(
                lunorbit.model.Body(
                    name="Sun",
                    naif_id=10,
                    gm=132712440041.93938,
                    shape=lunorbit.universe.Shape(equatorial_radius=695700.0, flattening=0.0),
                )
            )
            forces.append(
                lunorbit.universe.SolarRadiationPressure(
                    body="Sun",
                    area=SHADOW_AREA_KM2,
                    mass=case.spacecraft.mass_kg,
                    cr=1.0,
                    occulters=["Earth"],
                )
            )
        description = lunorbit.model.ModelDescription(
            bodies=bodies,
            dynamics=lunorbit.model.Dynamics(name="J2", center="Earth", forces=forces),
        )
        if case.operations.shadowed:
            description.ephemerides = [str(de432s())]
            margin = margin_days(case) * 86400.0
            description.dynamics.span = lunorbit.universe.Span(
                start=t0 + -margin, end=t0 + (days * 86400.0 + margin)
            )
        return description.build()
    path = Path(flight.model)
    description = lunorbit.model.ModelDescription.read(
        path.read_text(encoding="utf-8"), file=str(path)
    )
    margin = margin_days(case) * 86400.0
    description.dynamics.span = lunorbit.universe.Span(
        start=t0 + -margin, end=t0 + (days * 86400.0 + margin)
    )
    if description.spacecraft is not None:
        description.spacecraft.mass = case.spacecraft.mass_kg
    if adjust is not None:
        adjust(description)
    return description.build(directory=path.parent)


def is_universe(path: str | Path) -> bool:
    """Return `True` if a model file is a universe document of lunorbit (`kind: universe`)."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return False
    return re.search(r"^kind:\s*universe\s*$", text, flags=re.M) is not None


@dataclass(frozen=True)
class Setting:
    """The model and the axes for the propagation of a thrust law.

    Attributes:
        model: The built model of lunorbit.
        axes: The axes of the transfer. Each row is one axis in ICRF. `axes @ r` changes a position
            from ICRF to these axes.
        mu: The gravitational parameter of the central body [km^3/s^2].
        name: The description of the model.
        frame: The description of the axes.
        dynamics: The name of the dynamics, if the model is a universe document.
    """

    model: lunorbit.model.Model
    axes: np.ndarray
    mu: float
    name: str
    frame: str
    dynamics: str = ""


def _in_universe(
    case: design.Case,
    flight: design.Flight,
    t0: lunorbit.Epoch,
    days: float,
    adjust: Callable[[lunorbit.model.ModelDescription], None] | None,
) -> Setting:
    """A universe's dynamics about the case's body as the model (lunorbit's
    `universe.model_description`), its first spacecraft with the case's mass, its span over the
    flight; the frame its axes named, else the case's (about the Moon), else its equator of the body
    at the start, else ICRF's."""
    path = Path(flight.model)
    centre = case.body.name
    universe = Universe.load(str(path))
    about = [d.name for d in universe.dynamics if d.center == centre]
    name = flight.dynamics or (about[0] if about else None)
    if name is None:
        raise design.DesignError(f"{path.name} has no dynamics about the {centre}.")
    craft = universe.spacecraft[0].name if len(universe.spacecraft) else None
    description = universe.model_description(name, spacecraft=craft, mass=case.spacecraft.mass_kg)
    if description.dynamics.center != centre:
        raise design.DesignError(
            f"{path.name}: the central body of the dynamics '{name}' is "
            f"'{description.dynamics.center}', but the transfer is about the {centre}. Give other "
            "dynamics in 'flight.dynamics'."
        )
    margin = margin_days(case) * 86400.0
    description.dynamics.span = lunorbit.universe.Span(
        start=t0 + -margin, end=t0 + (days * 86400.0 + margin)
    )
    if adjust is not None:
        adjust(description)
    model = description.build()
    equators = [a.name for a in universe.axes if a.type == "equator" and a.body == centre]
    wanted = flight.axes or (equators[0] if equators else None)
    if case.frame is not None and flight.axes is None:
        # About the Moon: the design's frame, its equator at the start.
        axes = np.asarray(case.frame)
        frame = "the equator of the Moon at the start (from its principal axes)"
    elif wanted is None:
        axes = np.eye(3)
        frame = "ICRF (the universe has no equator axes of the body)"
    else:
        turn = np.asarray(universe.transform("icrf", wanted, t0, dynamics=name))
        axes = np.ascontiguousarray(turn[:3, :3])
        frame = f"the axes '{wanted}' of the universe at the start"
    mu = next(b.gm for b in universe.bodies if b.name == centre)
    return Setting(model, axes, float(mu), f"{path.name}, its dynamics {name}", frame, name)


def setting(
    case: design.Case,
    flight: design.Flight,
    t0: lunorbit.Epoch,
    days: float,
    adjust: Callable[[lunorbit.model.ModelDescription], None] | None = None,
) -> Setting:
    """Return the model and the axes for a flight.

    - For the built-in model and for a model file, the axes are those of the equator of the Earth at
      the start. They are the ICRF axes if the model has no Earth orientation.
    - For a universe document, the axes come from `Flight.axes` or from the equator axes of the
      document.
    - About the Moon, the axes are those of the equator of the Moon at the start.

    Arguments:
        case: The case.
        flight: The settings of the propagation.
        t0: The epoch of the start.
        days: The duration of the flight [days].
        adjust: A function that can change the description of the model before lunorbit builds it.
            luneor does not call it for the built-in model.

    Raises:
        luneor.design.DesignError: The universe has no dynamics about the central body.
    """
    if flight.model != design.BUILT_IN_MODEL and is_universe(flight.model):
        return _in_universe(case, flight, t0, days, adjust)
    model = model_of(case, flight, t0, days, adjust)
    axes = np.asarray(lunorbit.transfer.equator_axes(model, t0))
    if flight.model != design.BUILT_IN_MODEL:
        name = flight.model
    elif case.operations.shadowed:
        name = "point mass and J2 with the Earth's shadow (built in)"
    else:
        name = "point mass and J2 (built in)"
    frame = (
        "ICRF (the model has no Earth orientation)"
        if np.allclose(axes, np.eye(3), rtol=0.0, atol=0.0)
        else "the equator of the Earth at the start"
    )
    return Setting(model, axes, case.body.mu_km3_s2, name, frame)


def _arrival(case: design.Case, duration_s: float) -> design.Target:
    """The target as it is at the arrival: its node and argument of perigee moved by their drift
    over the transfer."""
    t = case.target
    node_rate, perigee_rate = design.target_drift(case)
    return dataclasses.replace(
        t,
        node_deg=None if t.node_deg is None else t.node_deg + math.degrees(node_rate * duration_s),
        argument_of_perigee_deg=(
            None
            if t.argument_of_perigee_deg is None
            else t.argument_of_perigee_deg + math.degrees(perigee_rate * duration_s)
        ),
    )


def _icrf(axes: np.ndarray, x: np.ndarray) -> np.ndarray:
    """A state in the transfer's frame (rows of `axes` in ICRF) turned into ICRF."""
    return np.concatenate([axes.T @ x[:3], axes.T @ x[3:]])


def own_switch(case: design.Case, transfer: design.Transfer) -> bool:
    """Return `True` if the engine of the flight is fully on or fully off.

    This is possible only if eclipses are the only coasts: the engine is off in the shadow, and the
    thrust fraction is 1. In all other cases, the flight uses the smooth switch and the mass of the
    design.
    """
    o = case.operations
    return o.shadowed and o.thrust_fraction >= 1.0 and len(transfer.fractions) == 0


def fly(transfer: design.Transfer, flight: design.Flight | None = None) -> Flown:
    """Propagate the thrust law of a transfer in the full dynamics of a model.

    Arguments:
        transfer: The designed transfer.
        flight: The settings of the propagation. The default is the flight of the case.

    Returns:
        The flight, with its differences from the design and from the target.

    Raises:
        luneor.design.DesignError: The case has no flight, luneor cannot build the model, or the
            propagation failed. For example, the data files do not include the epochs of the flight.

    Example:
        result = flown.fly(transfer)
        print(result.reached_minus_target())
    """
    case = transfer.case
    flight = flight or case.flight
    if flight is None:
        raise design.DesignError(
            f"{case.name}: the case has no flight. Add the section 'flight' to give the model in "
            "which luneor propagates the thrust law."
        )
    clock = time.perf_counter()
    duration = transfer.duration_days * 86400.0
    own = own_switch(case, transfer)
    try:
        t0 = lunorbit.Epoch(flight.epoch)
        where = setting(case, flight, t0, transfer.duration_days)
        model, axes, mu = where.model, where.axes, where.mu
        setup = design.setup_of(case)
        start = lunorbit.transfer.coasting_state(
            model,
            t0,
            setup.x0,
            mu=mu,
            true_longitude=math.radians(flight.true_longitude_deg),
            axes=axes,
        )
        f = lunorbit.transfer.fly_transfer(
            model,
            t0,
            start.x,
            setup,
            transfer.law.costates,
            duration,
            axes=axes,
            rtol=RTOL,
            atol=RTOL,
            fractions=transfer.fractions if len(transfer.fractions) else None,
            switch="engine" if own else "design",
        )
        reached = lunorbit.transfer.coasting_mean(
            model, f.end_epoch, f.end, mu=mu, mass=f.end_mass, axes=axes, rtol=RTOL, atol=RTOL
        )
    except (lunorbit.Error, ValueError, OSError) as e:
        hint = ""
        if "cannot open" in str(e) or "No such file" in str(e):
            hint = f". {data.HOW_TO_FETCH}"
        raise design.DesignError(
            f"{case.name}: the propagation of the thrust law failed: {e}{hint}"
        ) from e
    if len(f.times) == 0:
        raise design.DesignError(
            f"{case.name}: the transfer is too short. The flight must have at least two "
            "revolutions."
        )
    flown = [Elements.of(x) for x in f.means]
    designed = [Elements.of(x) for x in f.designed]
    a, ex, ey, i, raan, _ = lunorbit.orbits.elements(start.x, mu, "circular")
    return Flown(
        flight=flight,
        model=where.name,
        frame=where.frame,
        start_osculating=Elements(
            float(a),
            math.hypot(ex, ey),
            math.degrees(i),
            math.degrees(raan) % 360.0,
            math.degrees(math.atan2(ey, ex)) % 360.0,
        ),
        start_icrf=_icrf(axes, np.asarray(start.x)),
        start_iterations=start.iterations,
        t_days=np.asarray(f.times) / 86400.0,
        flown_a_km=np.array([el.a_km for el in flown]),
        flown_e=np.array([el.e for el in flown]),
        flown_inclination_deg=np.array([el.inclination_deg for el in flown]),
        designed_a_km=np.array([el.a_km for el in designed]),
        designed_e=np.array([el.e for el in designed]),
        designed_inclination_deg=np.array([el.inclination_deg for el in designed]),
        mass_kg=np.asarray(f.means)[:, 5].copy(),
        end_epoch=str(f.end_epoch),
        end_icrf=_icrf(axes, np.asarray(f.end)),
        reached=Elements.of(reached),
        designed_end=Elements.of(f.designed_end),
        target=_arrival(case, duration),
        steps=int(f.steps),
        seconds=time.perf_counter() - clock,
        end_mass_kg=float(f.end_mass),
        dynamics=where.dynamics,
        switch="engine" if own else "design",
        on_days=float(f.on_time) / 86400.0 if own else math.nan,
    )
