# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Budgets: a transfer's propellant and time, line by line, with their margins.

A budget takes a design case and lists what the mission spends, in order:

    hold         the days at the start orbit before the raising (commissioning): the drag made
                 up, computed from a model file's drag or given as a Δv
    transfer     the designed transfer (the design tool's fastest), from the mass after the hold
    navigation   what the dispersions add at the chosen percentile: given, as a share of the
                 transfer's Δv or as a Δv
    lines        what else the analyst lists: station acquisition, collision avoidance, disposal
    margins      on the whole: a system margin, and the residual the tank cannot deliver

Each line's Δv, with its own margin, becomes propellant by the rocket equation from the mass at
the line's start; a line may give its propellant instead. The load is the lines' propellant with
the system margin, over one minus the residual; it is checked against the tank where one is given.

    kind: budget
    name: GTO to GEO, the propellant budget
    design: gto-geo.yaml
    hold:
      epoch: 2027-01-01T00:00:00 TDB
      duration: 30 d
      model: ../models/full.yaml
      area: 1 m^2
      drag_coefficient: 2.2
      margin: 20 %
    transfer:
      margin: 5 %
    navigation:
      of_transfer: 5 %
      duration: 3 d
    lines:
      - name: Station acquisition
        delta_v: 10 m/s
        margin: 5 %
    margins:
      system: 2 %
      residual: 2 %
    tank:
      capacity: 150 kg

Every margin is the case file's: none is assumed. In Python, `Budget.of(BudgetCase(...))`.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import lunorbit
import numpy as np

from luneor import cases, design, flown, tables
from luneor.results import Results, provenance

KIND = tables.BUDGET


@dataclass(frozen=True)
class Hold:
    """The days at the start orbit before the raising. The drag is made up: computed from the
    drag of `model` (a model file) at `epoch`, with the spacecraft's `area_m2` and
    `drag_coefficient` where given (else the model file's), or given as `delta_v_m_s`."""

    duration_days: float
    epoch: str = "2027-01-01T00:00:00 TDB"
    model: str | None = None
    delta_v_m_s: float | None = None
    area_m2: float | None = None
    drag_coefficient: float | None = None
    margin: float = 0.0


@dataclass(frozen=True)
class Navigation:
    """The stochastic part at the chosen percentile, one of: a Δv, a propellant, or a fraction of
    the transfer's Δv (as ESA's margin philosophy states navigation with electric propulsion); and
    the days it adds."""

    delta_v_m_s: float | None = None
    propellant_kg: float | None = None
    of_transfer: float | None = None
    duration_days: float = 0.0
    margin: float = 0.0


@dataclass(frozen=True)
class Given:
    """A line the analyst gives: a Δv or a propellant, its margin, the days it takes."""

    name: str
    delta_v_m_s: float | None = None
    propellant_kg: float | None = None
    margin: float = 0.0
    duration_days: float = 0.0


@dataclass(frozen=True)
class BudgetCase:
    """A budget: the design case, the hold, the transfer's margin, the navigation, the further
    lines, the system margin and the residual (fractions), the tank's capacity."""

    design: design.Case
    hold: Hold | None = None
    transfer_margin: float = 0.0
    navigation: Navigation | None = None
    lines: tuple[Given, ...] = ()
    system_margin: float = 0.0
    residual: float = 0.0
    tank_kg: float | None = None
    name: str = "budget"


@dataclass(frozen=True)
class HoldDrag:
    """The drag over the hold: the model, the area and the coefficient flown, the mean semi-major
    axis lost, and the Δv that restores it."""

    model: str
    area_m2: float
    drag_coefficient: float
    mass_kg: float
    decay_m: float
    delta_v_m_s: float


@dataclass(frozen=True)
class Line:
    """A line of the budget: its Δv (NaN where given as propellant) and margin, its propellant
    with the margin, the mass before and after it, the days it takes, how it was obtained."""

    name: str
    basis: str
    delta_v_m_s: float
    margin: float
    propellant_kg: float
    mass_before_kg: float
    mass_after_kg: float
    duration_days: float

    @property
    def delta_v_with_margin_m_s(self) -> float:
        return self.delta_v_m_s * (1.0 + self.margin)


def _burn(mass_kg: float, delta_v_m_s: float, exhaust_km_s: float) -> float:
    """The propellant [kg] of a Δv [m/s] from a mass (the rocket equation)."""
    return mass_kg * -math.expm1(-delta_v_m_s * 1e-3 / exhaust_km_s)


def hold_drag(case: design.Case, hold: Hold) -> HoldDrag:
    """The drag over the hold, by propagation in the model file: the start's osculating state from
    its mean elements (lunorbit spec 0028 (28)), coasting for the hold's days, the mean semi-major
    axis at either end (27); the Δv that restores it by tangential thrust on a near-circular orbit,
    v Δa / 2a (Gauss's equation for a)."""
    if hold.model is None:
        raise design.DesignError(f"{case.name}: the hold has no model to compute its drag")
    if case.start.e > 0.01:
        raise design.DesignError(
            f"{case.name}: a hold on an eccentric orbit (e {case.start.e:g}) is not budgeted yet: "
            "give its delta_v"
        )
    flown_terms: list[tuple[float, float]] = []

    def adjust(description: lunorbit.model.ModelDescription) -> None:
        scales = {p.name: p.value for p in description.parameters}
        drags = [f for f in description.dynamics.forces if type(f).__name__ == "Drag"]
        if not drags:
            raise design.DesignError(f"{hold.model}: no drag in the model")
        for f in drags:
            scale = scales.get(f.scale, 1.0) if f.scale else 1.0
            if hold.area_m2 is not None:
                f.area = hold.area_m2 * 1e-6  # km^2
            if hold.drag_coefficient is not None:
                f.cd = hold.drag_coefficient / scale
            flown_terms.append((f.area * 1e6, f.cd * scale))

    mu = case.body.mu_km3_s2
    try:
        t0 = lunorbit.Epoch(hold.epoch)
        flight = design.Flight(model=hold.model, epoch=hold.epoch)
        model = flown.model_of(case, flight, t0, hold.duration_days, adjust)
        axes = np.asarray(lunorbit.transfer.equator_axes(model, t0))
        x0 = design.setup_of(case).x0
        start = lunorbit.transfer.coasting_state(model, t0, x0, mu=mu, axes=axes)
        t1 = t0 + hold.duration_days * 86400.0
        arc = lunorbit.model.propagate(
            model, t0, np.asarray(start.x), t1, rtol=flown.RTOL, atol=flown.RTOL
        )
        means = [
            lunorbit.transfer.coasting_mean(model, t, np.asarray(x), mu=mu, axes=axes)
            for t, x in ((t0, start.x), (t1, arc.state(t1)))
        ]
    except (lunorbit.Error, ValueError, OSError) as e:
        raise design.DesignError(f"{case.name}: the hold's drag: {e}") from e
    a0, a1 = (lunorbit.transfer.averaged_elements(m)["a"] for m in means)
    decay = max(0.0, a0 - a1)
    v = math.sqrt(mu / a0)
    area, cd = flown_terms[0]
    return HoldDrag(
        model=hold.model,
        area_m2=area,
        drag_coefficient=cd,
        mass_kg=case.spacecraft.mass_kg,
        decay_m=decay * 1e3,
        delta_v_m_s=v * decay / (2.0 * a0) * 1e3,
    )


@dataclass(frozen=True)
class Budget:
    """A budget made: its lines in order, the transfer designed, the hold's drag where computed,
    and the totals."""

    case: BudgetCase
    lines: tuple[Line, ...]
    transfer: design.Transfer
    drag: HoldDrag | None

    @property
    def propellant_kg(self) -> float:
        """The lines' propellant, each with its margin."""
        return sum(line.propellant_kg for line in self.lines)

    @property
    def system_kg(self) -> float:
        return self.case.system_margin * self.propellant_kg

    @property
    def load_kg(self) -> float:
        """The propellant to load: the lines and the system margin, over one minus the residual."""
        return (self.propellant_kg + self.system_kg) / (1.0 - self.case.residual)

    @property
    def residual_kg(self) -> float:
        return self.case.residual * self.load_kg

    @property
    def delta_v_m_s(self) -> float:
        """The lines' Δv with their margins (the lines given as propellant left out)."""
        return sum(
            line.delta_v_with_margin_m_s for line in self.lines if math.isfinite(line.delta_v_m_s)
        )

    @property
    def duration_days(self) -> float:
        return sum(line.duration_days for line in self.lines)

    @property
    def dry_mass_kg(self) -> float:
        """The start's mass less the load: the dry mass the budget leaves."""
        return self.case.design.spacecraft.mass_kg - self.load_kg

    @property
    def fits(self) -> bool | None:
        """The load within the tank (None: no tank given)."""
        return None if self.case.tank_kg is None else self.load_kg <= self.case.tank_kg

    @classmethod
    def of(cls, case: BudgetCase) -> Budget:
        """Makes the budget: the hold, then the transfer designed from the mass after it, the
        navigation, the further lines."""
        dc = case.design
        exhaust = dc.spacecraft.exhaust_km_s
        lines: list[Line] = []
        mass = dc.spacecraft.mass_kg

        def add(name, basis, dv, margin, days, propellant=None) -> None:
            nonlocal mass
            if propellant is None:
                used = _burn(mass, dv * (1.0 + margin), exhaust)
            else:
                used = propellant * (1.0 + margin)
            if used >= mass:
                raise design.DesignError(f"{case.name}: {name} needs more than the mass left")
            lines.append(Line(name, basis, dv, margin, used, mass, mass - used, days))
            mass -= used

        drag = None
        h = case.hold
        if h is not None:
            if h.delta_v_m_s is not None:
                add("Hold", "given", h.delta_v_m_s, h.margin, h.duration_days)
            else:
                drag = hold_drag(dc, h)
                basis = (
                    f"drag made up: {drag.decay_m:.1f} m of mean a lost in {h.duration_days:g} "
                    f"days ({drag.area_m2:g} m², Cd {drag.drag_coefficient:g}, "
                    f"{drag.mass_kg:g} kg, {h.epoch})"
                )
                add("Hold", basis, drag.delta_v_m_s, h.margin, h.duration_days)
        designed = replace(dc, spacecraft=replace(dc.spacecraft, mass_kg=mass))
        transfer = design.solve(designed)
        add(
            "Transfer",
            f"the fastest transfer from {mass:.3f} kg, {transfer.revolutions:.0f} revolutions"
            + ("" if transfer.converged and transfer.met else " (NOT converged or not met)"),
            transfer.delta_v_m_s,
            case.transfer_margin,
            transfer.duration_days,
        )
        n = case.navigation
        if n is not None:
            if n.of_transfer is not None:
                add(
                    "Navigation",
                    f"{100 * n.of_transfer:g} % of the transfer's Δv (given)",
                    n.of_transfer * transfer.delta_v_m_s,
                    n.margin,
                    n.duration_days,
                )
            elif n.propellant_kg is not None:
                add("Navigation", "given", math.nan, n.margin, n.duration_days, n.propellant_kg)
            else:
                add("Navigation", "given", n.delta_v_m_s, n.margin, n.duration_days)
        for g in case.lines:
            if g.propellant_kg is not None:
                add(g.name, "given", math.nan, g.margin, g.duration_days, g.propellant_kg)
            else:
                add(g.name, "given", g.delta_v_m_s, g.margin, g.duration_days)
        return cls(case, tuple(lines), transfer, drag)

    def summary(self) -> str:
        tank = ""
        if self.fits is not None:
            tank = f"; {'within' if self.fits else 'OVER'} the tank's {self.case.tank_kg:g} kg"
        return (
            f"{self.case.name}: load {self.load_kg:.3f} kg of propellant (the lines "
            f"{self.propellant_kg:.3f} kg, system margin {self.system_kg:.3f} kg, residual "
            f"{self.residual_kg:.3f} kg), Δv {self.delta_v_m_s:.1f} m/s, "
            f"{self.duration_days:.1f} days{tank}"
        )

    COLUMNS = (
        "line",
        "delta_v_m_s",
        "margin",
        "delta_v_with_margin_m_s",
        "propellant_kg",
        "mass_before_kg",
        "mass_after_kg",
        "duration_days",
        "basis",
    )

    def rows(self) -> list[list]:
        return [
            [
                line.name,
                line.delta_v_m_s,
                line.margin,
                line.delta_v_with_margin_m_s,
                line.propellant_kg,
                line.mass_before_kg,
                line.mass_after_kg,
                line.duration_days,
                line.basis,
            ]
            for line in self.lines
        ]

    def to_dict(self) -> dict:
        c = self.case
        return {
            "name": c.name,
            "design": self.transfer.case.name,
            "lines": [{**asdict(line)} for line in self.lines],
            "hold_drag": None if self.drag is None else asdict(self.drag),
            "totals": {
                "lines_propellant_kg": self.propellant_kg,
                "system_margin": c.system_margin,
                "system_margin_kg": self.system_kg,
                "residual": c.residual,
                "residual_kg": self.residual_kg,
                "load_kg": self.load_kg,
                "delta_v_m_s": self.delta_v_m_s,
                "duration_days": self.duration_days,
                "start_mass_kg": c.design.spacecraft.mass_kg,
                "dry_mass_kg": self.dry_mass_kg,
                "tank_kg": c.tank_kg,
                "fits": self.fits,
            },
            "transfer": {
                "converged": self.transfer.converged,
                "met": self.transfer.met,
                "duration_days": self.transfer.duration_days,
                "delta_v_m_s": self.transfer.delta_v_m_s,
                "propellant_kg": self.transfer.propellant_kg,
            },
        }

    def write(self, directory: str | Path, case_file: cases.Document | None = None) -> Path:
        """Writes the results directory: budget.json, budget.csv (a row per line), report.html,
        and the transfer's own results in transfer/. Returns the directory."""
        from luneor import reports

        out = Results(directory)
        out.write_json(
            "budget.json", {"provenance": provenance(case_file), "budget": self.to_dict()}
        )
        out.write_csv("budget.csv", list(self.COLUMNS), self.rows())
        out.write_text("report.html", reports.budget_report(self))
        self.transfer.write(out.path("transfer"))
        return out.directory


# The case file.


def budget_of(document: cases.Document) -> BudgetCase:
    """The budget of a parsed case file (`kind: budget`), read by its table
    (`tables.BUDGET_CASE`)."""
    top = cases.read(document, tables.BUDGET_CASE)
    path = Path(top["design"])
    case = design.case_of(cases.load(path if path.is_absolute() else document.path.parent / path))
    hold = None
    if (h := top["hold"]) is not None:
        if h.chosen("amount") == "delta_v":
            hold = Hold(h["duration"], delta_v_m_s=h["delta_v"], margin=h["margin"])
        else:
            model = Path(h["model"])
            model = model if model.is_absolute() else (document.path.parent / model).resolve()
            if not model.is_file():
                raise cases.fail(h, "model", f"no model file {model}")
            hold = Hold(
                h["duration"],
                epoch=h["epoch"],
                model=str(model),
                area_m2=h["area"],
                drag_coefficient=h["drag_coefficient"],
                margin=h["margin"],
            )
    navigation = None
    if (n := top["navigation"]) is not None:
        navigation = Navigation(
            delta_v_m_s=n["delta_v"],
            propellant_kg=n["propellant"],
            of_transfer=n["of_transfer"],
            duration_days=n["duration"],
            margin=n["margin"],
        )
    lines = tuple(
        Given(
            name=s["name"],
            delta_v_m_s=s["delta_v"],
            propellant_kg=s["propellant"],
            margin=s["margin"],
            duration_days=s["duration"],
        )
        for s in top["lines"]
    )
    tank = top["tank"]
    return BudgetCase(
        design=case,
        hold=hold,
        transfer_margin=top["transfer"]["margin"],
        navigation=navigation,
        lines=lines,
        system_margin=top["margins"]["system"],
        residual=top["margins"]["residual"],
        tank_kg=None if tank is None else tank["capacity"],
        name=top["name"] or document.path.stem,
    )


def read_budget(path: str | Path) -> BudgetCase:
    """Reads a budget case file."""
    return budget_of(cases.load(path))
