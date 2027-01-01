# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The designed law flown in a model's dynamics.

The design is made on averaged dynamics. Flying its law in a model of the forces (J2 alone, or
the full model of lunorbit's orbit determination) shows what the averaging leaves out:

    from luneor import design, flown

    transfer = design.fastest(case)  # the case's `flight` says where to fly it
    result = flown.fly(transfer)
    print(result.summary())

The start's osculating state is the one whose mean elements are the case's start; the mean
elements are averages of the osculating elements over a revolution either side, computed by
propagation, and the osculating state comes from them by a fixed-point iteration (lunorbit spec 0028
(27) and (28)). Any eccentricity and inclination. The law is flown with thrust on throughout, its
direction from the osculating state, in the axes of the Earth's equator at the start (spec 0028
(16), (18)); the flight's mean elements at each revolution are compared with the design (29).

The orbit reached is the mean of the orbit coasting after the thrust stops. Besides what the
averaged dynamics leave out, it carries the thrust's own short-period terms at the point where it
stops: the averaged design does not say where in its last revolution the thrust ends (tens of km
of a at GEO for 300 mN on a tonne).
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
    """Mean (or osculating) elements: a [km], e, i, node and argument of perigee [deg]. The node is
    NaN on an equatorial orbit, the argument of perigee also on a circular one."""

    a_km: float
    e: float
    inclination_deg: float
    node_deg: float
    argument_of_perigee_deg: float

    @classmethod
    def of(cls, state: np.ndarray) -> Elements:
        """The elements of an averaged state (p, f, g, h, k, mass)."""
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
    """The law flown: the model and the frame; the start's osculating state; the flight's mean
    elements at each revolution against the design's; the orbit reached against the design's end
    and the target."""

    flight: design.Flight
    model: str
    frame: str
    start_osculating: Elements
    start_icrf: np.ndarray  # r [km], v [km/s]: the osculating start in ICRF
    start_iterations: int
    t_days: np.ndarray  # the revolutions' epochs from the start
    flown_a_km: np.ndarray
    flown_e: np.ndarray
    flown_inclination_deg: np.ndarray
    designed_a_km: np.ndarray
    designed_e: np.ndarray
    designed_inclination_deg: np.ndarray
    mass_kg: np.ndarray
    end_epoch: str
    end_icrf: np.ndarray  # the osculating state where the thrust stops, in ICRF
    reached: Elements
    designed_end: Elements
    target: design.Target
    steps: int
    seconds: float
    end_mass_kg: float = math.nan  # the mass where the thrust stops
    dynamics: str = ""  # the universe's dynamics flown in, where the model is one's
    switch: str = "design"  # how the engine switches: the design's, or its own ("engine")
    on_days: float = math.nan  # the engine's time on, its own switch alone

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
        return (self.flown_a_km - self.designed_a_km) * 1e3

    @property
    def difference_e(self) -> np.ndarray:
        return self.flown_e - self.designed_e

    @property
    def difference_inclination_deg(self) -> np.ndarray:
        return self.flown_inclination_deg - self.designed_inclination_deg

    def last(self) -> tuple[float, float, float]:
        """The flight against the design at the last revolution: a [m], e, i [deg]."""
        return (
            float(self.difference_a_m[-1]),
            float(self.difference_e[-1]),
            float(self.difference_inclination_deg[-1]),
        )

    def largest(self) -> tuple[float, float, float]:
        """The largest differences over the flight (signed): a [m], e, i [deg]."""

        def signed(x: np.ndarray) -> float:
            return float(x[int(np.argmax(np.abs(x)))])

        return (
            signed(self.difference_a_m),
            signed(self.difference_e),
            signed(self.difference_inclination_deg),
        )

    def reached_minus_target(self) -> dict[str, float | None]:
        """The orbit reached against the target at the arrival (its node and perigee drifted): a
        [m], e, i [deg], and the argument of perigee and the node [deg] where the target gives
        them; against a range, how far outside it (0 within); None where the element is free."""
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
        """The orbit reached against the design's end: a [m], e, i [deg]."""
        r, d = self.reached, self.designed_end
        return {
            "a_m": (r.a_km - d.a_km) * 1e3,
            "e": r.e - d.e,
            "inclination_deg": r.inclination_deg - d.inclination_deg,
        }

    def summary(self) -> str:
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
        engine = ""
        if self.switch == "engine":
            duration = self.t_end_days()
            share = self.on_days / duration if duration > 0.0 else math.nan
            engine = f"; the engine off in the shadow by its own switch, on {share:.1%} of the time"
        return (
            f"flown in {Path(self.model).name}: {len(self.t_days)} revolutions; "
            f"the last against the design a {a:+.1f} m, e {e:+.2e}, i {i:+.2e} deg; "
            f"the orbit reached against the target {off}{engine}"
        )

    def t_end_days(self) -> float:
        """The flight's duration: from its start to where the thrust stops."""
        return (lunorbit.Epoch(self.end_epoch) - lunorbit.Epoch(self.flight.epoch)) / 86400.0

    def rows(self) -> list[list[float]]:
        """The revolutions as rows of COLUMNS."""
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
        """The flight as plain data (the transfer file's `flight`, without the revolutions)."""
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
    """DE432s in the data directory (a workspace's data/, `luneor init`; a checkout's,
    scripts/fetch_data.py): the Sun of the built-in model's shadow."""
    return data.directory() / "de432s.bsp"


