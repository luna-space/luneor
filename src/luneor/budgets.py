# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Calculate the propellant and the time of a mission, line by line with margins.

A budget contains a design case and these lines, in the sequence of the mission:

- The hold: the time on the start orbit before the transfer. Its Δv compensates the drag. luneor
  calculates the drag with a model, or you give the Δv.
- The transfer: luneor designs it for the mass after the hold.
- The navigation: the propellant to correct the errors of the orbit. You give a Δv, a propellant
  mass, or a part of the Δv of the transfer.
- Other lines that you give, for example the station acquisition or the disposal.

The rocket equation changes the Δv of each line, with its margin, into propellant. The propellant to
load is the sum of the lines with the system margin, divided by one minus the residual. The residual
is the part of the propellant that the tank cannot deliver.

Example:
    kind: budget
    name: GTO to GEO, the propellant budget
    design: gto-geo.yaml
    hold:
      duration: 30 d
      delta_v: 2 m/s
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

Notes:
    - A margin that you do not give is 0.
    - In place of `delta_v`, a hold can have a `model` with a drag force. Then luneor calculates the
      drag. This is possible only if the eccentricity of the start orbit is 0.01 or less.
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
    """The time on the start orbit before the transfer.

    Give `model` or `delta_v_m_s`. With `model`, luneor calculates the Δv that compensates the drag
    (`hold_drag`).

    Attributes:
        duration_days: The duration [days].
        epoch: The epoch of the start, in TDB.
        model: The path of a model file that contains a drag force.
        delta_v_m_s: The Δv of the hold [m/s]. If you give it, luneor does not use `model`.
        area_m2: The area of the spacecraft for the drag [m^2]. With the default `None`, luneor uses
            the area in the model file.
        drag_coefficient: The drag coefficient. With the default `None`, luneor uses the coefficient
            in the model file.
        margin: The margin on the Δv. 0.05 is 5 %.
    """

    duration_days: float
    epoch: str = "2027-01-01T00:00:00 TDB"
    model: str | None = None
    delta_v_m_s: float | None = None
    area_m2: float | None = None
    drag_coefficient: float | None = None
    margin: float = 0.0


@dataclass(frozen=True)
class Navigation:
    """The propellant to correct the errors of the orbit.

    Give one of `delta_v_m_s`, `propellant_kg` and `of_transfer`.

    Attributes:
        delta_v_m_s: The Δv [m/s].
        propellant_kg: The propellant [kg].
        of_transfer: The Δv as a part of the Δv of the transfer. 0.05 is 5 %.
        duration_days: The time that the corrections add [days].
        margin: The margin. 0.05 is 5 %.
    """

    delta_v_m_s: float | None = None
    propellant_kg: float | None = None
    of_transfer: float | None = None
    duration_days: float = 0.0
    margin: float = 0.0


@dataclass(frozen=True)
class Given:
    """A line with a value that you give.

    Give `delta_v_m_s` or `propellant_kg`.

    Attributes:
        name: The name of the line.
        delta_v_m_s: The Δv [m/s].
        propellant_kg: The propellant [kg].
        margin: The margin. 0.05 is 5 %.
        duration_days: The duration [days].
    """

    name: str
    delta_v_m_s: float | None = None
    propellant_kg: float | None = None
    margin: float = 0.0
    duration_days: float = 0.0


@dataclass(frozen=True)
class BudgetCase:
    """The input of a budget.

    Attributes:
        design: The design case of the transfer. Its mass is the mass at the start of the hold.
        hold: The hold before the transfer.
        transfer_margin: The margin on the Δv of the transfer. 0.05 is 5 %.
        navigation: The navigation.
        lines: The other lines.
        system_margin: The margin on the propellant of all the lines.
        residual: The part of the propellant that the tank cannot deliver.
        tank_kg: The capacity of the tank [kg]. With the default `None`, luneor does not compare the
            propellant with the tank.
        name: The name of the budget in the results.
    """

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
    """The effect of the drag during a hold.

    Attributes:
        model: The path of the model file.
        area_m2: The area of the spacecraft [m^2].
        drag_coefficient: The drag coefficient.
        mass_kg: The mass [kg].
        decay_m: The decrease of the mean semi-major axis during the hold [m].
        delta_v_m_s: The Δv that corrects this decrease [m/s].
    """

    model: str
    area_m2: float
    drag_coefficient: float
    mass_kg: float
    decay_m: float
    delta_v_m_s: float


