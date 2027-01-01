# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The designed transfer solved again in its flight's model by multiple shooting (lunorbit
spec 0030).

The design is made on averaged dynamics; flying its law (`luneor.flown`) shows what the
averaging leaves out. Solving it again in the flight's model gives the transfer the full dynamics
ask for: the law's nodes, the duration and each segment end's state the unknowns, the segments
flown by an integrator (the thrust's arcs exact), the target met by the arrival's coasting mean.
The design is the first guess. The case's `flight` section says where, its `resolve` how:

    flight:
      model: models/full.yaml
      resolve:
        segment: 1 d
        stages: 8

    transfer = design.solve(case)
    result = resolved.resolve(transfer)
    print(result.summary())

lunorbit's multiple shooting takes the fastest transfer at the model's thrust fraction, the arcs at
the nodes, a target without ranges and no path constraints; a case asking for more is refused
before anything is solved. With `eclipses: coast` the engine is off where less than half the Sun's
disc is seen (lunorbit spec 0041: an exact switch, not the design's smooth one); the
flight model must have the Earth's shadow (the built-in `j2` has it). The design's thrust fraction
with eclipses is the share of the time in the light, the shooting's arcs the revolution's: below
100 % the solve has the engine on less than its design, and arrives later. A start node the
design chose is free again (the target's must be given), and so is an argument of perigee it took
as 0° (from a circle every perigee costs the averaged design the same; a real field's do not). A
real gravity field moves the first guess's arrival off the target (one raise in a 20 x 20 field:
0.0030 of eccentricity for 0.0016): `stages` approaches the target in steps from where the first
guess arrives, each solved for the target alone, then the fastest from the last.
"""

from __future__ import annotations

import dataclasses
import math
import time
from collections.abc import Callable
from dataclasses import dataclass

import lunorbit
import numpy as np

from luneor import design, flown


def refusal(case: design.Case) -> str | None:
    """Why lunorbit's multiple shooting cannot take the case (None: it can)."""
    o, t = case.operations, case.target
    if case.objective.minimise != "time":
        return "the fastest transfer alone (objective.minimise: time)"
    if o.thrust_fraction < 1.0 and o.coasts != "nodes":
        return "coasts at the nodes alone (operations.coasts: nodes)"
    if o.excluding:
        return "no Sun exclusion (operations.sun_exclusion)"
    if case.path.bounded():
        return "no path constraints"
    if t.a_range_km is not None or t.e_range is not None or t.inclination_range_deg is not None:
        return "a target without ranges"
    return None


@dataclass(frozen=True)
class Resolved:
    """The transfer solved again in the flight's model: why the solver stopped, the duration and
    the propellant against the design's, the law's nodes against the design's, the stages, the
    arrival's mean elements against the target, the solve's counts and times, and its log."""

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
    on_share: float  # the engine's time on over the duration
    switches: int
    stages: int
    stage_iterations: tuple[int, ...]
    node_turn_deg: float  # the start turned about the pole (a start node free)
    arrival: flown.Elements
    target: design.Target
    nodes: np.ndarray  # the law's unit costates at its nodes (K x 5)
    designed_nodes: np.ndarray
    worst_rows: tuple[tuple[str, float], ...]  # the rows most violated (over their tolerance)
    values: int
    derivatives: int
    values_seconds: float
    derivatives_seconds: float
    seconds: float
    history: tuple[lunorbit.problem.SqpIteration, ...]
    #: Where the transfer ends: the epoch (TDB), the osculating state in ICRF [km, km/s] and the
    #: mass [kg]; the universe's dynamics it was solved in, where the model is one's.
    end_epoch: str = ""
    end_icrf: np.ndarray | None = None
    end_mass_kg: float = math.nan
    dynamics: str = ""

    @property
    def law_turn_deg(self) -> float:
        """The largest angle between a node's costates and the design's [deg]."""
        a = self.nodes / np.linalg.norm(self.nodes, axis=1, keepdims=True)
        b = self.designed_nodes / np.linalg.norm(self.designed_nodes, axis=1, keepdims=True)
        return float(np.degrees(np.arccos(np.clip(np.sum(a * b, axis=1), -1.0, 1.0))).max())

    def summary(self) -> str:
        verdict = (
            "converged"
            if self.converged and self.met
            else "the target met, not optimal"
            if self.met
            else "the target not met"
        )
        dt = (self.duration_days - self.designed_duration_days) * 24.0
        dm = (self.propellant_kg - self.designed_propellant_kg) * 1e3
        turned = (
            f"; the start's node turned {self.node_turn_deg:.4f} deg"
            if self.node_turn_deg != 0.0
            else ""
        )
        return (
            f"solved again in {self.model} by multiple shooting ({self.segments} segments, "
            f"{self.stages} stages): {verdict} ({self.stop}) in {self.iterations} iterations, "
            f"{self.seconds:.0f} s; {self.duration_days:.4f} days ({dt:+.2f} h against the "
            "design), "
            f"propellant {self.propellant_kg:.3f} kg ({dm:+.1f} g), the engine on "
            f"{self.on_share:.1%} of the time, the law's nodes within "
            f"{self.law_turn_deg:.2f} deg of the design's{turned}"
        )

    def to_dict(self) -> dict:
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
        """The solver's log (resolved_iterations.csv)."""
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
    """The transfer solved again where its case's `flight` says, as its `resolve` says (the
    defaults where it says nothing). `progress` hears each of the solver's iterations as it ends.

    Raises DesignError where the case asks for what the multiple shooting cannot take, where the
    model cannot be built or the solver fails outright; a solve that stops without converging is
    returned (its `stop`, `met`)."""
    case = transfer.case
    flight = case.flight
    if flight is None:
        raise design.DesignError(f"{case.name}: the case says nowhere to solve again (flight:)")
    r = flight.resolve or design.Resolve()
    why = refusal(case)
    if why is not None:
        raise design.DesignError(f"{case.name}: solved again in the full dynamics: {why}, for now")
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
            hint = " (the full model's public data: python3 scripts/fetch_data.py)"
        raise design.DesignError(
            f"{case.name}: solving again in the full dynamics: {e}{hint}"
        ) from e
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
