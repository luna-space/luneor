# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The attitude along a designed transfer (lunorbit spec 0029).

The thrust along the body's +Z on the law, the solar array turning about the body's Y. A case's
`attitude` section asks for one of two:

- `profile` (option 1): after the design, each averaged revolution in attitude at a design point,
  the array turned for the most power within the body's rate and acceleration limits;
- `joint` (option 2): the transfer and every point's attitude designed together, the costates the
  law's controls and +Z held on their law, so that the limits change the law where the body cannot
  follow it.

With coasts (a thrust fraction below 100 %, a free one, the engine off in eclipses) +Z is held on
the law wherever the engine is on (the thrust's weight one half or more: where the design's smooth
switch stands for an engine switching) and free elsewhere, in both options (lunorbit spec 0029
increment 4 and revision 15): each node's thrust weight is in `attitude.json`, and
`coast_pointing_rad` is +Z's largest angle from the law on the coasts.

A profile point whose law the body cannot follow is answered at once, unsolved (lunorbit spec 0029
(38)): its solve's stop is "infeasible", its record `refused`, with what the pointing asks
(`Demand`: the law's turn with the engine on, or the slew from one arc's end to the next one's
start across a coast) against what the body reaches across its thrust axis.

The Sun is the low-precision series' at each point's time from the transfer's epoch (lunorbit's
`sun_at_epoch`). The profile is kept at up to `points` design points evenly spread (all the joint
solve's are computed), written as `attitude.json` and `attitude.csv`.

Each profile point is a solve of its own (lunorbit's SQP, the objective the power lost over the
revolution): its record (`PointSolve`: how it ended, its iterations, evaluations, seconds, the
answer's infeasibility, the last stationarity, what the pointing asks) is in both files, heard
as each solve ends (`profile( heard= )`, the command line's log), and its iterations
are `attitude_iterations.csv`. The joint solve's iterations are the design's (`iterations.csv`)."""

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
#: lunorbit's `thrusting`: the thrust's weight from which +Z is held on the law (spec 0029 (37): one
#: half, where the engine switches).
THRUSTING = 0.5


@dataclass(frozen=True)
class Attitude:
    """A case's attitude section."""

    option: str = "profile"
    rate_limit_rad_s: float = math.radians(0.5)
    acceleration_limit_rad_s2: float = math.radians(0.01)
    intervals: int = 128  # the attitude's intervals a revolution (2 x as many points)
    points: int = 121  # the design points kept for the views (evenly spread; all where fewer)
    power_weight: float = 1.0  # joint: the power lost's weight against the transfer's objective

    def limits(self) -> lunorbit.transfer.AttitudeLimits:
        return lunorbit.transfer.AttitudeLimits(
            rate=self.rate_limit_rad_s, acceleration=self.acceleration_limit_rad_s2
        )


def attitude_of(section: Mapping[str, Any]) -> Attitude:
    """The case's attitude section as read by its table (`tables.ATTITUDE`): every key optional."""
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
    """One iteration of lunorbit's SQP (`lunorbit.problem.SqpIteration`) as plain data,
    iterations.csv's names."""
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
    """What a revolution's pointing asks of the body (lunorbit spec 0029 (38)): the fastest the
    law's direction turns from one of the attitude's mesh points holding +Z to the next
    (`rate_deg_s`), with the engine on between them or across a coast (`coast`: the slew from one
    arc's end to the next one's start), from `time_min` into the revolution over `duration_min`,
    against what the body reaches across its thrust axis with two axes at the rate limit
    (`reach_deg_s`). Beyond that no attitude follows the law."""

    rate_deg_s: float
    reach_deg_s: float
    coast: bool
    time_min: float
    duration_min: float

    @staticmethod
    def of(revolution) -> Demand:
        return Demand(
            rate_deg_s=math.degrees(revolution.demand_rate),
            reach_deg_s=math.degrees(revolution.demand_available),
            coast=bool(revolution.demand_coast),
            time_min=float(revolution.demand_time) / 60.0,
            duration_min=float(revolution.demand_duration) / 60.0,
        )

    def text(self) -> str:
        """The demand in words, for a refused point's verdict."""
        where = "across a coast" if self.coast else "with the engine on"
        return (
            f"the law turns at {self.rate_deg_s:.3g} deg/s {where}, "
            f"the body reaches {self.reach_deg_s:.3g}"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "rate_deg_s": self.rate_deg_s,
            "reach_deg_s": self.reach_deg_s,
            "coast": self.coast,
            "time_min": self.time_min,
            "duration_min": self.duration_min,
        }


@dataclass(frozen=True)
class PointSolve:
    """A profile point's attitude solve (option 1), as lunorbit's SQP reports it: the point's place
    in the profile (`point`, from 0) and along the transfer (`index`, `day`), why it stopped
    (`stop`, LUNOPT's: "converged", "feasible", "time", "iterations", "stalled", "infeasible"),
    whether it converged and met its constraints, its iterations, evaluations and wall-clock
    seconds, the answer's infeasibility (its largest violation over its tolerance: 1 or less is
    met; lunorbit's, not the last iteration reported, which a feasibility fallback reports as 0),
    the last stationarity (1e-6 or less is optimal), and the revolution's mean power found. `demand`
    is what the pointing asks of the body; `refused` a point answered "infeasible" at once,
    unsolved, because it asks more than the body reaches (its figures the first guess's)."""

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
        """Why the solve stopped; a refused point's with what its law asks."""
        if self.refused and self.demand is not None:
            return f"{self.stop}: {self.demand.text()}"
        return self.stop

    def line(self) -> str:
        """The solve's line of the log, under HEADING (the point counted from 1)."""
        return (
            f"{self.point + 1:7}  {self.day:9.3f}  {self.iterations:4}  {self.evaluations:5}  "
            f"{self.infeasibility:10.2e}  {self.stationarity:10.2e}  {self.power:9.6f}  "
            f"{self.seconds:5.2f} s  {self.verdict()}"
        )

    def to_dict(self) -> dict[str, Any]:
        """The solve as attitude.json has it (without the point's place)."""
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
    """A design point's revolution in attitude: its place along the transfer and lunorbit's answer.
    `together`: the joint solve's verdict where the point was solved with the transfer (option 2:
    the point has no solve of its own); None for a profile's point."""

    index: int
    day: float
    a_km: float
    e: float
    inclination_deg: float
    revolution: Any  # lunorbit.transfer.AttitudeRevolution
    together: bool | None = None

    @property
    def converged(self) -> bool:
        """The point's own solve converged (option 1), or the joint solve did (option 2)."""
        return bool(self.revolution.converged) if self.together is None else self.together

    def solve(self, point: int) -> PointSolve | None:
        """The point's own solve (option 1; `point` its place in the profile); None for option 2."""
        if self.together is not None:
            return None
        return PointSolve.of(point, self.index, self.day, self.revolution)

    def largest_rate(self) -> float:
        return float(np.max(np.abs(self.revolution.rates)))

    def largest_acceleration(self) -> float:
        return float(np.max(np.abs(self.revolution.accelerations)))

    def coasting_share(self) -> float:
        """The share of the revolution's time coasting: the thrust's weight below one half
        (lunorbit's `thrusting`), each node weighted by the time to its neighbours."""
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
    """The attitude along the transfer at the points kept."""

    attitude: Attitude
    points: tuple[PointAttitude, ...]
    #: joint: the transfer alone's duration [days] against which the limits' cost is measured
    alone_duration_days: float | None = None
    #: profile: the points' solves' wall-clock time together [s] (over the threads)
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
        """The points where a limit is reached (within 1e-6 of it)."""
        a = self.attitude
        return sum(
            1
            for p in self.points
            if p.largest_rate() >= a.rate_limit_rad_s * (1 - 1e-6)
            or p.largest_acceleration() >= a.acceleration_limit_rad_s2 * (1 - 1e-6)
        )

    def solves(self) -> list[PointSolve]:
        """The profile points' solves, in the profile's order (none for option 2)."""
        out = [p.solve(k) for k, p in enumerate(self.points)]
        return [v for v in out if v is not None]

    def summary(self) -> dict:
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
        s = self.summary()
        a = self.attitude
        line = (
            f"attitude ({a.option}, {math.degrees(a.rate_limit_rad_s):g} deg/s, "
            f"{math.degrees(a.acceleration_limit_rad_s2):g} deg/s^2): mean power "
            f"{s['mean_power']:.6f} (least {s['min_power']:.6f}) at {s['points']} points, the "
            f"limits reached at {s['binding_points']}, +Z within {s['pointing_rad']:.1e} rad "
            f"of the law at the mesh's points ({s['midpoint_pointing_rad']:.2g} rad between them)"
        )
        if s["coasting_points"]:
            line += (
                f" wherever the engine thrusts, up to {s['coast_pointing_rad']:.2g} rad from it on "
                f"the coasts ({s['coasting_points']} points coast)"
            )
        if self.alone_duration_days is not None:
            line += f"; the transfer alone {self.alone_duration_days:.4f} days"
        if s["iterations"] is not None:
            unconverged = s["points"] - s["converged"]
            line += (
                f"; {s['points']} solves, {s['iterations']} iterations in all"
                f"{f', {unconverged} NOT converged' if unconverged else ', all converged'}"
            )
        if s["refused"]:
            worst = max(
                (v.demand for v in self.solves() if v.refused and v.demand is not None),
                key=lambda d: d.rate_deg_s / d.reach_deg_s,
            )
            line += (
                f"; {s['refused']} of them answered infeasible at once, unsolved: no attitude "
                f"within the limits follows the law there (at the most {worst.text()})"
            )
        return line

    def rows(self):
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
        """attitude_iterations.csv's rows: each profile point's iterations (none for option 2)."""
        for k, p in enumerate(self.points):
            if p.together is not None:
                continue
            for it in p.revolution.history:
                row = iteration_row(it)
                values = (row[name] for name in ITERATION_COLUMNS[2:])
                # the Hessian's flag as 1 or 0, as iterations.csv has it
                yield [k, p.index, *(int(v) if isinstance(v, bool) else v for v in values)]

    def to_json(self) -> dict:
        """The profile as attitude.json has it: what a view of the attitude along the transfer
        reads."""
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
    """Up to `points` indices of `count` design points, evenly spread, the first and last kept."""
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
    """Option 1: each kept design point's revolution in attitude on the designed transfer, a solve
    each over the threads. `heard` hears each point's solve as it ends (in the order they end),
    with the number of points (the command line's log). `max_iterations` and
    `max_seconds` bound each point's solve (the case's `settings.max_iterations` and
    `settings.time_limit`, each solve's: a point cut short answers with the best point it met that
    meets the constraints, its stop "time" or "iterations")."""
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
):
    """Option 2: the transfer and every design point's attitude together. Returns lunorbit's
    AttitudeTransfer and the profile at the kept points. `device`: the blocks' partials on the
    threads ("cpu") or a CUDA device ("gpu", continuous thrust). `first` hears each point's
    attitude solved alone as it ends (the joint solve's first guess), with the
    number of points; `days` are the points' days (the designed transfer's on the same mesh)."""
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