#: The built-in shadow's radiation pressure area [km^2]: 1 mm^2, a pull of 3e-14 km/s^2 on 150 kg.
SHADOW_AREA_KM2 = 1e-12


def margin_days(case: design.Case) -> float:
    """The model's span beyond a flight each way [days]: `MARGIN_DAYS`, or two revolutions of the
    larger of the start's and the target's orbits where that is more (the coasts that average the
    state at either end take a revolution and a quarter)."""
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
    """The model of a flight of `days` from t0: J2 built in (with the engine off in eclipses, the
    Earth's shadow too: DE432s's Sun, a radiation pressure term of negligible area with the Earth
    its occulter, lunorbit spec 0028 (76)), or the model file with its span over the flight and the
    spacecraft's mass at the start, and `adjust` applied to its description before it is built."""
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
    """Whether a flight's model file is a universe document of lunorbit's (`kind: universe`), one
    of whose dynamics is then the model."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return False
    return re.search(r"^kind:\s*universe\s*$", text, flags=re.M) is not None


@dataclass(frozen=True)
class Setting:
    """Where a law is flown: the model, the transfer's frame (its axes as rows in ICRF: a state x
    in ICRF is `axes @ x` in the frame), the central body's gravitational parameter as the model
    has it [km^3/s^2], and what the model is in words."""

    model: lunorbit.model.Model
    axes: np.ndarray
    mu: float
    name: str
    frame: str
    #: The universe's dynamics that is the model; none: the model is no universe's.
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
        raise design.DesignError(f"{path.name}: it has no dynamics about {centre}")
    craft = universe.spacecraft[0].name if len(universe.spacecraft) else None
    description = universe.model_description(name, spacecraft=craft, mass=case.spacecraft.mass_kg)
    if description.dynamics.center != centre:
        raise design.DesignError(
            f"{path.name}: its dynamics {name} is about {description.dynamics.center}, the "
            f"transfer about {centre}"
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
        # About the Moon (lunorbit spec 0041 (7)): the design's frame, its equator at the start.
        axes = np.asarray(case.frame)
        frame = "the Moon's equator at the start (its principal axes' pole)"
    elif wanted is None:
        axes = np.eye(3)
        frame = "ICRF's axes (the universe names no equator of the body)"
    else:
        turn = np.asarray(universe.transform("icrf", wanted, t0, dynamics=name))
        axes = np.ascontiguousarray(turn[:3, :3])
        frame = f"the universe's axes {wanted} at the start"
    mu = next(b.gm for b in universe.bodies if b.name == centre)
    return Setting(model, axes, float(mu), f"{path.name}, its dynamics {name}", frame, name)


def setting(
    case: design.Case,
    flight: design.Flight,
    t0: lunorbit.Epoch,
    days: float,
    adjust: Callable[[lunorbit.model.ModelDescription], None] | None = None,
) -> Setting:
    """The model, the frame and the body's gravitational parameter of a flight of `days` from t0:
    `model_of`'s with the Earth's equator at the start, or, where the flight's model file is a
    universe, one of its dynamics with its own axes."""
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
        "ICRF's axes (the model has no Earth orientation; J2 about ICRF's z)"
        if np.allclose(axes, np.eye(3), rtol=0.0, atol=0.0)
        else "the Earth's equator at the start"
    )
    return Setting(model, axes, case.body.mu_km3_s2, name, frame)


def _arrival(case: design.Case, duration_s: float) -> design.Target:
    """The target as it is at the arrival: its node and argument of perigee moved by their drift
    over the transfer (lunorbit spec 0028 (39))."""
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
    """Whether the law is flown with the engine's own switch (lunorbit's `switch='engine'`, its
    spec 0041): where the design coasts in the shadow alone (`eclipses: coast`, the engine on
    otherwise throughout, one fraction), so that the flight's mass is the engine's. With a fraction
    below 100 % the design's fraction is the share of the time in the light and the engine's arcs
    the revolution's: such a law is flown by the design's switch, its mass the design's."""
    o = case.operations
    return o.shadowed and o.thrust_fraction >= 1.0 and len(transfer.fractions) == 0


def fly(transfer: design.Transfer, flight: design.Flight | None = None) -> Flown:
    """The transfer's law flown where `flight` (by default the case's) says.

    Raises DesignError where the model cannot be built or the flight fails (a model file's data
    not covering the flight, an orbit that decays)."""
    case = transfer.case
    flight = flight or case.flight
    if flight is None:
        raise design.DesignError(f"{case.name}: the case says nowhere to fly the law (flight:)")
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
            hint = " (the full model's public data: python3 scripts/fetch_data.py)"
        raise design.DesignError(f"{case.name}: flying the law: {e}{hint}") from e
    if len(f.times) == 0:
        raise design.DesignError(f"{case.name}: the flight is shorter than two revolutions")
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
