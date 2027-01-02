# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Write the results as HTML reports.

Each report is one file, and you can open it without a network connection. The file contains the
charts and the JavaScript library plotly that draws them. The colours follow the light or the dark
theme of the browser.

`luneor.design.Transfer.write`, `luneor.sweeps.SweepResult.write` and `luneor.budgets.Budget.write`
call the functions of this module. You can also use `chart`, `trace`, `tile`, `fields` and `page` to
write a report of your own.

Example:
    from luneor import reports

    x = transfer.history.t_days
    figure = reports.chart("Mass", "kg", [reports.trace(x, transfer.history.mass_kg, "mass")])
    html = reports.page("My report", "The mass along the transfer.", reports.cards([figure]))
"""

from __future__ import annotations

import html
import math
from typing import TYPE_CHECKING

import plotly.graph_objects as go

if TYPE_CHECKING:
    from luneor.budgets import Budget
    from luneor.design import Forces, Transfer
    from luneor.flown import Flown
    from luneor.resolved import Resolved
    from luneor.sweeps import SweepResult

# The reference palette (light, dark): the categorical slots in their fixed order, the text and
# the surface. Three light slots (aqua, yellow, magenta) are under 3:1 on the light surface: a
# chart using them has a legend and a table view.
SERIES = {
    "light": ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"],
    "dark": ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181"],
}
THEME = {
    "light": {"text": "#0b0b0b", "muted": "#52514e", "grid": "#e6e5e1", "surface": "#fcfcfb"},
    "dark": {"text": "#f0efec", "muted": "#c3c2b7", "grid": "#34342f", "surface": "#1a1a19"},
}

STYLE = """
.viz-root {
  color-scheme: light;
  --surface-0: #f4f3f0; --surface-1: #fcfcfb; --border: #e6e5e1;
  --text-primary: #0b0b0b; --text-secondary: #52514e; --text-muted: #6f6e69;
  --status-good: #1a7f37; --status-critical: #c62828;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .viz-root {
    color-scheme: dark;
    --surface-0: #121211; --surface-1: #1a1a19; --border: #34342f;
    --text-primary: #f0efec; --text-secondary: #c3c2b7; --text-muted: #9c9b93;
    --status-good: #0ca30c; --status-critical: #e66767;
  }
}
:root[data-theme="dark"] .viz-root {
  color-scheme: dark;
  --surface-0: #121211; --surface-1: #1a1a19; --border: #34342f;
  --text-primary: #f0efec; --text-secondary: #c3c2b7; --text-muted: #9c9b93;
  --status-good: #0ca30c; --status-critical: #e66767;
}
body { margin: 0; background: var(--surface-0); }
.viz-root { font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
  color: var(--text-primary); background: var(--surface-0); padding: 24px 16px 48px; }
main { max-width: 1120px; margin: 0 auto; }
h1 { font-size: 24px; margin: 0 0 4px; }
h2 { font-size: 17px; margin: 32px 0 12px; }
p.lede { color: var(--text-secondary); margin: 0 0 20px; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }
.tile { background: var(--surface-1); border: 1px solid var(--border); border-radius: 8px;
  padding: 12px 14px; }
.tile .label { color: var(--text-secondary); font-size: 13px; }
.tile .value { font-size: 26px; font-weight: 600; font-variant-numeric: tabular-nums; }
.tile .unit { color: var(--text-secondary); font-size: 15px; font-weight: 400; margin-left: 2px; }
.status { font-weight: 600; }
.status.good { color: var(--status-good); }
.status.critical { color: var(--status-critical); }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 12px; }
.grid.wide { grid-template-columns: repeat(auto-fill, minmax(min(460px, 100%), 1fr)); }
.card { background: var(--surface-1); border: 1px solid var(--border); border-radius: 8px;
  padding: 8px 8px 0; min-width: 0; overflow: hidden; }
table { border-collapse: collapse; width: 100%; background: var(--surface-1);
  border: 1px solid var(--border); border-radius: 8px; font-variant-numeric: tabular-nums; }
