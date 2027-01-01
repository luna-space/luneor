# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The case files' tables: every kind's keys, their types, units, defaults and limits, declared once
(lunorbit's spec 0032 section 8.4, `lunorbit.config`). The readers (`design.case_of` and the others)
read a case file through them: lunorbit's parser, block style only, every error found at once and
located by line and column, a misspelt key refused with "did you mean". Their checks across keys
(the apogee above the perigee, a duration with the least propellant only) follow the read. A form
for a design case can be made from the design table (`form` annotations: the labels, help, what an
empty field means, the sections' titles), and `luneor schema KIND` writes a kind's JSON Schema for
editors.

The values are in the units the readers want (a quantity read into its field's unit by lunorbit's
unit grammar, a percentage a fraction). Defaults are the dataclasses'.
"""

from __future__ import annotations

import math

from lunorbit import config as c

#: The kinds of case file and the command that runs each.
DESIGN = "design"
BUDGET = "budget"
SWEEP = "sweep"

PLACEMENTS = ("nodes", "effectivity")
ECLIPSES = ("thrust", "coast")  # not "off": YAML 1.1 reads it as false
DEVICES = ("cpu", "gpu")
BUILT_IN_MODEL = "j2"
#: The epoch of a flight and a hold where the case gives none.
EPOCH = "2027-01-01T00:00:00 TDB"
ATTITUDE_OPTIONS = ("profile", "joint")

LENGTH = ("km", "m")
SMALL_LENGTH = ("m", "km")
ANGLE = ("deg", "rad")
DURATION = ("d", "h")
TIME_LIMIT = ("min", "s", "h")


def percent(key: str, doc: str, default: float, *, at_most: float = 1.0, **form) -> c.Field:
    """A percentage written with its sign ("5 %"), read as a fraction: a bare number is refused,
    5 and 0.05 both reading as something."""
    return c.ratio(
        key, doc, default=default, at_least=0.0, at_most=at_most, percent=True, form=form
    )


# ---------------------------------------------------------------------------------------------
# The design case (`kind: design`)

_SIZE_MODES = {
    "altitude": "Circle",
    "perigee_altitude": "Perigee and apogee",
    "semi_major_axis": "a and e",
}

START = c.Table(
    "Start",
    "The orbit the transfer starts from, in mean elements.",
    [
        c.quantity(
            "altitude",
            "km",
            "A circle's altitude.",
            above=0.0,
            form={"label": "Altitude", "help": "a circle"},
        ),
        c.quantity(
            "perigee_altitude",
            "km",
            "The perigee's altitude.",
            above=0.0,
            form={"label": "Perigee altitude"},
        ),
        c.quantity(
            "apogee_altitude",
            "km",
            "The apogee's altitude, at least the perigee's.",
            above=0.0,
            form={"label": "Apogee altitude"},
        ),
        c.quantity(
            "semi_major_axis",
            "km",
            "The semi-major axis, above the body's radius.",
            above=0.0,
            form={"label": "Semi-major axis"},
        ),
        c.number(
            "eccentricity",
            "The eccentricity, with the semi-major axis.",
            default=0.0,
            at_least=0.0,
            at_most=0.95,
            form={"label": "Eccentricity", "empty": "0"},
        ),
        c.one_of(
            "size",
            [
                ["altitude"],
                ["perigee_altitude", "apogee_altitude"],
                ["semi_major_axis", "eccentricity"],
            ],
            "the orbit's size: altitude (a circle), perigee_altitude and apogee_altitude, or "
            "semi_major_axis (with eccentricity)",
            form={"modes": _SIZE_MODES},
        ),
        c.quantity(
            "inclination",
            "deg",
            "The inclination.",
            at_least=0.0,
            at_most=179.0,
            form={"label": "Inclination"},
        ),
        c.quantity(
            "node",
            "deg",
            "The node (RAAN); free: the design chooses it.",
            default=0.0,
            free=True,
            form={
                "label": "Node (RAAN)",
                "empty": "0 deg",
                "free": "free: the design chooses it (where the launcher should deliver)",
            },
        ),
        c.quantity(
            "argument_of_perigee",
            "deg",
            "The argument of perigee.",
            default=0.0,
            form={"label": "Argument of perigee", "empty": "0 deg"},
        ),
        c.epoch(
            "epoch",
            "The transfer's start (TDB): where the Sun and the Moon are; the flight starts there.",
            default=None,
            form={
                "label": "Epoch (TDB)",
                "empty": f"the flight's, or {EPOCH}",
                "help": "where the Sun and the Moon are",
            },
        ),
    ],
)

TOLERANCES = c.Table(
    "Tolerances",
    "How close the end must be to the target.",
    [
        c.quantity(
            "semi_major_axis",
            "m",
            "The semi-major axis's.",
            default=1.0,
            above=0.0,
            units=SMALL_LENGTH,
            form={"label": "Semi-major axis", "empty": "1 m"},
        ),
        c.number(
            "eccentricity",
            "The eccentricity's.",
            default=1e-6,
            above=0.0,
            form={"label": "Eccentricity", "empty": "1e-6"},
        ),
        c.quantity(
            "inclination",
            "deg",
            "The inclination's.",
            default=math.degrees(1e-6),
            above=0.0,
            form={"label": "Inclination", "empty": "1e-6 rad"},
        ),
    ],
)

TARGET = c.Table(
    "Target",
    "The orbit to reach. Its size, eccentricity and inclination each a value, free, or a range of "
    "min and max; the node and the argument of perigee left out where free.",
    [
        c.quantity(
            "altitude",
            "km",
            "A circle's altitude (an eccentricity with it free or a range).",
            above=0.0,
            free=True,
            range=True,
            form={"label": "Altitude", "help": "a circle"},
        ),
        c.quantity(
            "perigee_altitude",
            "km",
            "The perigee's altitude.",
            above=0.0,
            form={"label": "Perigee altitude"},
        ),
        c.quantity(
            "apogee_altitude",
            "km",
            "The apogee's altitude, at least the perigee's.",
            above=0.0,
            form={"label": "Apogee altitude"},
        ),
        c.quantity(
            "semi_major_axis",
            "km",
            "The semi-major axis, above the body's radius.",
            above=0.0,
            free=True,
            range=True,
            form={"label": "Semi-major axis"},
        ),
        c.number(
            "eccentricity",
            "The eccentricity.",
            default=0.0,
            at_least=0.0,
            at_most=0.95,
            free=True,
            range=True,
            # With the altitude (a circle) free or a range alone: the form shows it with a and e.
            form={"label": "Eccentricity", "empty": "0", "modes": ["semi_major_axis"]},
        ),
        c.one_of(
            "size",
            [
                ["altitude", "eccentricity"],
                ["perigee_altitude", "apogee_altitude"],
                ["semi_major_axis", "eccentricity"],
            ],
            "the orbit's size: altitude (a circle), perigee_altitude and apogee_altitude, or "
            "semi_major_axis (with eccentricity)",
            form={"modes": _SIZE_MODES},
        ),
        c.quantity(
            "inclination",
            "deg",
            "The inclination.",
            at_least=0.0,
            at_most=179.0,
            free=True,
            range=True,
            form={"label": "Inclination"},
        ),
        c.quantity(
            "node",
            "deg",
            "The target plane's node at the start; left out or free: free.",
            default=None,
            free=True,
            form={
                "label": "Node (RAAN)",
                "empty": "free",
                "help": "the target plane's node at the start",
            },
        ),
        c.choice(
            "drift",
            ["j2", "none"],
            "How a given node moves: at the target's own J2 rate, or not.",
            default="j2",
            form={
                "label": "The plane's drift",
                "choices": {"j2": "with J2", "none": "none (a fixed plane)"},
                "empty": "j2",
                "help": "a given node moves at the target's own J2 rate",
            },
        ),
        c.quantity(
            "argument_of_perigee",
            "deg",
            "The argument of perigee; left out: free.",
            default=None,
            form={"label": "Argument of perigee", "empty": "free"},
        ),
        c.section(
            "tolerances",
            TOLERANCES,
            form={
                "title": "Target tolerances",
                "help": "How close the end must be to the target.",
                "advanced": True,
            },
        ),
    ],
)

SPACECRAFT = c.Table(
    "Spacecraft",
    "Constant thrust and specific impulse.",
    [
        c.quantity("mass", "kg", "The mass at the start.", above=0.0, form={"label": "Mass"}),
        c.quantity(
            "thrust", "mN", "The thrust.", above=0.0, units=("mN", "N"), form={"label": "Thrust"}
        ),
        c.quantity(
            "specific_impulse",
            "s",
            "The specific impulse.",
            above=0.0,
            units=("s",),
            form={"label": "Specific impulse"},
        ),
    ],
)

OPERATIONS_SECTION = c.Table(
    "Operations",
    "How much of each revolution the thruster is on, where the coasts go, and whether it thrusts "
    "in the Earth's shadow.",
    [
        c.ratio(
            "thrust_fraction",
            "The thrust's share of each revolution.",
            default=1.0,
            above=0.0,
            at_most=1.0,
            percent=True,
            form={"label": "Thrust fraction", "empty": "100 %"},
        ),
        c.choice(
            "coasts",
            PLACEMENTS,
            "Where the coasts go.",
            default="nodes",
            form={
                "label": "Coasts placed",
                "choices": {
                    "nodes": "at the antinodes (arcs centred on the nodes)",
                    "effectivity": "where the thrust is least effective",
                },
                "empty": "nodes",
            },
        ),
        percent(
            "thrust_fraction_min",
            "The fraction's least, where it is free.",
            0.05,
            label="Fraction, lowest",
            empty="5 %",
            help="where the fraction is free",
        ),
        percent(
            "thrust_fraction_max",
            "The fraction's most, where it is free.",
            0.95,
            label="Fraction, highest",
            empty="95 %",
            help="where the fraction is free",
        ),
        c.choice(
            "eclipses",
            ECLIPSES,
            "In the Earth's shadow: coast (the engine off) or thrust.",
            default="coast",
            form={
                "label": "In eclipses",
                "choices": {
                    "coast": "coast: the engine off in the shadow",
                    "thrust": "thrust through them",
                },
                "empty": "coast",
                "help": "coast: the Sun's place at the start's epoch; the thrust fraction the "
                "share of the time in the light",
            },
        ),
        c.quantity(
            "sun_exclusion",
            "deg",
            "The thrust's line held at least this angle off the "
            "Sun's, either way, with the engine on (0: none).",
            default=0.0,
            at_least=0.0,
            at_most=60.0,
            form={
                "label": "Sun exclusion",
                "empty": "none",
                "help": "the thrust's line held at least this angle off the Sun's (either "
                "way), wherever the engine thrusts: a path constraint, the engine on; yaw "
                "steering's singularity; 10 deg is usual",
            },
        ),
    ],
)

ATTITUDE = c.Table(
    "Attitude",
    "The body turned so that its +Z, the thrust, follows the law, and its solar array (about the "
    "body's Y) is as close to the Sun as the rate and acceleration limits let it.",
    [
        c.choice(
            "option",
            ATTITUDE_OPTIONS,
            "profile: after the transfer; joint: with it.",
            default="profile",
            form={
                "label": "Solved",
                "choices": {
                    "profile": "profile: after the transfer",
                    "joint": "joint: with the transfer",
                },
                "empty": "profile",
                "help": "joint: the law changes where the body cannot follow it",
            },
        ),
        c.quantity(
            "rate_limit",
            "rad/s",
            "Each body axis's rate limit.",
            default=math.radians(0.5),
            above=0.0,
            units=("deg/s", "rad/s"),
            form={"label": "Rate limit", "empty": "0.5 deg/s", "help": "each body axis's"},
        ),
        c.quantity(
            "acceleration_limit",
            "rad/s^2",
            "Each body axis's acceleration limit.",
            default=math.radians(0.01),
            above=0.0,
            units=("deg/s^2", "rad/s^2"),
            form={
                "label": "Acceleration limit",
                "empty": "0.01 deg/s^2",
                "help": "each body axis's",
            },
        ),
        c.integer(
            "intervals",
            "The attitude's mesh over each revolution.",
            default=128,
            at_least=4,
            form={
                "label": "Intervals a revolution",
                "empty": "128",
                "help": "the attitude's mesh over each revolution",
            },
        ),
        c.integer(
            "points",
            "The design points whose revolutions the run keeps, evenly spread.",
            default=121,
            at_least=2,
            form={
                "label": "Points kept",
                "empty": "121",
                "help": "the design points whose revolutions the run keeps, evenly spread",
            },
        ),
        c.number(
            "power_weight",
            "Joint only: the power lost's weight in the objective.",
            default=1.0,
            at_least=0.0,
            form={
                "label": "Power's weight",
                "empty": "1",
                "help": "joint only: at 1, a share of the power lost costs that share of the "
                "objective",
                "when": {"key": "option", "value": "joint"},
            },
        ),
    ],
)

OBJECTIVE = c.Table(
    "Objective",
    "The fastest transfer, or the least propellant for a given duration (the fraction then free).",
    [
        c.choice(
            "minimise",
            ["time", "propellant"],
            "What is minimised.",
            default="time",
            form={
                "label": "Minimise",
                "choices": {
                    "time": "the time (the fastest)",
                    "propellant": "the propellant (a given duration)",
                },
                "empty": "time",
            },
        ),
        c.quantity(
            "duration",
            "d",
            "The duration, with the least propellant only.",
            default=None,
            above=0.0,
            units=DURATION,
            form={
                "label": "Duration",
                "help": "with the least propellant only",
                "when": {"key": "minimise", "value": "propellant"},
            },
        ),
        c.choice(
            "fraction",
            ["one", "nodes"],
            "The free fraction: one for the transfer, or one per node.",
            default="nodes",
            form={
                "label": "Free fraction",
                "choices": {
                    "nodes": "one per node (evolving)",
                    "one": "one for the transfer",
                },
                "empty": "nodes",
                "help": "with the least propellant only",
                "when": {"key": "minimise", "value": "propellant"},
            },
        ),
    ],
)

DRAG = c.Table(
    "Drag",
    "Drag averaged over each revolution: an exponential atmosphere rotating with the Earth.",
    [
        c.number("cd", "The drag coefficient.", above=0.0, form={"label": "Drag coefficient"}),
        c.quantity("area", "m^2", "The area.", above=0.0, units=("m^2",), form={"label": "Area"}),
        c.quantity(
            "reference_height",
            "km",
            "The atmosphere's reference height.",
            default=500.0,
            form={"label": "Reference height", "empty": "500 km"},
        ),
        c.quantity(
            "reference_density",
            "kg/m^3",
            "The density at the reference height.",
            default=6.967e-13,
            above=0.0,
            units=("kg/m^3",),
            form={"label": "Density there", "empty": "6.967e-13 kg/m^3"},
        ),
        c.quantity(
            "scale_height",
            "km",
            "The scale height.",
            default=63.822,
            above=0.0,
            form={"label": "Scale height", "empty": "63.822 km"},
        ),
    ],
)

FORCES = c.Table(
    "Forces",
    "The averaged dynamics: the central body, its J2, and J3, the Sun and the Moon (about the Moon "
    "the Sun and the Earth) averaged over each revolution.",
    [
        c.boolean("j2", "The body's J2.", default=True, form={"label": "J2", "empty": "true"}),
        c.boolean(
            "j3",
            "The body's J3: the frozen eccentricity's forcing.",
            default=False,
            form={"label": "J3", "empty": "false", "help": "the frozen eccentricity's forcing"},
        ),
        c.boolean(
            "sun",
            "The Sun, at the start's epoch on.",
            default=False,
            form={"label": "The Sun", "empty": "false", "help": "at the start's epoch on"},
        ),
        c.boolean(
            "moon",
            "The Moon, at the start's epoch on (about the Earth).",
            default=False,
            form={"label": "The Moon", "empty": "false", "help": "about the Earth"},
        ),
        c.boolean(
            "earth",
            "The Earth, at the start's epoch on (about the Moon).",
            default=False,
            form={"label": "The Earth", "empty": "false", "help": "about the Moon"},
        ),
        c.section(
            "drag",
            DRAG,
            optional=True,
            form={
                "title": "Drag",
                "help": "Drag averaged over each revolution: an exponential atmosphere rotating "
                "with the Earth.",
                "advanced": True,
            },
        ),
    ],
)

PATH = c.Table(
    "Path",
    "Bounds held along the whole transfer on the mean elements, at every point of the mesh and, by "
    "refining it, between them.",
    [
        c.bounds(
            "perigee_altitude",
            c.quantity("", "km", at_least=0.0),
            "The perigee's altitude.",
            form={"label": "Perigee altitude"},
        ),
        c.bounds(
            "apogee_altitude",
            c.quantity("", "km", at_least=0.0),
            "The apogee's altitude.",
            form={"label": "Apogee altitude"},
        ),
        c.bounds(
            "semi_major_axis",
            c.quantity("", "km", above=0.0),
            "The semi-major axis.",
            form={"label": "Semi-major axis"},
        ),
        c.bounds(
            "eccentricity",
            c.number("", at_least=0.0, at_most=0.999999),
            "The eccentricity.",
            form={"label": "Eccentricity"},
        ),
        c.bounds(
            "inclination",
            c.quantity("", "deg", at_least=0.0, at_most=179.0),
            "The inclination.",
            form={"label": "Inclination"},
        ),
    ],
)

MESH_TOLERANCES = c.Table(
    "MeshTolerances",
    "The mesh is refined until the law flown by an integrator arrives this close to where the "
    "collocation says.",
    [
        c.quantity(
            "semi_major_axis",
            "m",
            "The semi-major axis's.",
            default=100.0,
            above=0.0,
            units=SMALL_LENGTH,
            form={"label": "Semi-major axis", "empty": "100 m"},
        ),
        c.number(
            "eccentricity",
            "The eccentricity's.",
            default=1e-5,
            above=0.0,
            form={"label": "Eccentricity", "empty": "1e-5"},
        ),
        c.quantity(
            "inclination",
            "deg",
            "The inclination's.",
            default=1e-3,
            above=0.0,
            form={"label": "Inclination", "empty": "0.001 deg"},
        ),
    ],
)

SETTINGS = c.Table(
    "Settings",
    "The collocation: the law's nodes, the mesh, the averaging's points.",
    [
        c.integer(
            "nodes",
            "The law's nodes.",
            default=10,
            at_least=2,
            form={"label": "Law nodes", "empty": "10"},
        ),
        c.integer(
            "intervals",
            "The mesh's intervals, a multiple of nodes - 1 (0: chosen).",
            default=0,
            at_least=0,
            form={
                "label": "Mesh intervals",
                "empty": "auto",
                "help": "a multiple of nodes − 1",
            },
        ),
        c.boolean(
            "refine",
            "The mesh refined until the law flown agrees.",
            default=True,
            form={
                "label": "Refine the mesh",
                "empty": "true",
                "help": "until the law flown agrees (the mesh tolerances)",
            },
        ),
        c.integer(
            "samples",
            "The averaging's points a revolution, at least 8 (0: chosen).",
            default=0,
            at_least=0,
            form={
                "label": "Points a revolution",
                "empty": "auto (64; 256 with coasts, eclipses or a Sun exclusion)",
            },
        ),
        c.number(
            "switch_width",
            "The thrust switch's width.",
            default=0.05,
            above=0.0,
            form={"label": "Switch width", "empty": "0.05"},
        ),
        c.integer(
            "max_iterations",
            "Each solve's iterations, at most.",
            default=200,
            at_least=1,
            form={"label": "Iterations, most", "empty": "200"},
        ),
        c.quantity(
            "time_limit",
            "s",
            "Each solve's time limit; it then answers with the best point "
            "met that meets the target.",
            default=None,
            above=0.0,
            units=TIME_LIMIT,
            form={
                "label": "Time limit",
                "empty": "none",
                "help": "each solve's; it then answers with the best point met that meets "
                "the target",
            },
        ),
        c.integer(
            "place_rounds",
            "Rounds of places added where the thrust crosses into the Sun exclusion between them.",
            default=12,
            at_least=0,
            form={
                "label": "Sun exclusion rounds",
                "empty": "12",
                "help": "the Sun exclusion held at the law's nodes, then places added in "
                "rounds where the thrust crosses into it between them",
            },
        ),
        c.integer(
            "threads",
            "The threads (0: all).",
            default=0,
            at_least=0,
            form={"label": "Threads", "empty": "0 (all)"},
        ),
        c.choice(
            "device",
            DEVICES,
            "Where the points' partials and curvature are computed.",
            default="cpu",
            form={
                "label": "Computed on",
                "choices": {"cpu": "CPU (the threads)", "gpu": "GPU (CUDA)"},
                "empty": "cpu",
                "help": "the points' partials and curvature; the GPU with lunorbit's wheel with "
                "CUDA",
            },
        ),
        c.section(
            "mesh_tolerances",
            MESH_TOLERANCES,
            form={
                "title": "Mesh tolerances",
                "help": "The mesh is refined until the law flown by an integrator arrives this "
                "close to where the collocation says.",
                "advanced": True,
            },
        ),
    ],
)

RESOLVE = c.Table(
    "Resolve",
    "The design as the first guess of a multiple shooting in the flight's model: the fastest, the "
    "arcs at the nodes, the engine on through eclipses.",
    [
        c.quantity(
            "segment",
            "d",
            "Each shooting segment's length.",
            default=1.0,
            above=0.0,
            units=DURATION,
            form={
                "label": "Segment",
                "empty": "1 d",
                "help": "each shooting segment's length",
            },
        ),
        c.integer(
            "stages",
            "The target approached in steps from where the design arrives.",
            default=8,
            at_least=1,
            form={
                "label": "Stages",
                "empty": "8",
                "help": "the target approached in steps from where the design arrives",
            },
        ),
        c.integer(
            "max_iterations",
            "The iterations, at most.",
            default=200,
            at_least=1,
            form={"label": "Iterations, most", "empty": "200"},
        ),
        c.quantity(
            "time_limit",
            "s",
            "The time limit.",
            default=None,
            above=0.0,
            units=TIME_LIMIT,
            form={"label": "Time limit", "empty": "none"},
        ),
        c.number(
            "tolerance",
            "The integrator's tolerance.",
            default=1e-11,
            above=0.0,
            form={"label": "Integrator tolerance", "empty": "1e-11"},
        ),
    ],
)


def flight_fields() -> list[c.Field]:
    return [
        c.text(
            "model",
            "j2 (built in), or a model file relative to the case file.",
            default=BUILT_IN_MODEL,
            form={
                "input": "model",
                "words": [BUILT_IN_MODEL],
                "label": "Model",
                "empty": "j2",
                "help": "j2, built in, or a model file",
            },
        ),
        c.epoch(
            "epoch",
            f"Where the flight starts (TDB); none: the start's, or {EPOCH}.",
            default=None,
            form={"label": "Epoch (TDB)", "empty": EPOCH},
        ),
        c.quantity(
            "true_longitude",
            "deg",
            "Where the thrust starts.",
            default=0.0,
            form={"label": "True longitude", "empty": "0 deg", "help": "where the thrust starts"},
        ),
        c.text(
            "dynamics",
            "Where the model file is a universe (lunorbit's `kind: universe`): the one of its "
            "dynamics that is the model; none: its first about the body.",
            default=None,
            form={"label": "Dynamics", "empty": "the first about the body", "advanced": True},
        ),
        c.text(
            "axes",
            "Where the model file is a universe: its axes that are the transfer's frame, taken at "
            "the start; none: its equator of the body.",
            default=None,
            form={"label": "Axes", "empty": "the body's equator", "advanced": True},
        ),
    ]


FLIGHT = c.Table(
    "Flight",
    "The designed law flown in a model's full dynamics, from the osculating start.",
    [
        *flight_fields(),
        c.section(
            "resolve",
            RESOLVE,
            optional=True,
            form={
                "title": "Solved again in the full dynamics",
                "help": RESOLVE.doc,
                "advanced": True,
            },
        ),
    ],
)

DESIGN_CASE = c.Table(
    "Design",
    "A design case: a many-revolution low-thrust transfer from a start orbit to a target.",
    [
        c.text("name", "Its name; none: the file's.", default=None, form={"label": "Name"}),
        c.choice(
            "body",
            ["earth", "moon"],
            "The body the transfer is about. About the Moon its gm, radius, J2 and J3 are the "
            "flight universe's (`flight.model`, a universe with dynamics about the Moon and its "
            "field), the transfer's frame the Moon's equator at the start (lunorbit spec 0041 "
            "section 3).",
            default="earth",
            form={
                "label": "About",
                "choices": {"earth": "the Earth", "moon": "the Moon"},
                "empty": "earth",
                "help": "about the Moon: the flight's universe gives the Moon's constants",
            },
        ),
        c.section("start", START, form={"title": "Start", "help": START.doc}),
        c.section(
            "target",
            TARGET,
            form={
                "title": "Target",
                "help": "The orbit to reach. Leave the node and the argument of perigee empty to "
                "let them free.",
            },
        ),
        c.section("spacecraft", SPACECRAFT, form={"title": "Spacecraft", "help": SPACECRAFT.doc}),
        c.section(
            "operations",
            OPERATIONS_SECTION,
            form={"title": "Operations", "help": OPERATIONS_SECTION.doc},
        ),
        c.section(
            "attitude",
            ATTITUDE,
            optional=True,
            form={
                "title": "Attitude",
                "help": ATTITUDE.doc + " Left out: no attitude.",
            },
        ),
        c.section("objective", OBJECTIVE, form={"title": "Objective", "help": OBJECTIVE.doc}),
        c.section("forces", FORCES, form={"title": "Forces", "help": FORCES.doc}),
        c.section(
            "path", PATH, form={"title": "Path constraints", "help": PATH.doc, "advanced": True}
        ),
        c.section("settings", SETTINGS, form={"title": "Solver settings", "help": SETTINGS.doc}),
        c.section(
            "flight",
            FLIGHT,
            optional=True,
            form={"title": "Flight", "help": FLIGHT.doc, "advanced": True},
        ),
    ],
    kind=DESIGN,
)


# ---------------------------------------------------------------------------------------------
# A sweep (`kind: sweep`)

VARIABLE = c.Table(
    "Variable",
    "A key of the design case varied: its values listed, or spaced evenly from one to another.",
    [
        c.text("key", "A dotted key of the design case ('spacecraft.thrust')."),
        c.values("values", c.text("", "A value as the design case writes it."), "Its values."),
        c.text("from", "The first value."),
        c.text("to", "The last value."),
        c.integer("count", "How many, the ends included.", at_least=2),
        c.one_of(
            "values",
            [["values"], ["from", "to", "count"]],
            "the values: a list, or from, to and count",
        ),
    ],
)

SWEEP_CASE = c.Table(
    "Sweep",
    "A design case solved at every combination of its variables' values.",
    [
        c.text("name", "Its name; none: the file's.", default=None),
        c.part(
            "design",
            DESIGN_CASE,
            "The design case swept: a case file (relative to this one), or the case in place.",
        ),
        c.boolean(
            "fly", "Each point's law flown (the design case's flight section).", default=False
        ),
        c.integer("processes", "The processes (0: as the cores allow).", default=0, at_least=0),
        c.boolean("details", "Each point's results written in full.", default=False),
        c.sections("variables", VARIABLE, "The keys varied."),
    ],
    kind=SWEEP,
)


# ---------------------------------------------------------------------------------------------
# A budget (`kind: budget`)

HOLD = c.Table(
    "Hold",
    "A hold before the transfer: its Δv given, or its drag computed in a model.",
    [
        c.quantity("duration", "d", "Its duration.", above=0.0, units=DURATION),
        percent("margin", "Its margin.", 0.0),
        c.quantity("delta_v", "m/s", "Its Δv, given.", at_least=0.0, units=("m/s", "km/s")),
        c.text("model", "A model file (relative to this one) in which its drag is computed."),
        c.epoch("epoch", "Where it starts.", default=EPOCH),
        c.quantity(
            "area", "m^2", "The spacecraft's area; none: the model's.", default=None, above=0.0
        ),
        c.number(
            "drag_coefficient", "The drag coefficient; none: the model's.", default=None, above=0.0
        ),
        c.one_of(
            "amount",
            [["delta_v"], ["model", "epoch", "area", "drag_coefficient"]],
            "a model file to compute the drag, or the hold's delta_v",
        ),
    ],
)

TRANSFER_LINE = c.Table("Transfer", "The transfer's line.", [percent("margin", "Its margin.", 0.0)])

NAVIGATION_LINE = c.Table(
    "NavigationLine",
    "The navigation's line: its Δv, its propellant, or a share of the transfer's.",
    [
        c.quantity("delta_v", "m/s", "Its Δv.", at_least=0.0, units=("m/s", "km/s")),
        c.quantity("propellant", "kg", "Its propellant.", at_least=0.0),
        percent("of_transfer", "A share of the transfer's Δv.", 0.0, at_most=10.0),
        c.quantity("duration", "d", "Its duration.", default=0.0, at_least=0.0, units=DURATION),
        percent("margin", "Its margin.", 0.0),
        c.one_of(
            "amount",
            [["delta_v"], ["propellant"], ["of_transfer"]],
            "one of delta_v, propellant or of_transfer",
        ),
    ],
)

LINE = c.Table(
    "Line",
    "An analyst's line: its Δv or its propellant.",
    [
        c.text("name", "Its name."),
        c.quantity("delta_v", "m/s", "Its Δv.", at_least=0.0, units=("m/s", "km/s")),
        c.quantity("propellant", "kg", "Its propellant.", at_least=0.0),
        percent("margin", "Its margin.", 0.0),
        c.quantity("duration", "d", "Its duration.", default=0.0, at_least=0.0, units=DURATION),
        c.one_of("amount", [["delta_v"], ["propellant"]], "the line's delta_v or its propellant"),
    ],
)

MARGINS = c.Table(
    "Margins",
    "The system margin and the residual.",
    [
        percent("system", "The system margin, on the propellant.", 0.0),
        percent("residual", "The residual, unusable propellant.", 0.0, at_most=0.5),
    ],
)

TANK = c.Table("Tank", "The tank.", [c.quantity("capacity", "kg", "Its capacity.", above=0.0)])

BUDGET_CASE = c.Table(
    "Budget",
    "A propellant budget: the hold, the transfer, the navigation, the analyst's lines, the "
    "margins.",
    [
        c.text("name", "Its name; none: the file's.", default=None),
        c.text("design", "The design case file, relative to this one."),
        c.section("hold", HOLD, optional=True),
        c.section("transfer", TRANSFER_LINE),
        c.section("navigation", NAVIGATION_LINE, optional=True),
        c.sections("lines", LINE, "The analyst's lines.", optional=True),
        c.section("margins", MARGINS),
        c.section("tank", TANK, optional=True),
    ],
    kind=BUDGET,
)


#: Every kind's table, by its kind.
KINDS: dict[str, c.Table] = {
    DESIGN: DESIGN_CASE,
    SWEEP: SWEEP_CASE,
    BUDGET: BUDGET_CASE,
}
