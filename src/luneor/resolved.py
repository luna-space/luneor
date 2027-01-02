# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Solve a designed transfer again in the full dynamics, with multiple shooting.

The design uses averaged dynamics, so its thrust law does not reach the target exactly in the full
dynamics (`luneor.flown`). `resolve` finds the fastest transfer in the model of the flight. The
design is the first guess.

Multiple shooting divides the transfer into segments. These are the free values of the solver:

- the costates at the nodes of the thrust law
- the duration
- the state at the end of each segment.

lunorbit propagates each segment with all the forces of the model. The mean elements after the last
segment must agree with the target.

Example:
    from luneor import design, resolved

    case = design.read_case("case.yaml")  # its section `flight` contains `resolve`
    transfer = design.solve(case)
    result = resolved.resolve(transfer)
    print(result.summary())

Notes:
    - Multiple shooting supports only the fastest transfer, with one thrust fraction and with coasts
      at the nodes. It does not support ranges of the target, path constraints and a Sun exclusion.
    - If the engine is off in eclipses, the model must contain the shadow of the central body. The
      built-in model contains it. The engine is off if less than half of the Sun is visible.
    - With eclipses and a thrust fraction less than 1, the transfer takes longer than the design. In
      the design, the fraction is a part of the time in sunlight. In multiple shooting, it is a part
      of the full revolution.
    - If the design found the ascending node of the start, this node is free again. This is possible
      only if the target has a given node. An argument of perigee that the design set to 0 degrees
      is also free again.
