# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Calculate the attitude of the spacecraft along a designed transfer.

The thrust has the direction of the +Z axis of the spacecraft body, and +Z must follow the thrust
law. The solar array rotates about the Y axis of the body. luneor finds the attitude that gives the
most power, within the limits of the body on the rate and on the acceleration.

There are two options:

- `"profile"`: luneor designs the transfer first. Then it solves the attitude at some points of the
  transfer, one revolution at each point.
- `"joint"`: luneor solves the transfer and the attitude together. Then the limits change the thrust
  law where the body cannot follow it.

Example:
    import dataclasses

    from luneor import attitude, design

    case = design.read_case("cases/gto-geo.yaml")
    case = dataclasses.replace(case, attitude=attitude.Attitude(points=21), flight=None)
    transfer = design.solve(case)
    for point in transfer.attitude.points:
        print(point.day, point.revolution.power, point.converged)

Notes:
    - During a coast, +Z is free. The design has a smooth switch, so "the engine is on" means that
      the thrust is half of the full thrust or more.
    - If the thrust law turns faster than the body can turn, no attitude is possible. Then lunorbit
      does not start the solver: `PointSolve.refused` is `True`, and `PointSolve.demand` contains
      the necessary rate.
    - The direction of the Sun comes from an analytical series of low precision, at the epoch of
      each point.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import lunorbit
import numpy as np

from luneor import tables

OPTIONS = tables.ATTITUDE_OPTIONS
#: lunorbit's `thrusting`: the thrust's weight from which +Z is held on the law (one half, where the
#: engine switches).
THRUSTING = 0.5


@dataclass(frozen=True)
class Attitude:
    """The settings of the attitude.

    Attributes:
        option: `"profile"` solves the attitude after the transfer. `"joint"` solves the two
            together.
        rate_limit_rad_s: The maximum rate about each body axis [rad/s]. The default is 0.5 deg/s.
        acceleration_limit_rad_s2: The maximum acceleration about each body axis [rad/s^2]. The
            default is 0.01 deg/s^2.
        intervals: The number of intervals of the attitude mesh on each revolution.
        points: The maximum number of points of the transfer in the results. With `"profile"`,
            luneor solves the attitude at these points only.
        power_weight: Only for `"joint"`: the weight of the mean loss of power in the objective.
    """

    option: str = "profile"
    rate_limit_rad_s: float = math.radians(0.5)
    acceleration_limit_rad_s2: float = math.radians(0.01)
    intervals: int = 128
    points: int = 121
    power_weight: float = 1.0

    def limits(self) -> lunorbit.transfer.AttitudeLimits:
        """Return the limits as the `AttitudeLimits` of lunorbit."""
        return lunorbit.transfer.AttitudeLimits(
            rate=self.rate_limit_rad_s, acceleration=self.acceleration_limit_rad_s2
        )


def attitude_of(section: Mapping[str, Any]) -> Attitude:
    """Return the settings from the section `attitude` of a case file."""
    return Attitude(
        option=section["option"],
        rate_limit_rad_s=section["rate_limit"],
        acceleration_limit_rad_s2=section["acceleration_limit"],
        intervals=section["intervals"],
        points=section["points"],
        power_weight=section["power_weight"],
    )