th, td { text-align: left; padding: 6px 10px; border-bottom: 1px solid var(--border); }
th { color: var(--text-secondary); font-weight: 500; }
td.n { text-align: right; }
.scroll { overflow-x: auto; }
a { color: inherit; }
footer { color: var(--text-muted); font-size: 13px; margin-top: 32px; }
"""

SCRIPT = """
(function () {
  const series = %(series)s, theme = %(theme)s;
  function mode() {
    const t = document.documentElement.dataset.theme;
    if (t === "dark" || t === "light") return t;
    return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  function apply() {
    const m = mode(), t = theme[m], s = series[m];
    document.querySelectorAll(".js-plotly-plot").forEach(function (div) {
      const axes = {};
      Object.keys(div.layout).filter(k => /^[xy]axis/.test(k)).forEach(function (k) {
        axes[k + ".gridcolor"] = t.grid; axes[k + ".linecolor"] = t.grid;
        axes[k + ".zerolinecolor"] = t.grid; axes[k + ".spikecolor"] = t.muted;
        axes[k + ".tickfont.color"] = t.muted; axes[k + ".title.font.color"] = t.muted;
      });
      axes["font.color"] = t.text; axes["title.font.color"] = t.text;
      axes["legend.font.color"] = t.text; axes["hoverlabel.bgcolor"] = t.surface;
      axes["hoverlabel.font.color"] = t.text;
      Plotly.relayout(div, axes);
      const colors = div.data.map(d => s[(d.meta && d.meta.slot) || 0]);
      Plotly.restyle(div, {"line.color": colors, "marker.color": colors});
      // Drawn before the grid had laid out its columns: sized to the card now.
      Plotly.Plots.resize(div);
    });
  }
  window.addEventListener("load", apply);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", apply);
  new MutationObserver(apply).observe(document.documentElement,
    {attributes: true, attributeFilter: ["data-theme"]});
})();
"""


def chart(title: str, y_title: str, traces: list[go.Scatter], legend: bool = False) -> go.Figure:
    """Return a line chart. The horizontal axis is the time from the start of the transfer [days].

    Arguments:
        title: The title.
        y_title: The title of the vertical axis, usually the unit.
        traces: The lines, from `trace`.
        legend: With `True`, the chart has a legend.
    """
    t = THEME["light"]
    fig = go.Figure(traces)
    fig.update_layout(
        title={"text": title, "x": 0.02, "font": {"size": 15, "color": t["text"]}},
        height=300,
        margin={"l": 64, "r": 16, "t": 48, "b": 48},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "system-ui, -apple-system, Segoe UI, sans-serif", "color": t["text"]},
        hovermode="x unified",
        hoverlabel={"bgcolor": t["surface"], "font": {"color": t["text"]}},
        showlegend=legend,
        legend={"orientation": "h", "y": -0.25, "x": 0},
    )
    axis = {
        "gridcolor": t["grid"],
        "linecolor": t["grid"],
        "zerolinecolor": t["grid"],
        "tickfont": {"color": t["muted"]},
        "title": {"font": {"color": t["muted"]}},
        "showspikes": True,
        "spikemode": "across",
        "spikethickness": 1,
        "spikedash": "solid",
        "spikecolor": t["muted"],
    }
    fig.update_xaxes(axis, title_text="days from the start")
    fig.update_yaxes(axis, title_text=y_title)
    return fig


def trace(x, y, name: str, slot: int = 0, fmt: str = ".4f", markers: bool = False) -> go.Scatter:
    """Return one line of a chart.

    Arguments:
        x: The horizontal values.
        y: The vertical values.
        name: The name of the line.
        slot: The index of the colour in `SERIES`, from 0 to 4.
        fmt: The format of the values in the tooltip, for example `".3f"`.
        markers: With `True`, the line has a marker at each value.
    """
    return go.Scatter(
        x=x,
        y=y,
        name=name,
        mode="lines+markers" if markers else "lines",
        line={"width": 2, "color": SERIES["light"][slot]},
        marker={"size": 8, "color": SERIES["light"][slot]},
        meta={"slot": slot},
        hovertemplate=f"{html.escape(name)} %{{y:{fmt}}}<extra></extra>",
    )


def _eccentricity(x, e) -> go.Figure:
    """The eccentricity, rounding noise drawn as zero, on an axis at least 1e-6 tall (a circular
    transfer's e is 1e-18 of noise, which an axis scaled to it shows as a signal)."""
    import numpy as np

    shown = np.where(np.abs(e) < 1e-12, 0.0, e)
    fig = chart("Eccentricity", "", [trace(x, shown, "e", fmt=".2e")])
    fig.update_yaxes(range=[0.0, max(1e-6, 1.1 * float(np.max(shown)))])
    return fig


def _altitudes(x, perigee, apogee) -> go.Figure:
    """The perigee's and the apogee's altitudes: two series on one axis, with a legend and labels at
    the lines' ends."""
    fig = chart(
        "Perigee and apogee altitude",
        "km",
        [
            trace(x, apogee, "apogee", slot=0, fmt=".1f"),
            trace(x, perigee, "perigee", slot=1, fmt=".1f"),
        ],
        legend=True,
    )
    # The labels where the lines are farthest apart (they meet where the orbit becomes circular).
    import numpy as np

    k = int(np.argmax(np.asarray(apogee) - np.asarray(perigee)))
    for name, y, anchor in (("apogee", apogee, "bottom"), ("perigee", perigee, "top")):
        fig.add_annotation(
            x=x[k],
            y=y[k],
            text=name,
            showarrow=False,
            yanchor=anchor,
            yshift=4 if anchor == "bottom" else -4,
            font={"size": 12, "color": THEME["light"]["muted"]},
        )
    return fig


def _orbit_text(a_km, e, i_deg, node_deg, argp_deg, radius_km) -> str:
    size = f"a {a_km:.3f} km, e {e:.6g}"
    if e > 0.0:
        size += (
            f" (altitude {a_km * (1 - e) - radius_km:.1f} × {a_km * (1 + e) - radius_km:.1f} km), "
            f"argument of perigee {argp_deg:.3f}°"
        )
    return f"{size}, i {i_deg:.4f}°, node {node_deg:.3f}°"


def _span(value, span, unit: str, digits: str) -> str:
    """An element of the target: its value, its range, or free."""
    if value is not None:
        return f"{value:{digits}}{unit}"
    if span is None:
        return "free"
    low = "" if span.minimum is None else f"{span.minimum:{digits}}{unit}"
    high = "" if span.maximum is None else f"{span.maximum:{digits}}{unit}"
    if not low:
        return f"at most {high}"
    return f"at least {low}" if not high else f"{low} to {high}"


def _target_text(tg, radius_km) -> str:
    if tg.e is not None and tg.e > 0.0 and tg.a_km is not None:
        argp = tg.argument_of_perigee_deg
        shape = (
            f"e {tg.e:.6g} (altitude {tg.a_km * (1 - tg.e) - radius_km:.1f} × "
            f"{tg.a_km * (1 + tg.e) - radius_km:.1f} km), argument of perigee "
            + ("free" if argp is None else f"{argp:.3f}°")
        )
    elif tg.e == 0.0:
        shape = "circular"
    else:
        shape = "e " + _span(tg.e, tg.e_range, "", ".6g")
        if tg.argument_of_perigee_deg is not None:
            shape += f", argument of perigee {tg.argument_of_perigee_deg:.3f}°"
    node = "node free" if tg.node_deg is None else f"node {tg.node_deg:.3f}°"
    a = _span(tg.a_km, tg.a_range_km, " km", ".3f")
    tolerance = f" (± {tg.tolerance_a_m:g} m)" if tg.a_km is not None else ""
    inclination = _span(tg.inclination_deg, tg.inclination_range_deg, "°", ".4f")
    return f"a {a}{tolerance}, {shape}, i {inclination}, {node}"


def tile(label: str, value: str, unit: str = "") -> str:
    """Return the HTML of a tile with one number.

    Arguments:
        label: The name of the number.
        value: The number as text.
        unit: The unit.
    """
    return (
        f'<div class="tile"><div class="label">{html.escape(label)}</div>'
        f'<div class="value">{html.escape(value)}<span class="unit">{html.escape(unit)}</span>'
        "</div></div>"
    )


def fields(rows: list[tuple[str, str]]) -> str:
    """Return the HTML of a table with two columns: the names and the values."""
    body = "".join(f"<tr><th>{html.escape(k)}</th><td>{html.escape(v)}</td></tr>" for k, v in rows)
    return f"<table>{body}</table>"


def page(title: str, lede: str, body: str) -> str:
    """Return a full HTML page.

    Arguments:
        title: The title of the page. The function escapes its special characters.
        lede: The first sentence below the title. The function escapes its special characters.
        body: The HTML of the page below this sentence.
    """
    import json

    script = SCRIPT % {"series": json.dumps(SERIES), "theme": json.dumps(THEME)}
    return (
        "<!doctype html>\n<html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{html.escape(title)}</title><style>{STYLE}</style></head>"
        f"<body><div class='viz-root'><main><h1>{html.escape(title)}</h1>"
        f"<p class='lede'>{html.escape(lede)}</p>{body}</main></div>"
        f"<script>{script}</script></body></html>\n"
    )


def _signed(values: dict[str, float]) -> str:
    """The differences of `Flown.reached_minus_*` as text."""

    def part(name: str, value, fmt: str, unit: str) -> str:
        return f"{name} free" if value is None else f"{name} {value:{fmt}}{unit}"

    parts = [
        part("a", values["a_m"], "+.1f", " m"),
        part("e", values["e"], "+.2e", ""),
        part("i", values["inclination_deg"], "+.2e", "°"),
    ]
    if "argument_of_perigee_deg" in values:
        parts.append(f"argument of perigee {values['argument_of_perigee_deg']:+.3f}°")
    if "node_deg" in values:
        parts.append(f"node {values['node_deg']:+.3f}°")
    return ", ".join(parts)


def _flight_section(f: Flown, radius_km: float) -> tuple[str, list[go.Figure]]:
    """The law flown: its table and its charts (the flight's mean elements against the design's at
    each revolution)."""
    s = f.start_osculating
    a, e, i = f.last()
    la, le, li = f.largest()
    r = f.reached
    rows = [
        ("Model", f.model),
        ("Axes", f.frame),
        (
            "Start",
            f"{f.flight.epoch}, at the true longitude {f.flight.true_longitude_deg:g}°. The "
            f"osculating elements are a {s.a_km:.3f} km, e {s.e:.6f}, i {s.inclination_deg:.4f}°. "
            "Their mean elements are those of the start orbit "
            f"({f.start_iterations} iterations).",
        ),
        (
            "Flight − design",
            f"at the last revolution: a {a:+.1f} m, e {e:+.2e}, i {i:+.2e}°. The largest in "
            f"{len(f.t_days)} revolutions: a {la:+.1f} m, e {le:+.2e}, i {li:+.2e}°.",
        ),
        (
            "Orbit reached (mean)",
            _orbit_text(
                r.a_km, r.e, r.inclination_deg, r.node_deg, r.argument_of_perigee_deg, radius_km
            )
            .replace("node nan°", "no node (equatorial)")
            .replace("argument of perigee nan°", "no argument of perigee"),
        ),
        ("Reached − target", _signed(f.reached_minus_target())),
        ("Reached − end of the design", _signed(f.reached_minus_designed())),
        ("Propagation", f"{f.steps} steps, {f.seconds:.1f} s"),
    ]
    x = f.t_days
    charts = [
        chart(
            "Flight − design: semi-major axis", "m", [trace(x, f.difference_a_m, "Δa", fmt=".1f")]
        ),
        chart("Flight − design: eccentricity", "", [trace(x, f.difference_e, "Δe", fmt=".2e")]),
        chart(
            "Flight − design: inclination",
            "deg",
            [trace(x, f.difference_inclination_deg, "Δi", fmt=".2e")],
        ),
    ]
    text = (
        f"{fields(rows)}<p>luneor propagated the thrust law in the full dynamics of the model. The "
        "charts show the mean elements of the flight minus those of the design, at each "
        "revolution. These differences are the effects that the averaged dynamics do not "
        "include.</p>"
        "<p>The orbit reached is the mean orbit after the thrust stops. It also contains "
        "short-period terms of the thrust, because the design does not give the position in the "
        "last revolution at which the thrust stops.</p>"
    )
    return text, charts


def _drift_text(t: Transfer) -> str:
    from luneor.design import target_drift

    node_rate, _ = target_drift(t.case)
    if node_rate == 0.0:
        return ""
    return (
        f" at the start. J2 moves it by {math.degrees(node_rate) * 86400.0:+.3f}°/day, to "
        f"{t.case.target.node_deg + math.degrees(node_rate) * t.duration_days * 86400.0:.3f}° at "
        "the arrival."
    )


def _objective_text(t: Transfer) -> str:
    o = t.case.objective
    if o.minimise == "time":
        return "the shortest duration"
    ops = t.case.operations
    form = "one value for the transfer" if o.fraction == "one" else "a value at each costate node"
    return (
        f"the least propellant for {o.duration_days:g} days. The thrust fraction has {form}, "
        f"between {100 * ops.thrust_fraction_min:g} % and {100 * ops.thrust_fraction_max:g} %. "
        f"The result is {t.fraction_text()}."
    )


def _forces_text(f: Forces) -> str:
    """The forces of the design, by name."""
    names = ["the point mass of the central body"]
    names += ["J2"] * f.j2 + ["J3"] * f.j3 + ["the drag"] * (f.drag is not None)
    names += ["the gravity of the Sun"] * f.sun + ["the gravity of the Moon"] * f.moon
    names += ["the gravity of the Earth"] * f.earth
    return ", ".join(names)


def _operations_text(t: Transfer) -> str:
    o = t.case.operations
    shadow = f". The engine is off in the shadow of the {t.case.body.name}." if o.shadowed else ""
    if not t.case.coasting:
        return "continuous thrust" + shadow
    time = "the time in sunlight" if o.shadowed else "each revolution"
    where = (
        "with the thrust arcs at the nodes and the coasts at the antinodes"
        if o.coasts == "nodes"
        else "with the coasts where the thrust has the smallest effect"
    )
    return f"thrust {t.fraction_text()} of {time}, {where}{shadow}"


def _thrust_text(t: Transfer) -> str:
    p = t.thrust
    arcs = sorted(set(p.arcs))
    count = " or ".join(str(a) for a in arcs)
    plural = "s" if arcs != [1] else ""
    shadow = t.case.operations.shadowed
    return (
        f"The engine is on during {t.fraction_text()} of "
        + ("the time in sunlight" if shadow else "each revolution")
        + (f", and it is off in the shadow of the {t.case.body.name}" if shadow else "")
        + f". Each revolution has {count} thrust arc{plural}. The chart shows the thrust as a "
        f"part of the full thrust, against the {p.angle}. The lines are one revolution at the "
        "start, in the middle and at the end of the transfer. In the design, the engine switches "
        "on and off smoothly, over a few degrees."
        + (
            " The three revolutions are the same."
            if float(abs(p.throttle - p.throttle[0]).max()) < 1e-3
            else ""
        )
    )


def _thrust_figure(p) -> go.Figure:
    """The switch over a revolution at three times: three series on one axis, with a legend."""
    traces = [
        trace(p.angle_deg, p.throttle[k], f"{label}, day {p.t_days[k]:.1f}", slot=k, fmt=".3f")
        for k, label in enumerate(p.LABELS)
    ]
    fig = chart("The thrust over a revolution", "part of the full thrust", traces, legend=True)
    fig.update_xaxes(title_text=f"{p.angle} [deg]", range=[0.0, 360.0], dtick=45)
    fig.update_yaxes(range=[-0.02, 1.05])
    fig.update_layout(height=340, margin={"b": 96})
    return fig


def _resolved_section(r: Resolved, t: Transfer) -> str:
    """The design solved again in the flight's model: the verdict, the differences from the
    design, the stages, the arrival, the solve's counts; each law node's turn from the design's."""
    import numpy as np

    verdict = (
        "an optimum that reaches the target"
        if r.converged and r.met
        else "the transfer reaches the target, but it is not an optimum"
        if r.met
        else "the transfer does not reach the target"
    )
    a = r.arrival
    rows = [
        ("Model", r.model),
        ("Result", f"{verdict} ({r.stop}), {r.iterations} iterations, {r.seconds:.0f} s"),
        (
            "Duration",
            f"{r.duration_days:.4f} days, "
            f"{(r.duration_days - r.designed_duration_days) * 24:+.2f} h from the design",
        ),
        (
            "Propellant",
            f"{r.propellant_kg:.3f} kg, "
            f"{(r.propellant_kg - r.designed_propellant_kg) * 1e3:+.1f} g from the design",
        ),
        ("Engine", f"on during {100 * r.on_share:.2f} % of the time, {r.switches} switches"),
        (
            "Thrust law",
            f"the costates are within {r.law_turn_deg:.3f}° of those of the design"
            + (
                f", and the ascending node of the start moved by {r.node_turn_deg:.4f}°"
                if r.node_turn_deg != 0.0
                else ""
            ),
        ),
        (
            "Arrival (mean)",
            f"a {a.a_km:.3f} km, e {a.e:.6f}, i {a.inclination_deg:.5f}°",
        ),
        (
            "Multiple shooting",
            f"{r.segments} segments of {r.resolve.segment_days:g} days, "
            f"{r.stages} stages, then the optimisation "
            f"({', '.join(str(k) for k in r.stage_iterations)} iterations). "
            f"{r.values} evaluations of the constraints in {r.values_seconds:.1f} s, and "
            f"{r.derivatives} of the partials in {r.derivatives_seconds:.1f} s.",
        ),
    ]
    if not (r.converged and r.met) and r.worst_rows:
        rows.append(
            (
                "Largest violations, divided by the tolerance",
                ", ".join(f"{name} {v:.2f}" for name, v in r.worst_rows),
            )
        )
    a_n = r.nodes / np.linalg.norm(r.nodes, axis=1, keepdims=True)
    b_n = r.designed_nodes / np.linalg.norm(r.designed_nodes, axis=1, keepdims=True)
    turns = np.degrees(np.arccos(np.clip(np.sum(a_n * b_n, axis=1), -1.0, 1.0)))
    scale = r.duration_days / r.designed_duration_days
    node_rows = "".join(
        f"<tr><td class='n'>{k}</td><td class='n'>{d * scale:.3f}</td>"
        f"<td class='n'>{v:.4f}</td></tr>"
        for k, (d, v) in enumerate(zip(t.law.t_days, turns, strict=True))
    )
    return (
        "<h2>Solved again in the full dynamics</h2>"
        "<p>luneor solved the transfer again with multiple shooting, in the full dynamics of the "
        "model. The design was the first guess. The free values are the costates at the nodes of "
        "the thrust law, the duration, and the state at the end of each segment. The mean elements "
        "of the orbit after the thrust stops must agree with the target.</p>"
        f"{fields(rows)}"
        "<div class='scroll'><table><tr><th>costate node</th><th>days</th>"
        "<th>angle from the design [°]</th>"
        f"</tr>{node_rows}</table></div>"
    )


def design_report(
    t: Transfer, flight: Flown | None = None, resolved: Resolved | None = None
) -> str:
    """Return the HTML report of a transfer.

    Arguments:
        t: The transfer.
        flight: The flight. If you give it, the report contains its differences from the design.
        resolved: The result of multiple shooting. If you give it, the report contains a section
            about it.
    """
    import lunorbit

    import luneor

    case, h, law = t.case, t.history, t.law
    ok = t.converged and t.met
    status = (
        '<span class="status good">✓ converged, and the transfer reaches the target</span>'
        if ok
        else '<span class="status critical">✗ '
        + (
            "the transfer does not reach the target"
            if not t.met
            else "not converged: the transfer is not an optimum"
        )
        + "</span>"
    )
    tiles = "".join(
        [
            tile("Duration", f"{t.duration_days:.2f}", " days"),
            tile("Δv", f"{t.delta_v_m_s:.2f}", " m/s"),
            tile("Propellant", f"{t.propellant_kg:.3f}", " kg"),
            tile("Revolutions", f"{t.revolutions:.0f}"),
        ]
    )
    s, tg, sc = case.start, case.target, case.spacecraft
    case_rows = [
        (
            "Start (mean)",
            _orbit_text(
                s.a_km,
                s.e,
                s.inclination_deg,
                s.node_deg,
                s.argument_of_perigee_deg,
                case.body.radius_km,
            ),
        ),
        ("Target (mean)", _target_text(tg, case.body.radius_km) + _drift_text(t)),
        ("Objective", _objective_text(t)),
        ("Spacecraft", f"{sc.mass_kg:g} kg, {sc.thrust_mn:g} mN, Isp {sc.isp_s:g} s"),
        ("Forces", _forces_text(case.forces)),
        ("Operations", _operations_text(t)),
    ]
    if t.edelbaum_delta_v_m_s is not None:
        case_rows.append(
            (
                "Edelbaum's Δv",
                f"{t.edelbaum_delta_v_m_s:.3f} m/s (the optimum with continuous thrust needs less)",
            )
        )
    for note in t.notes:
        case_rows.append(("Note", note))
    a = t.accuracy
    flown = (
        "The error at the end, against a propagation of the averaged dynamics, is "
        f"{a.miss_a_m:.2g} m in a, {a.miss_e:.2g} in e and {a.miss_inclination_deg:.2g}° in i."
        if math.isfinite(a.miss_a_m)
        else "The error is not known, because the propagation of the thrust law in the averaged "
        "dynamics failed."
    )
    solver_rows = [
        (
            "Solver",
            f"{t.iterations} iterations, {case.settings.nodes} costate nodes, {case.samples} "
            "points on each revolution",
        ),
        ("Accuracy", f"{a.intervals} intervals ({a.refinements} refinements). {flown}"),
    ]
    x = h.t_days
    charts = [
        chart("Semi-major axis", "km", [trace(x, h.a_km, "a", fmt=".3f")]),
        chart("Inclination", "deg", [trace(x, h.inclination_deg, "i", fmt=".5f")]),
        _eccentricity(x, h.e),
        _altitudes(x, h.perigee_altitude_km, h.apogee_altitude_km),
        chart("Node", "deg", [trace(x, h.node_deg, "node", fmt=".3f")]),
    ]
    import numpy as np

    if np.any(np.isfinite(h.argument_of_perigee_deg)):
        charts.append(
            chart(
                "Argument of perigee",
                "deg",
                [trace(x, h.argument_of_perigee_deg, "argument of perigee", fmt=".3f")],
            )
        )
    charts.append(chart("Mass", "kg", [trace(x, h.mass_kg, "mass", fmt=".3f")]))
    costates = chart(
        "The costates at the nodes of the thrust law (unit vectors)",
        "",
        [
            trace(law.t_days, law.costates[:, j], f"λ {n}", slot=j, markers=True)
            for j, n in enumerate(law.NAMES)
        ],
        legend=True,
    )
    flight_text, flight_charts = ("", [])
    if flight is not None:
        flight_text, flight_charts = _flight_section(flight, case.body.radius_km)
    thrust_charts = [] if t.thrust is None else [_thrust_figure(t.thrust)]
    blocks = []
    for k, fig in enumerate([*charts, costates, *flight_charts, *thrust_charts]):
        blocks.append(
            '<div class="card">'
            + fig.to_html(
                full_html=False,
                include_plotlyjs="inline" if k == 0 else False,
                config={"displayModeBar": False, "responsive": True},
            )
            + "</div>"
        )
    node_head = "".join(f"<th>λ {html.escape(n)}</th>" for n in law.NAMES)
    node_rows = "".join(
        f"<tr><td class='n'>{d:.3f}</td>"
        + "".join(f"<td class='n'>{(v if abs(v) >= 5e-7 else 0.0):+.6f}</td>" for v in row)
        + "</tr>"
        for d, row in zip(law.t_days, law.costates, strict=True)
    )
    body = (
        f"<p>{status}</p><div class='tiles'>{tiles}</div>"
        f"<h2>The case</h2>{fields(case_rows)}"
        f"<h2>The solver</h2>{fields(solver_rows)}"
        f"<h2>Mean elements and mass</h2><div class='grid'>{''.join(blocks[: len(charts)])}</div>"
        + (
            "<h2>The thrust over a revolution</h2>"
            f"<p>{html.escape(_thrust_text(t))}</p>{blocks[-1]}"
            if t.thrust is not None
            else ""
        )
        + f"<h2>The thrust law</h2>{blocks[len(charts)]}"
        f"<div class='scroll'><table><tr><th>days</th>{node_head}</tr>{node_rows}</table></div>"
        + (
            f"<h2>The flight</h2>{flight_text}"
            f"<div class='grid'>{''.join(blocks[len(charts) + 1 :])}</div>"
            if flight is not None
            else ""
        )
        + (_resolved_section(resolved, t) if resolved is not None else "")
        + "<p>The data of the charts: <a href='history.csv'>history.csv</a>, "
        "<a href='law.csv'>law.csv</a>"
        + (", <a href='thrust.csv'>thrust.csv</a>" if t.thrust is not None else "")
        + (", <a href='flight.csv'>flight.csv</a>" if flight is not None else "")
        + (
            ", <a href='resolved_iterations.csv'>resolved_iterations.csv</a>"
            if resolved is not None
            else ""
        )
        + ". The numbers: <a href='transfer.json'>transfer.json</a>.</p>"
        f"<footer>luneor {luneor.__version__}, lunorbit {lunorbit.__version__}. Averaged "
        "dynamics, Hermite–Simpson collocation and the solver LUNOPT.</footer>"
    )
    # The ends are the design's own: a target's element may be free or a range, with no value.
    kind = (
        "The fastest transfer"
        if case.objective.minimise == "time"
        else "The least propellant for a given duration"
    )
    lede = (
        f"{kind}: a {h.a_km[0]:.0f} → {h.a_km[-1]:.0f} km, e {h.e[0]:.4f} → {h.e[-1]:.4f}, "
        f"i {h.inclination_deg[0]:.2f}° → {h.inclination_deg[-1]:.2f}°."
    )
    return page(case.name, lede, body)


def cards(figures: list[go.Figure]) -> str:
    """Return the HTML of some charts, each in its own card.

    The HTML of the first chart contains the JavaScript of plotly. For this reason, call this
    function only one time for each page.
    """
    out = []
    for k, fig in enumerate(figures):
        out.append(
            '<div class="card">'
            + fig.to_html(
                full_html=False,
                include_plotlyjs="inline" if k == 0 else False,
                config={"displayModeBar": False, "responsive": True},
            )
            + "</div>"
        )
    return "".join(out)


def cell(value) -> str:
    """Return a value as the text of a table cell. NaN gives an empty text."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return "" if math.isnan(value) else f"{value:.6g}"
    return html.escape(str(value))


def sweep_report(r: SweepResult) -> str:
    """Return the HTML report of a sweep.

    The charts show the results against the first variable, with one line for each combination of
    the other variables. They show only the points without an error that converged and reach the
    target. If there are more than five combinations, the report has only the table.
    """
    import lunorbit

    import luneor
    from luneor.sweeps import OUTPUTS, REACHED

    s = r.sweep
    first, rest = s.variables[0], s.variables[1:]
    good = [o for o in r.outcomes if o.ok]
    tiles = [tile("Points", f"{len(r.outcomes)}"), tile("Converged, target reached", f"{r.ok}")]
    if good:
        d = [o.duration_days for o in good]
        m = [o.propellant_kg for o in good]
        tiles.append(tile("Duration", f"{min(d):.1f}–{max(d):.1f}", " days"))
        tiles.append(tile("Propellant", f"{min(m):.3f}–{max(m):.3f}", " kg"))
    groups: dict[tuple, list] = {}
    for o in r.outcomes:
        groups.setdefault(tuple(str(v) for v in o.values[1:]), []).append(o)
    position = {str(v): k for k, v in enumerate(first.values)}
    x_all = first.axis_values()

    def series(get, title: str, unit: str, fmt: str, floor: bool) -> go.Figure:
        """A result against the first variable, with a line for each combination of the others.

        With `floor`, the height of the axis is at least 2 % of the values. Then a result that
        almost does not change (the Δv for different thrusts) looks flat.
        """
        traces = []
        ys = []
        for slot, (key, members) in enumerate(groups.items()):
            x = [x_all[position[str(o.values[0])]] for o in members]
            y = [get(o) if o.ok else math.nan for o in members]
            ys += [v for v in y if math.isfinite(v)]
            name = ", ".join(
                f"{v.key.rsplit('.', 1)[-1]} {value}" for v, value in zip(rest, key, strict=True)
            )
            traces.append(trace(x, y, name or title, slot=slot, fmt=fmt, markers=True))
        legend = len(groups) > 1
        fig = chart(title, unit, traces, legend=legend)
        fig.update_xaxes(
            title_text=first.label,
            type={"number": "linear", "epoch": "date"}.get(first.kind, "category"),
        )
        if legend:
            # A row per line below the axis's title.
            fig.update_layout(
                height=320 + 20 * len(groups),
                margin={"b": 76 + 20 * len(groups)},
                legend={"y": -0.3, "yanchor": "top"},
            )
        if floor and ys:
            low, high = min(ys), max(ys)
            span = max(high - low, 0.02 * max(abs(low), abs(high)))
            middle = 0.5 * (low + high)
            fig.update_yaxes(range=[middle - 0.6 * span, middle + 0.6 * span])
        return fig

    charts: list[go.Figure] = []
    note = ""
    if len(groups) <= len(SERIES["light"]):
        for name, title, unit, fmt in OUTPUTS:
            charts.append(series(lambda o, n=name: getattr(o, n), title, unit, fmt, True))
        if s.fly:
            for key, title, unit, fmt in REACHED:
                charts.append(
                    series(
                        lambda o, k=key: (o.reached_minus_target or {}).get(k, math.nan),
                        title,
                        unit,
                        fmt,
                        False,
                    )
                )
    else:
        note = (
            f"<p>The other variables have {len(groups)} combinations. A chart can show a maximum "
            f"of {len(SERIES['light'])} lines, so this report has no charts. All the points are in "
            "the table and in sweep.csv.</p>"
        )
    head = "".join(f"<th>{html.escape(c)}</th>" for c in r.columns())
    body_rows = "".join(
        "<tr>" + "".join(f"<td class='n'>{cell(v)}</td>" for v in row) + "</tr>" for row in r.rows()
    )
    variables = fields(
        [(v.key, ", ".join(str(x) for x in v.values) + f" ({len(v.values)})") for v in s.variables]
    )
    base = s.base["path"] if s.base else "from Python"
    about = fields([("Design case", base), ("Flight", "yes" if s.fly else "no")])
    body = (
        f"<div class='tiles'>{''.join(tiles)}</div>"
        f"<h2>The sweep</h2>{about}"
        f"<h2>The variables</h2>{variables}"
        + (f"<h2>The results</h2><div class='grid'>{cards(charts)}</div>" if charts else note)
        + f"<h2>The points</h2><div class='scroll'><table><tr>{head}</tr>{body_rows}</table></div>"
        "<p>The data: <a href='sweep.csv'>sweep.csv</a>, <a href='sweep.json'>sweep.json</a>. "
        "The table shows all the points. The charts show only the points without an error that "
        "converged and reach the target.</p>"
        f"<footer>luneor {luneor.__version__}, lunorbit {lunorbit.__version__}. "
        f"{len(r.outcomes)} designs in {r.seconds:.1f} s with {r.processes} processes.</footer>"
    )
    lede = (
        f"A transfer for each of the {len(r.outcomes)} points of the grid: "
        + " × ".join(f"{v.key} ({len(v.values)})" for v in s.variables)
        + "."
    )
    return page(s.name, lede, body)


def budget_report(b: Budget) -> str:
    """Return the HTML report of a budget."""
    import lunorbit

    import luneor

    c = b.case
    if b.fits is None:
        status = ""
    elif b.fits:
        status = (
            f'<p><span class="status good">✓ the propellant fits in the tank: '
            f"{b.load_kg:.3f} kg of {c.tank_kg:g} kg</span></p>"
        )
    else:
        status = (
            f'<p><span class="status critical">✗ the propellant does not fit in the tank: '
            f"{b.load_kg:.3f} kg, and the capacity is {c.tank_kg:g} kg</span></p>"
        )
    t = b.transfer
    if not (t.converged and t.met):
        status += (
            '<p><span class="status critical">✗ the transfer is not an optimum that reaches '
            "the target. Do not use its line.</span></p>"
        )
    tiles = "".join(
        [
            tile("Propellant to load", f"{b.load_kg:.3f}", " kg"),
            tile("Δv with margins", f"{b.delta_v_m_s:.1f}", " m/s"),
            tile("Duration", f"{b.duration_days:.1f}", " days"),
            tile("Dry mass", f"{b.dry_mass_kg:.2f}", " kg"),
        ]
    )

    def number(value: float, fmt: str) -> str:
        return "" if not math.isfinite(value) else format(value, fmt)

    rows = "".join(
        "<tr>"
        f"<th>{html.escape(line.name)}</th>"
        f"<td class='n'>{number(line.delta_v_m_s, '.2f')}</td>"
        f"<td class='n'>{100 * line.margin:g} %</td>"
        f"<td class='n'>{number(line.delta_v_with_margin_m_s, '.2f')}</td>"
        f"<td class='n'>{line.propellant_kg:.4f}</td>"
        f"<td class='n'>{line.mass_after_kg:.3f}</td>"
        f"<td class='n'>{number(line.duration_days, '.2f') if line.duration_days else ''}</td>"
        f"<td>{html.escape(line.basis)}</td>"
        "</tr>"
        for line in b.lines
    )
    totals = [
        ("Sum of the lines", b.propellant_kg),
        (f"System margin, {100 * c.system_margin:g} % of the lines", b.system_kg),
        (f"Residual, {100 * c.residual:g} % of the propellant to load", b.residual_kg),
        ("Propellant to load", b.load_kg),
    ]
    total_rows = "".join(
        f"<tr><th>{html.escape(k)}</th><td colspan='3'></td><td class='n'>{v:.4f}</td>"
        "<td colspan='3'></td></tr>"
        for k, v in totals
    )
    table = (
        "<div class='scroll'><table><tr><th>line</th><th>Δv [m/s]</th><th>margin</th>"
        "<th>Δv with margin [m/s]</th><th>propellant [kg]</th><th>mass after [kg]</th>"
        f"<th>days</th><th>basis</th></tr>{rows}{total_rows}</table></div>"
    )
    sc = c.design.spacecraft
    case_rows = [
        ("Design case", t.case.name),
        ("Spacecraft", f"{sc.mass_kg:g} kg at the start, {sc.thrust_mn:g} mN, Isp {sc.isp_s:g} s"),
        (
            "Transfer",
            f"{t.duration_days:.2f} days, Δv {t.delta_v_m_s:.2f} m/s, "
            f"{t.revolutions:.0f} revolutions",
        ),
    ]
    if c.tank_kg is not None:
        case_rows.append(("Tank", f"{c.tank_kg:g} kg"))
    drag = ""
    if b.drag is not None:
        d = b.drag
        drag = "<h2>The drag during the hold</h2>" + fields(
            [
                ("Model", d.model),
                (
                    "Spacecraft",
                    f"{d.area_m2:g} m², drag coefficient {d.drag_coefficient:g}, {d.mass_kg:g} kg",
                ),
                ("Decrease of the mean semi-major axis", f"{d.decay_m:.1f} m"),
                ("Δv to correct it", f"{d.delta_v_m_s:.3f} m/s (v Δa / 2a)"),
            ]
        )
    body = (
        f"{status}<div class='tiles'>{tiles}</div>"
        f"<h2>The lines</h2>{table}"
        "<p>The rocket equation gives the propellant of a line from the mass before it and the Δv "
        "with its margin. If a line has a propellant mass in place of a Δv, luneor adds only the "
        "margin. luneor does not calculate the navigation: the case gives its value.</p>"
        f"<h2>The case</h2>{fields(case_rows)}{drag}"
        "<p>The data: <a href='budget.csv'>budget.csv</a>, <a href='budget.json'>budget.json</a>. "
        "The report of the transfer: <a href='transfer/report.html'>transfer/report.html</a>.</p>"
        f"<footer>luneor {luneor.__version__}, lunorbit {lunorbit.__version__}.</footer>"
    )
    lede = (
        f"The propellant and the duration of {t.case.name}, line by line. The margins are those of "
        "the case: luneor does not add other margins."
    )
    return page(c.name, lede, body)