@dataclass(frozen=True)
class Line:
    """One line of a budget.

    Attributes:
        name: The name.
        basis: How luneor got the value, as text.
        delta_v_m_s: The Δv without the margin [m/s]. It is NaN if the line has a propellant mass in
            place of a Δv.
        margin: The margin. 0.05 is 5 %.
        propellant_kg: The propellant with the margin [kg].
        mass_before_kg: The mass of the spacecraft before the line [kg].
        mass_after_kg: The mass of the spacecraft after the line [kg].
        duration_days: The duration [days].
    """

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
        """The Δv with the margin [m/s]."""
        return self.delta_v_m_s * (1.0 + self.margin)


def _burn(mass_kg: float, delta_v_m_s: float, exhaust_km_s: float) -> float:
    """The propellant [kg] of a Δv [m/s] from a mass (the rocket equation)."""
    return mass_kg * -math.expm1(-delta_v_m_s * 1e-3 / exhaust_km_s)


def hold_drag(case: design.Case, hold: Hold) -> HoldDrag:
    """Calculate the Δv that compensates the drag during a hold.

    luneor propagates the start orbit in the model for the duration of the hold, without thrust.
    Then it calculates the decrease Δa of the mean semi-major axis. The Δv to correct it with a
    tangential thrust is v Δa / 2a.

    Arguments:
        case: The design case. It gives the start orbit and the mass.
        hold: The hold, with a model.

    Returns:
        The decrease of the semi-major axis, and the Δv.

    Raises:
        luneor.design.DesignError: The hold has no model, the model has no drag, the eccentricity of
            the orbit is more than 0.01, or the propagation failed.

    Example:
        hold = budgets.Hold(30.0, model="models/full.yaml", area_m2=1.0, drag_coefficient=2.2)
        print(budgets.hold_drag(case, hold).delta_v_m_s)
    """
    if hold.model is None:
        raise design.DesignError(
            f"{case.name}: the hold has no model and no Δv. Give a model file to calculate the "
            "drag, or give 'delta_v'."
        )
    if case.start.e > 0.01:
        raise design.DesignError(
            f"{case.name}: the eccentricity of the start orbit is {case.start.e:g}. luneor "
            "calculates the drag of a hold only up to an eccentricity of 0.01. Give the 'delta_v' "
            "of the hold."
        )
    flown_terms: list[tuple[float, float]] = []

    def adjust(description: lunorbit.model.ModelDescription) -> None:
        scales = {p.name: p.value for p in description.parameters}
        drags = [f for f in description.dynamics.forces if type(f).__name__ == "Drag"]
        if not drags:
            raise design.DesignError(
                f"{hold.model}: the model has no drag. Use a model with a drag force, or give the "
                "'delta_v' of the hold."
            )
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
        raise design.DesignError(
            f"{case.name}: luneor cannot calculate the drag of the hold: {e}"
        ) from e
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
    """A budget with its results. Use `Budget.of` to make it.

    Attributes:
        case: The input.
        lines: The lines, in the sequence of the mission.
        transfer: The designed transfer.
        drag: The effect of the drag during the hold. It is `None` if luneor did not calculate it.
    """

    case: BudgetCase
    lines: tuple[Line, ...]
    transfer: design.Transfer
    drag: HoldDrag | None

    @property
    def propellant_kg(self) -> float:
        """The propellant of all the lines, with their margins [kg]."""
        return sum(line.propellant_kg for line in self.lines)

    @property
    def system_kg(self) -> float:
        """The system margin [kg]."""
        return self.case.system_margin * self.propellant_kg

    @property
    def load_kg(self) -> float:
        """The propellant to load [kg]: the lines and the system margin, divided by one minus the
        residual.
        """
        return (self.propellant_kg + self.system_kg) / (1.0 - self.case.residual)

    @property
    def residual_kg(self) -> float:
        """The propellant that the tank cannot deliver [kg]."""
        return self.case.residual * self.load_kg

    @property
    def delta_v_m_s(self) -> float:
        """The Δv of the lines, with their margins [m/s]. It does not include lines with a
        propellant mass.
        """
        return sum(
            line.delta_v_with_margin_m_s for line in self.lines if math.isfinite(line.delta_v_m_s)
        )

    @property
    def duration_days(self) -> float:
        """The duration of all the lines [days]."""
        return sum(line.duration_days for line in self.lines)

    @property
    def dry_mass_kg(self) -> float:
        """The mass at the start minus the propellant to load [kg]."""
        return self.case.design.spacecraft.mass_kg - self.load_kg

    @property
    def fits(self) -> bool | None:
        """`True` if the propellant to load is not more than the capacity of the tank. Without a
        tank, it is `None`.
        """
        return None if self.case.tank_kg is None else self.load_kg <= self.case.tank_kg

    @classmethod
    def of(cls, case: BudgetCase) -> Budget:
        """Calculate a budget.

        The function designs the transfer, with the mass after the hold.

        Arguments:
            case: The input.

        Raises:
            luneor.design.DesignError: The design failed, luneor cannot calculate the drag, or a
                line needs more propellant than the mass of the spacecraft.

        Example:
            budget = budgets.Budget.of(budgets.read_budget("cases/gto-geo-budget.yaml"))
            print(budget.summary())
            budget.write("results/gto-geo-budget")

        Notes:
            If the design does not converge, the function does not raise an error. Make sure that
            `transfer.converged` and `transfer.met` are `True`.
        """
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
                raise design.DesignError(
                    f"{case.name}: the line '{name}' needs {used:.3f} kg of propellant, but the "
                    f"mass of the spacecraft is only {mass:.3f} kg."
                )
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
                    f"calculated: the drag decreases the mean semi-major axis by "
                    f"{drag.decay_m:.1f} m in {h.duration_days:g} days (area {drag.area_m2:g} m², "
                    f"drag coefficient {drag.drag_coefficient:g}, mass {drag.mass_kg:g} kg, "
                    f"start {h.epoch})"
                )
                add("Hold", basis, drag.delta_v_m_s, h.margin, h.duration_days)
        designed = replace(dc, spacecraft=replace(dc.spacecraft, mass_kg=mass))
        transfer = design.solve(designed)
        add(
            "Transfer",
            f"designed for a mass of {mass:.3f} kg, {transfer.revolutions:.0f} revolutions"
            + (
                ""
                if transfer.converged and transfer.met
                else " (NOT an optimum that reaches the target)"
            ),
            transfer.delta_v_m_s,
            case.transfer_margin,
            transfer.duration_days,
        )
        n = case.navigation
        if n is not None:
            if n.of_transfer is not None:
                add(
                    "Navigation",
                    f"{100 * n.of_transfer:g} % of the Δv of the transfer (given)",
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
        """Return the results as text, with one sentence on each line."""
        lines = [
            f"{self.case.name}: {self.load_kg:.3f} kg of propellant to load.",
            f"It contains {self.propellant_kg:.3f} kg for the lines of the budget, "
            f"{self.system_kg:.3f} kg for the system margin and {self.residual_kg:.3f} kg for the "
            "residual.",
            f"The Δv is {self.delta_v_m_s:.1f} m/s, in {self.duration_days:.1f} days.",
        ]
        if self.fits is not None:
            fits = "fits in the tank" if self.fits else "is MORE than the tank can hold"
            lines.append(f"The load {fits} ({self.case.tank_kg:g} kg).")
        return "\n".join(lines)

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
        """Return the rows of `budget.csv`, one for each line, in the order of `COLUMNS`."""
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
        """Return the budget as a dictionary, as in `budget.json`."""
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
        """Write the results to a directory.

        The function writes `report.html`, `budget.json` and `budget.csv`. It writes the results of
        the transfer to the directory `transfer/`.

        Arguments:
            directory: The directory. The function makes it if it does not exist.
            case_file: The budget file. `budget.json` then records its path and its checksum.

        Returns:
            The path of the directory.
        """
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
    """Return the input of a budget from a parsed case file of the kind `budget`.

    Arguments:
        document: The parsed case file.

    Raises:
        luneor.cases.CaseError: The budget file or its design case has an error.
    """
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
                raise cases.fail(
                    h, "model", f"the file {model} does not exist. Give the path of a model file"
                )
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
    """Read a budget file.

    Arguments:
        path: The path of the file.

    Raises:
        luneor.cases.CaseError: The budget file or its design case has an error.
    """
    return budget_of(cases.load(path))