#: attitude_iterations.csv's columns: the point (its place in the profile, from 0), the design
#: point's index, then lunorbit's report of each iteration as iterations.csv has it (the objective
#: the power lost over the revolution).
ITERATION_COLUMNS = (
    "point",
    "index",
    "iteration",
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


def iteration_row(it) -> dict[str, Any]:
    """Return one iteration of the solver as a dictionary, with the names of `iterations.csv`."""
    return {
        "iteration": int(it.iteration),
        "objective": float(it.objective),
        "infeasibility": float(it.infeasibility),
        "stationarity": float(it.stationarity),
        "step": float(it.step),
        "alpha": float(it.alpha),
        "taken": it.taken.strip(),
        "regularisation": float(it.regularisation),
        "hessian": bool(it.hessian),
        "evaluations": int(it.evaluations),
        "seconds": float(it.seconds),
        "mode": "restoration" if it.restoration else "fallback" if it.fallback else "",
    }


@dataclass(frozen=True)
class Demand:
    """The fastest turn that the thrust law asks for during one revolution, and the rate that the
    body can reach.

    Attributes:
        rate_deg_s: The necessary rate of the +Z axis [deg/s].
        reach_deg_s: The maximum rate of the +Z axis, with two body axes at their rate limits
            [deg/s].
        coast: `True` if the turn is across a coast, from the end of one thrust arc to the start of
            the next. `False` if the engine is on.
        time_min: The start of the turn, from the start of the revolution [min].
        duration_min: The duration of the turn [min].

    Notes:
        If `rate_deg_s` is more than `reach_deg_s`, no attitude can follow the thrust law.
    """

    rate_deg_s: float
    reach_deg_s: float
    coast: bool
    time_min: float
    duration_min: float

    @staticmethod
    def of(revolution) -> Demand:
        """Return the demand from the `AttitudeRevolution` of lunorbit."""
        return Demand(
            rate_deg_s=math.degrees(revolution.demand_rate),
            reach_deg_s=math.degrees(revolution.demand_available),
            coast=bool(revolution.demand_coast),
            time_min=float(revolution.demand_time) / 60.0,
            duration_min=float(revolution.demand_duration) / 60.0,
        )

    def text(self) -> str:
        """Return the demand as text."""
        where = "across a coast" if self.coast else "with the engine on"
        return (
            f"the thrust law turns at {self.rate_deg_s:.3g} deg/s {where}, and the spacecraft can "
            f"turn at {self.reach_deg_s:.3g} deg/s"
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the demand as a dictionary, as in `attitude.json`."""
        return {
            "rate_deg_s": self.rate_deg_s,
            "reach_deg_s": self.reach_deg_s,
            "coast": self.coast,
            "time_min": self.time_min,
            "duration_min": self.duration_min,
        }


@dataclass(frozen=True)
class PointSolve:
    """The run of the solver for the attitude at one point of the transfer.

    Attributes:
        point: The index of the point in the profile, from 0.
        index: The index of the point in the collocation mesh of the transfer.
        day: The time from the start of the transfer [days].
        stop: Why the solver stopped, as in `luneor.design.Solve.stop`.
        converged: `True` if the solver found an optimum.
        met: `True` if the result satisfies all the constraints.
        iterations: The number of iterations.
        evaluations: The number of evaluations of the constraints.
        seconds: The calculation time [s].
        infeasibility: The largest violation of a constraint in the result, divided by its
            tolerance. If it is 1 or less, the result satisfies all the constraints.
        stationarity: The relative error of the conditions for an optimum. If it is 1e-6 or less,
            the result is optimal.
        power: The mean power on the revolution, as a part of the maximum power.
        refused: `True` if the thrust law turns faster than the body can turn. Then lunorbit did not
            start the solver, and the other values are those of the first guess.
        demand: The fastest turn that the thrust law asks for.
    """

    HEADING = "  point        day  iter  evals  infeasible  stationary      power     time  stop"

    point: int
    index: int
    day: float
    stop: str
    converged: bool
    met: bool
    iterations: int
    evaluations: int
    seconds: float
    infeasibility: float
    stationarity: float
    power: float
    refused: bool = False
    demand: Demand | None = None

    @staticmethod
    def of(point: int, index: int, day: float, revolution) -> PointSolve:
        """Return the record from the `AttitudeRevolution` of lunorbit."""
        return PointSolve(
            point=point,
            index=index,
            day=day,
            stop=str(revolution.stop),
            converged=bool(revolution.converged),
            met=bool(revolution.met),
            iterations=int(revolution.iterations),
            evaluations=int(revolution.evaluations),
            seconds=float(revolution.seconds),
            infeasibility=float(revolution.infeasibility),
            stationarity=float(revolution.stationarity),
            power=float(revolution.power),
            refused=bool(revolution.refused),
            demand=Demand.of(revolution),
        )

    def verdict(self) -> str:
        """Return why the solver stopped. For a refused point, the text also contains the demand."""
        if self.refused and self.demand is not None:
            return f"{self.stop}: {self.demand.text()}"
        return self.stop

    def line(self) -> str:
        """Return the record as one line of the log, for the columns of `HEADING`."""
        return (
            f"{self.point + 1:7}  {self.day:9.3f}  {self.iterations:4}  {self.evaluations:5}  "
            f"{self.infeasibility:10.2e}  {self.stationarity:10.2e}  {self.power:9.6f}  "
            f"{self.seconds:5.2f} s  {self.verdict()}"
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the record as a dictionary, as in `attitude.json`."""
        return {
            "stop": self.stop,
            "converged": self.converged,
            "met": self.met,
            "iterations": self.iterations,
            "evaluations": self.evaluations,
            "seconds": self.seconds,
            "infeasibility": self.infeasibility,
            "stationarity": self.stationarity,
            "refused": self.refused,
            "demand": None if self.demand is None else self.demand.to_dict(),
        }


@dataclass(frozen=True)
class PointAttitude:
    """The attitude on one revolution, at one point of the transfer.

    Attributes:
        index: The index of the point in the collocation mesh of the transfer.
        day: The time from the start of the transfer [days].
        a_km: The mean semi-major axis [km].
        e: The mean eccentricity.
        inclination_deg: The mean inclination [deg].
        revolution: The attitude as the `lunorbit.transfer.AttitudeRevolution`. It contains the
            quaternions, the rates, the accelerations and the power on the revolution.
        together: With the option `"joint"`, `True` if the joint solution converged. With
            `"profile"`, it is `None`.
    """

    index: int
    day: float
    a_km: float
    e: float
    inclination_deg: float
    revolution: Any  # lunorbit.transfer.AttitudeRevolution
    together: bool | None = None

    @property
    def converged(self) -> bool:
        """`True` if the solver found an optimum: for this point, or for the joint solution."""
        return bool(self.revolution.converged) if self.together is None else self.together

    def solve(self, point: int) -> PointSolve | None:
        """Return the run of the solver for this point. With the option `"joint"`, return `None`.

        Arguments:
            point: The index of the point in the profile.
        """
        if self.together is not None:
            return None
        return PointSolve.of(point, self.index, self.day, self.revolution)

    def largest_rate(self) -> float:
        """Return the largest rate about a body axis [rad/s]."""
        return float(np.max(np.abs(self.revolution.rates)))

    def largest_acceleration(self) -> float:
        """Return the largest acceleration about a body axis [rad/s^2]."""
        return float(np.max(np.abs(self.revolution.accelerations)))

    def coasting_share(self) -> float:
        """Return the part of the time of the revolution in which the engine is off."""
        weights = np.asarray(self.revolution.weights, dtype=float)
        times = np.asarray(self.revolution.times, dtype=float)
        if weights.size < 3 or not np.any(weights < THRUSTING):
            return 0.0
        period = times[-1] + (times[-1] - times[-2])  # the last node's step closes the revolution
        after = np.diff(np.append(times, period))
        share = 0.5 * (after + np.roll(after, 1))
        return float(np.sum(share[weights < THRUSTING]) / period)


@dataclass(frozen=True)
class Profile:
    """The attitude along the transfer.

    Attributes:
        attitude: The settings.
        points: The attitude at each point.
        alone_duration_days: Only with `"joint"`: the duration of the transfer without the attitude
            [days]. The difference from the duration of the transfer is the cost of the limits.
        seconds: Only with `"profile"`: the calculation time for all the points [s].
    """

    attitude: Attitude
    points: tuple[PointAttitude, ...]
    alone_duration_days: float | None = None
    seconds: float | None = None

    COLUMNS = (
        "index",
        "day",
        "a_km",
        "e",
        "inclination_deg",
        "power",
        "first_power",
        "ideal_rate_deg_s",
        "max_rate_deg_s",
        "max_acceleration_deg_s2",
        "pointing_rad",
        "midpoint_pointing_rad",
        "coast_pointing_rad",
        "coasting_share",
        "converged",
        "stop",
        "iterations",
        "evaluations",
        "seconds",
        "infeasibility",
        "stationarity",
        "refused",
        "asked_deg_s",
        "reach_deg_s",
        "asked_across_coast",
    )

    def binding(self) -> int:
        """Return the number of points at which the attitude reaches a limit."""
        a = self.attitude
        return sum(
            1
            for p in self.points
            if p.largest_rate() >= a.rate_limit_rad_s * (1 - 1e-6)
            or p.largest_acceleration() >= a.acceleration_limit_rad_s2 * (1 - 1e-6)
        )

    def solves(self) -> list[PointSolve]:
        """Return the runs of the solver for the points. With the option `"joint"`, the list is
        empty.
        """
        out = [p.solve(k) for k, p in enumerate(self.points)]
        return [v for v in out if v is not None]

    def summary(self) -> dict:
        """Return the summary numbers as a dictionary, as in `transfer.json`."""
        powers = [p.revolution.power for p in self.points]
        solves = self.solves()
        return {
            "option": self.attitude.option,
            "points": len(self.points),
            "mean_power": float(np.mean(powers)),
            "min_power": float(np.min(powers)),
            "binding_points": self.binding(),
            "max_rate_deg_s": math.degrees(max(p.largest_rate() for p in self.points)),
            "max_acceleration_deg_s2": math.degrees(
                max(p.largest_acceleration() for p in self.points)
            ),
            "pointing_rad": max(p.revolution.mesh_pointing for p in self.points),
            "midpoint_pointing_rad": max(p.revolution.pointing for p in self.points),
            "coast_pointing_rad": max(p.revolution.coast_pointing for p in self.points),
            "coasting_points": sum(1 for p in self.points if p.coasting_share() > 0.0),
            "converged": sum(1 for p in self.points if p.converged),
            "refused": sum(1 for v in solves if v.refused),
            "alone_duration_days": self.alone_duration_days,
            "iterations": sum(v.iterations for v in solves) if solves else None,
            "seconds": self.seconds,
        }

    def text(self) -> str:
        """Return the results as text, with one sentence on each line."""
        s = self.summary()
        a = self.attitude
        on = " with the engine on" if s["coasting_points"] else ""
        lines = [
            f"Attitude ({a.option}, {math.degrees(a.rate_limit_rad_s):g} deg/s, "
            f"{math.degrees(a.acceleration_limit_rad_s2):g} deg/s^2): mean power "
            f"{s['mean_power']:.6f}, smallest power {s['min_power']:.6f}, at {s['points']} points.",
            f"The spacecraft turns at a limit at {s['binding_points']} points.",
            f"The angle from +Z to the thrust law{on} is at most {s['pointing_rad']:.1e} rad at "
            f"the mesh points, and {s['midpoint_pointing_rad']:.2g} rad between them.",
        ]
        if s["coasting_points"]:
            lines.append(
                f"In the coasts of {s['coasting_points']} points, this angle is at most "
                f"{s['coast_pointing_rad']:.2g} rad."
            )
        if self.alone_duration_days is not None:
            lines.append(
                f"Without the attitude, the transfer takes {self.alone_duration_days:.4f} days."
            )
        if s["iterations"] is not None:
            unconverged = s["points"] - s["converged"]
            lines.append(
                f"The attitude took {s['points']} solves and {s['iterations']} iterations. "
                f"{f'{unconverged} solves did NOT converge' if unconverged else 'All converged'}."
            )
        if s["refused"]:
            worst = max(
                (v.demand for v in self.solves() if v.refused and v.demand is not None),
                key=lambda d: d.rate_deg_s / d.reach_deg_s,
            )
            lines.append(
                f"At {s['refused']} points, the spacecraft cannot follow the thrust law within its "
                f"limits. In the worst case, {worst.text()}."
            )
        return "\n".join(lines)

    def rows(self):
        """Return the rows of `attitude.csv`, one for each point, in the order of `COLUMNS`."""
        for k, p in enumerate(self.points):
            r = p.revolution
            v = p.solve(k)
            yield [
                p.index,
                p.day,
                p.a_km,
                p.e,
                p.inclination_deg,
                r.power,
                r.first_power,
                math.degrees(r.ideal_rate),
                math.degrees(p.largest_rate()),
                math.degrees(p.largest_acceleration()),
                r.mesh_pointing,
                r.pointing,
                r.coast_pointing,
                p.coasting_share(),
                p.converged,
                *(
                    [None] * 10
                    if v is None
                    else [
                        v.stop,
                        v.iterations,
                        v.evaluations,
                        v.seconds,
                        v.infeasibility,
                        v.stationarity,
                        v.refused,
                        None if v.demand is None else v.demand.rate_deg_s,
                        None if v.demand is None else v.demand.reach_deg_s,
                        None if v.demand is None else v.demand.coast,
                    ]
                ),
            ]

    def iteration_rows(self):
        """Return the rows of `attitude_iterations.csv`. With the option `"joint"`, there are no
        rows.
        """
        for k, p in enumerate(self.points):
            if p.together is not None:
                continue
            for it in p.revolution.history:
                row = iteration_row(it)
                values = (row[name] for name in ITERATION_COLUMNS[2:])
                # the Hessian's flag as 1 or 0, as iterations.csv has it
                yield [k, p.index, *(int(v) if isinstance(v, bool) else v for v in values)]

    def to_json(self) -> dict:
        """Return the attitude as a dictionary, as in `attitude.json`."""
        s = self.summary()

        def rounded(values, digits: int = 7) -> list:
            return np.round(np.asarray(values, dtype=float), digits).tolist()

        points = []
        for k, p in enumerate(self.points):
            r = p.revolution
            v = p.solve(k)
            points.append(
                {
                    "index": p.index,
                    "day": p.day,
                    "a_km": p.a_km,
                    "e": p.e,
                    "i_deg": p.inclination_deg,
                    "converged": p.converged,
                    "solve": None if v is None else v.to_dict(),
                    "power": float(r.power),
                    "ideal_rate_deg_s": math.degrees(r.ideal_rate),
                    "max_rate_deg_s": math.degrees(p.largest_rate()),
                    "max_acceleration_deg_s2": math.degrees(p.largest_acceleration()),
                    "pointing_rad": float(r.mesh_pointing),
                    "midpoint_pointing_rad": float(r.pointing),
                    "coast_pointing_rad": float(r.coast_pointing),
                    "coasting_share": p.coasting_share(),
                    "sun": rounded(r.sun),
                    "nodes": {
                        "time_min": rounded(np.asarray(r.times) / 60.0, 4),
                        "true_longitude_deg": rounded(np.degrees(r.true_longitudes), 4),
                        "yaw_deg": rounded(np.degrees(r.yaw), 4),
                        "ideal_yaw_deg": rounded(np.degrees(r.ideal_yaw), 4),
                        "rates_deg_s": rounded(np.degrees(r.rates), 6),
                        "accelerations_deg_s2": rounded(np.degrees(r.accelerations), 8),
                        "power": rounded(r.node_power),
                        "thrust_weight": rounded(r.weights, 6),
                        "position_km": rounded(r.positions, 3),
                        "thrust": rounded(r.thrust, 6),
                        "body_y": rounded(r.body_y, 6),
                        "body_z": rounded(r.body_z, 6),
                    },
                }
            )
        return {
            "option": self.attitude.option,
            "limits": {
                "rate_deg_s": math.degrees(self.attitude.rate_limit_rad_s),
                "acceleration_deg_s2": math.degrees(self.attitude.acceleration_limit_rad_s2),
            },
            "summary": {
                key: s[key]
                for key in (
                    "mean_power",
                    "min_power",
                    "binding_points",
                    "max_rate_deg_s",
                    "max_acceleration_deg_s2",
                    "pointing_rad",
                    "midpoint_pointing_rad",
                    "coast_pointing_rad",
                    "coasting_points",
                    "converged",
                    "refused",
                    "iterations",
                    "seconds",
                )
            },
            "points": points,
        }


def kept(count: int, points: int) -> list[int]:
    """Return the indices of the points in the results, with equal distances.

    The result always contains the first and the last point.

    Arguments:
        count: The number of points of the transfer.
        points: The maximum number of points in the results.
    """
    if count <= points:
        return list(range(count))
    return sorted({round(k * (count - 1) / (points - 1)) for k in range(points)})


def _elements(state) -> tuple[float, float, float]:
    p, f, g, h, k = (float(v) for v in state[:5])
    e = math.hypot(f, g)
    return p / (1.0 - e * e), e, math.degrees(2.0 * math.atan(math.hypot(h, k)))


def _points(
    transfer, indices: list[int], revolutions, together: bool | None = None
) -> tuple[PointAttitude, ...]:
    out = []
    for k, r in zip(indices, revolutions, strict=True):
        a, e, i = _elements(transfer.states[k])
        out.append(PointAttitude(k, float(transfer.times[k]) / 86400.0, a, e, i, r, together))
    return tuple(out)


def profile(
    attitude: Attitude,
    setup,
    transfer,
    threads: int = 0,
    heard: Callable[[PointSolve, int], None] | None = None,
    max_iterations: int = 200,
    max_seconds: float | None = None,
) -> Profile:
    """Solve the attitude along a designed transfer, at each point separately.

    `luneor.design.solve` calls this function if the option is `"profile"`.

    Arguments:
        attitude: The settings.
        setup: The `TransferSetup` of lunorbit, from `luneor.design.setup_of`.
        transfer: The `CollocatedTransfer` of lunorbit.
        threads: The number of CPU threads. 0 uses all the cores.
        heard: A function that luneor calls each time that a point is complete. Its arguments are
            the `PointSolve` and the number of points. The points can be complete in any sequence.
        max_iterations: The maximum number of iterations at each point.
        max_seconds: The time limit at each point [s]. `None` sets no limit.

    Returns:
        The attitude at the points.
    """
    indices = kept(int(transfer.states.shape[0]), attitude.points)

    def ended(k: int, revolution) -> None:
        index = indices[k]
        day = float(transfer.times[index]) / 86400.0
        heard(PointSolve.of(k, index, day, revolution), len(indices))

    start = time.perf_counter()
    revolutions = lunorbit.transfer.attitudes_along(
        setup,
        transfer,
        intervals=attitude.intervals,
        limits=attitude.limits(),
        points=indices,
        threads=threads,
        sun_at_epoch=True,
        progress=None if heard is None else ended,
        max_iterations=max_iterations,
        max_seconds=max_seconds,
    )
    seconds = time.perf_counter() - start
    return Profile(attitude, _points(transfer, indices, revolutions), seconds=seconds)


def joint(
    attitude: Attitude,
    setup,
    intervals: int,
    threads: int = 0,
    max_seconds: float | None = None,
    progress=None,
    device: str = "cpu",
    first: Callable[[PointSolve, int], None] | None = None,
    days: np.ndarray | None = None,
    max_iterations: int = 200,
):
    """Solve the transfer and the attitude together.

    `luneor.design.solve` calls this function if the option is `"joint"`.

    Arguments:
        attitude: The settings.
        setup: The `TransferSetup` of lunorbit, from `luneor.design.setup_of`.
        intervals: The number of intervals of the collocation mesh.
        threads: The number of CPU threads. 0 uses all the cores.
        max_seconds: The time limit [s]. `None` sets no limit.
        progress: A function that lunorbit calls after each iteration, with a
            `lunorbit.problem.SqpIteration`.
        device: `"cpu"`, or `"gpu"` for a transfer with continuous thrust.
        first: A function that luneor calls during the first guess, each time that the attitude at
            one point is complete. Its arguments are the `PointSolve` and the number of points.
        days: The time of each point from the start [days], for the records that `first` receives.
        max_iterations: The maximum number of iterations.

    Returns:
        The `AttitudeTransfer` of lunorbit, and the attitude at the points.
    """
    count = 2 * intervals + 1

    def ended(k: int, revolution) -> None:
        day = float(days[k]) if days is not None else math.nan
        first(PointSolve.of(k, k, day, revolution), count)

    r = lunorbit.transfer.attitude_transfer(
        setup,
        intervals,
        revolution=attitude.intervals,
        limits=attitude.limits(),
        weight=attitude.power_weight,
        threads=threads,
        max_iterations=max_iterations,
        max_seconds=max_seconds,
        progress=progress,
        sun_at_epoch=True,
        device=device,
        first_progress=None if first is None else ended,
    )
    t = r.transfer
    indices = kept(int(t.states.shape[0]), attitude.points)
    revolutions = [r.attitudes[k] for k in indices]
    points = _points(t, indices, revolutions, together=bool(r.converged))
    return r, Profile(attitude, points, r.alone_duration / 86400.0)