"""

from __future__ import annotations

import dataclasses
import math
import time
from collections.abc import Callable
from dataclasses import dataclass

import lunorbit
import numpy as np

from luneor import data, design, flown


def refusal(case: design.Case) -> str | None:
    """Return the limit of multiple shooting that the case does not satisfy, or `None`.

    The text completes the sentence "Multiple shooting supports ...". An example is "only the
    fastest transfer (objective.minimise: time)".
    """
    o, t = case.operations, case.target
    if case.objective.minimise != "time":
        return "only the fastest transfer (objective.minimise: time)"
    if o.thrust_fraction < 1.0 and o.coasts != "nodes":
        return "only coasts at the nodes (operations.coasts: nodes)"
    if o.excluding:
        return "only cases without a Sun exclusion (operations.sun_exclusion)"
    if case.path.bounded():
        return "only cases without path constraints (path)"
    if t.a_range_km is not None or t.e_range is not None or t.inclination_range_deg is not None:
        return "only targets without ranges"
    return None


@dataclass(frozen=True)
class Resolved:
    """The transfer that multiple shooting found in the full dynamics.

    Before you use the numbers, make sure that `met` is `True`. If `converged` is `False`, the
    transfer is not an optimum.

    Attributes:
        resolve: The settings.
        model: The description of the model.
        segments: The number of segments.
        stop: Why the solver stopped, as in `luneor.design.Solve.stop`.
        converged: `True` if the solver found an optimum.
        met: `True` if the transfer reaches the target.
        iterations: The number of iterations.
        duration_days: The duration [days].
        designed_duration_days: The duration of the design [days].
        propellant_kg: The propellant [kg].
        designed_propellant_kg: The propellant of the design [kg].
        on_share: The part of the duration with the engine on.
        switches: The number of times that the engine switches on or off.
        stages: The number of stages.
        stage_iterations: The number of iterations in each stage. The last value is for the
            optimisation.
        node_turn_deg: The change of the ascending node of the start [deg]. It is 0 if the node is
            not free.
        arrival: The mean elements at the arrival.
        target: The target at the arrival. Its ascending node includes the drift during the
            transfer.
        nodes: The costates, with one row for each costate node and five columns. Each row is a unit
            vector.
        designed_nodes: The costates of the design.
        worst_rows: The five constraints with the largest violations, as pairs of the name and the
            violation divided by the tolerance.
        values: The number of evaluations of the constraints.
        derivatives: The number of evaluations of the partials.
        values_seconds: The time for the constraints [s].
        derivatives_seconds: The time for the partials [s].
        seconds: The full calculation time [s].
        history: The iterations of the solver.
        end_epoch: The epoch of the arrival, in TDB.
        end_icrf: The osculating state at the arrival in ICRF: the position [km] and the velocity
            [km/s].
        end_mass_kg: The mass at the arrival [kg].
        dynamics: The name of the dynamics, if the model is a universe document.
    """

    resolve: design.Resolve
    model: str
    segments: int
    stop: str
    converged: bool
    met: bool
    iterations: int
    duration_days: float
    designed_duration_days: float
    propellant_kg: float
    designed_propellant_kg: float
    on_share: float
    switches: int
    stages: int
    stage_iterations: tuple[int, ...]
    node_turn_deg: float
    arrival: flown.Elements
    target: design.Target
    nodes: np.ndarray
    designed_nodes: np.ndarray
    worst_rows: tuple[tuple[str, float], ...]
    values: int
    derivatives: int
    values_seconds: float
    derivatives_seconds: float
    seconds: float
    history: tuple[lunorbit.problem.SqpIteration, ...]
    end_epoch: str = ""
    end_icrf: np.ndarray | None = None
    end_mass_kg: float = math.nan
    dynamics: str = ""

    @property
    def law_turn_deg(self) -> float:
        """The largest angle between the costates at a node and those of the design [deg]."""
        a = self.nodes / np.linalg.norm(self.nodes, axis=1, keepdims=True)
        b = self.designed_nodes / np.linalg.norm(self.designed_nodes, axis=1, keepdims=True)
        return float(np.degrees(np.arccos(np.clip(np.sum(a * b, axis=1), -1.0, 1.0))).max())

    def summary(self) -> str:
        """Return the results as text, with one sentence on each line."""
        after = f"{self.iterations} iterations and {self.seconds:.0f} s"
        if self.converged and self.met:
            verdict = f"The solver converged after {after}."
        elif self.met:
            verdict = (
                f"The transfer reaches the target, but it is NOT an optimum, after {after} "
                f"({self.stop})."
            )
        else:
            verdict = f"The transfer does NOT reach the target, after {after} ({self.stop})."
        dt = (self.duration_days - self.designed_duration_days) * 24.0
        dm = (self.propellant_kg - self.designed_propellant_kg) * 1e3
        lines = [
            f"Solution in {self.model}, by multiple shooting with {self.segments} segments and "
            f"{self.stages} stages.",
            verdict,
            f"The duration is {self.duration_days:.4f} days ({dt:+.2f} h from the design).",
            f"The propellant is {self.propellant_kg:.3f} kg ({dm:+.1f} g from the design).",
            f"The engine is on for {self.on_share:.1%} of the time.",
            f"The thrust law differs by at most {self.law_turn_deg:.2f} deg from the design.",
        ]
        if self.node_turn_deg != 0.0:
            lines.append(f"The node of the start orbit turned by {self.node_turn_deg:.4f} deg.")
        return "\n".join(lines)

    def to_dict(self) -> dict:
        """Return the results as a dictionary, as in `transfer.json`."""
        r = self.resolve
        return {
            "settings": {
                "segment_days": r.segment_days,
                "stages": r.stages,
                "max_iterations": r.max_iterations,
                "time_limit_s": r.time_limit_s,
                "rtol": r.rtol,
            },
            "model": self.model,
            "dynamics": self.dynamics,
            "end": {
                "epoch": self.end_epoch,
                "icrf_km_km_s": None if self.end_icrf is None else self.end_icrf.tolist(),
                "mass_kg": self.end_mass_kg,
            },
            "segments": self.segments,
            "stop": self.stop,
            "converged": self.converged,
            "met": self.met,
            "iterations": self.iterations,
            "duration_days": self.duration_days,
            "designed_duration_days": self.designed_duration_days,
            "propellant_kg": self.propellant_kg,
            "designed_propellant_kg": self.designed_propellant_kg,
            "on_share": self.on_share,
            "switches": self.switches,
            "stages": self.stages,
            "stage_iterations": list(self.stage_iterations),
            "node_turn_deg": self.node_turn_deg,
            "law_turn_deg": self.law_turn_deg,
            "arrival": {
                "a_km": self.arrival.a_km,
                "e": self.arrival.e,
                "inclination_deg": self.arrival.inclination_deg,
                "node_deg": self.arrival.node_deg,
                "argument_of_perigee_deg": self.arrival.argument_of_perigee_deg,
            },
            "nodes": self.nodes.tolist(),
            "designed_nodes": self.designed_nodes.tolist(),
            "worst_rows": [[name, v] for name, v in self.worst_rows],
            "values": self.values,
            "derivatives": self.derivatives,
            "values_seconds": self.values_seconds,
            "derivatives_seconds": self.derivatives_seconds,
            "seconds": self.seconds,
        }

    COLUMNS = (
        "iteration",
        "objective",
        "infeasibility",
        "stationarity",
        "step",
        "alpha",
        "taken",
        "evaluations",
        "seconds",
    )

    def rows(self):
        """Return the rows of `resolved_iterations.csv`, one for each iteration, in the order of
        `COLUMNS`.
        """
        for it in self.history:
            yield [
                it.iteration,
                it.objective,
                it.infeasibility,
                it.stationarity,
                it.step,
                it.alpha,
                it.taken.strip(),
                it.evaluations,
                it.seconds,
            ]


def _start(transfer: design.Transfer, setup: lunorbit.transfer.TransferSetup) -> np.ndarray:
    """The design's start as an averaged state: the case's, or with the node the design chose."""
    if not transfer.start_node_free:
        return np.asarray(setup.x0, dtype=float)
    h = transfer.history
    return np.asarray(
        lunorbit.transfer.averaged_state(
            float(h.a_km[0]),
            float(h.e[0]),
            math.radians(float(h.inclination_deg[0])),
            math.radians(float(h.node_deg[0])),
            math.radians(float(np.nan_to_num(h.argument_of_perigee_deg[0]))),
            float(h.mass_kg[0]),
        ),
        dtype=float,
    )


def resolve(
    transfer: design.Transfer,
    progress: Callable[[lunorbit.problem.SqpIteration], None] | None = None,
    threads: int = 0,
) -> Resolved:
    """Solve the transfer again in the model of its flight.

    Arguments:
        transfer: The designed transfer. Its case must have a flight. `Flight.resolve` contains the
            settings, and the function uses the defaults if it is `None`.
        progress: A function that lunorbit calls after each iteration, with a
            `lunorbit.problem.SqpIteration`.
        threads: The number of CPU threads. With 0, the function uses the setting of the case.

    Returns:
        The transfer in the full dynamics. If the solver stops before it converges, the function
        does not raise an error. Read `met`, `converged` and `stop`.

    Raises:
        luneor.design.DesignError: Multiple shooting does not support the case, luneor cannot build
            the model, or the solver failed.
    """
    case = transfer.case
    flight = case.flight
    if flight is None:
        raise design.DesignError(
            f"{case.name}: the case has no flight. Add the section 'flight' to give the model in "
            "which luneor solves the transfer again."
        )
    r = flight.resolve or design.Resolve()
    why = refusal(case)
    if why is not None:
        raise design.DesignError(f"{case.name}: multiple shooting supports {why}.")
    clock = time.perf_counter()
    mu = case.body.mu_km3_s2
    duration = transfer.duration_days * 86400.0
    if transfer.perigee_chosen:
        # The design took 0° where every perigee costs it the same; the full dynamics break that
        # symmetry (J3's frozen eccentricity, the field's): free again, as the case has it.
        case = dataclasses.replace(
            case, target=dataclasses.replace(case.target, argument_of_perigee_deg=None)
        )
    setup = design.setup_of(case)
    x0 = _start(transfer, setup)
    free_node = transfer.start_node_free and case.target.node_deg is not None
    fixed = lunorbit.transfer.TransferSetup(
        setup.model, x0, setup.target, nodes=case.settings.nodes
    )
    nodes = np.asarray(transfer.law.costates, dtype=float)
    s = case.settings
    try:
        t0 = lunorbit.Epoch(flight.epoch)
        where = flown.setting(case, flight, t0, transfer.duration_days * 1.15)
        model, axes, mu = where.model, where.axes, where.mu
        start = lunorbit.transfer.coasting_state(
            model,
            t0,
            x0,
            mu=mu,
            true_longitude=math.radians(flight.true_longitude_deg),
            axes=axes,
        )
        out = lunorbit.transfer.full_shooting(
            model,
            t0,
            start.x,
            fixed,
            nodes,
            duration,
            segment=r.segment_days * 86400.0,
            free_node=free_node,
            stages=r.stages,
            threads=threads if threads > 0 else s.threads,
            axes=axes,
            rtol=r.rtol,
            atol=r.rtol,
            max_iterations=r.max_iterations,
            max_seconds=r.time_limit_s,
            progress=progress,
            device=s.device,
        )
    except (lunorbit.Error, ValueError, OSError) as e:
        hint = ""
        if "cannot open" in str(e) or "No such file" in str(e):
            hint = f". {data.HOW_TO_FETCH}"
        raise design.DesignError(f"{case.name}: the multiple shooting failed: {e}{hint}") from e
    worst = sorted(zip(out.rows, out.violations, strict=True), key=lambda q: -abs(q[1]))[:5]
    arrival = np.concatenate([np.asarray(out.arrival, dtype=float)[:5], [0.0]])
    arrival[5] = case.spacecraft.mass_kg - float(out.propellant)
    return Resolved(
        resolve=r,
        model=where.name,
        segments=len(out.times) - 1,
        stop=str(out.stop),
        converged=bool(out.converged),
        met=bool(out.met),
        iterations=int(out.iterations),
        duration_days=float(out.duration) / 86400.0,
        designed_duration_days=transfer.duration_days,
        propellant_kg=float(out.propellant),
        designed_propellant_kg=transfer.propellant_kg,
        on_share=float(out.on_time) / float(out.duration),
        switches=int(out.switches),
        stages=int(out.stages),
        stage_iterations=tuple(int(k) for k in out.stage_iterations),
        node_turn_deg=math.degrees(float(out.node)),
        arrival=flown.Elements.of(arrival),
        target=flown._arrival(case, float(out.duration)),
        nodes=np.asarray(out.nodes, dtype=float),
        designed_nodes=nodes,
        worst_rows=tuple((str(n), float(v)) for n, v in worst),
        values=int(out.values),
        derivatives=int(out.derivatives),
        values_seconds=float(out.values_seconds),
        derivatives_seconds=float(out.derivatives_seconds),
        seconds=time.perf_counter() - clock,
        history=tuple(out.history),
        end_epoch=str(t0 + float(np.asarray(out.times)[-1])),
        end_icrf=flown._icrf(axes, np.asarray(out.states, dtype=float)[-1]),
        end_mass_kg=float(np.asarray(out.masses)[-1]),
        dynamics=where.dynamics,
    )
