# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The keys of the case files, with their types, units, defaults and limits.

Each kind of case file has one table in `KINDS`. lunorbit's parser (`lunorbit.config`) reads a case
file with its table:

- It accepts YAML in block style only.
- It finds all errors of a file in one pass, with the line and the column of each.
- It refuses an unknown key, and proposes the nearest correct key.
- It converts each quantity to the unit of its field, and each percentage to a fraction.

Then the functions that read a case, for example `luneor.design.case_of`, check the rules for more
than one key. An example of such a rule is that the apogee must not be below the perigee.

The tables are also the source of these documents:

- the JSON Schema for an editor (`luneor schema KIND`)
- the reference pages (`scripts/gen_reference.py`)
- a form for a design case. The `form` annotations contain its labels, its help texts and the
  meaning of an empty field.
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
    """Make the field of a percentage, which the user writes with its sign: `5 %`.

    A case file cannot give the number without the sign, because the meaning of 5 or 0.05 is then
    not clear.

    Arguments:
        key: The name of the key.
        doc: The description of the key.
        default: The default, as a fraction: 0.05 for `5 %`.
        at_most: The upper limit, as a fraction.
        form: The annotations for a form.

    Returns:
        A field whose value is a fraction.
    """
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
    "The initial orbit of the transfer, as mean elements.",
    [
        c.quantity(
            "altitude",
            "km",
            "The altitude of a circular orbit, above the equatorial radius of the body.",
            above=0.0,
            form={"label": "Altitude", "help": "for a circular orbit"},
        ),
        c.quantity(
            "perigee_altitude",
            "km",
            "The altitude of the perigee.",
            above=0.0,
            form={"label": "Perigee altitude"},
        ),
        c.quantity(
            "apogee_altitude",
            "km",
            "The altitude of the apogee. It must not be less than the altitude of the perigee.",
            above=0.0,
            form={"label": "Apogee altitude"},
        ),
        c.quantity(
            "semi_major_axis",
            "km",
            "The semi-major axis. It must be larger than the radius of the body.",
            above=0.0,
            form={"label": "Semi-major axis"},
        ),
        c.number(
            "eccentricity",
            "The eccentricity. Use it with `semi_major_axis`.",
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
            "the size of the orbit: altitude for a circular orbit, perigee_altitude with "
            "apogee_altitude, or semi_major_axis with eccentricity",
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
            "The right ascension of the ascending node. With `free`, luneor selects it.",
            default=0.0,
            free=True,
            form={
                "label": "Node (RAAN)",
                "empty": "0 deg",
                "free": "free: luneor selects the node for the launcher",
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
            "The epoch of the start. It sets the positions of the Sun, the Moon and the Earth. The "
            f"default is `flight.epoch`, or {EPOCH} if the case has no flight.",
            default=None,
            form={
                "label": "Epoch (TDB)",
                "empty": f"the flight's, or {EPOCH}",
                "help": "sets the positions of the Sun and of the Moon",
            },
        ),
    ],
)

TOLERANCES = c.Table(
    "Tolerances",
    "The maximum difference between the end of the transfer and the target.",
    [
        c.quantity(
            "semi_major_axis",
            "m",
            "The tolerance of the semi-major axis.",
            default=1.0,
            above=0.0,
            units=SMALL_LENGTH,
            form={"label": "Semi-major axis", "empty": "1 m"},
        ),
        c.number(
            "eccentricity",
            "The tolerance of the eccentricity.",
            default=1e-6,
            above=0.0,
            form={"label": "Eccentricity", "empty": "1e-6"},
        ),
        c.quantity(
            "inclination",
            "deg",
            "The tolerance of the inclination. The default is 1e-6 rad.",
            default=math.degrees(1e-6),
            above=0.0,
            form={"label": "Inclination", "empty": "1e-6 rad"},
        ),
    ],
)

TARGET = c.Table(
    "Target",
    "The orbit at the end of the transfer, as mean elements. The altitude or the semi-major axis, "
    "the eccentricity and the inclination can each be a value, `free` or a range. The node and the "
    "argument of perigee are free if you do not give them.",
    [
        c.quantity(
            "altitude",
            "km",
            "The altitude of a circular orbit, above the equatorial radius of the body. If you "
            "also give `eccentricity`, it must be `free` or a range. Then `altitude` is the "
            "semi-major axis minus the radius.",
            above=0.0,
            free=True,
            range=True,
            form={"label": "Altitude", "help": "for a circular orbit"},
        ),
        c.quantity(
            "perigee_altitude",
            "km",
            "The altitude of the perigee.",
            above=0.0,
            form={"label": "Perigee altitude"},
        ),
        c.quantity(
            "apogee_altitude",
            "km",
            "The altitude of the apogee. It must not be less than the altitude of the perigee.",
            above=0.0,
            form={"label": "Apogee altitude"},
        ),
        c.quantity(
            "semi_major_axis",
            "km",
            "The semi-major axis. It must be larger than the radius of the body.",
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
            "the size of the orbit: altitude for a circular orbit, perigee_altitude with "
            "apogee_altitude, or semi_major_axis with eccentricity",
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
            "The right ascension of the ascending node of the target at the start of the transfer. "
            "Without this key, it is free.",
            default=None,
            free=True,
            form={
                "label": "Node (RAAN)",
                "empty": "free",
                "help": "the node of the target at the start of the transfer",
            },
        ),
        c.choice(
            "drift",
            ["j2", "none"],
            "The motion of a given node during the transfer. `j2`: the node moves at the J2 rate "
            "of the target orbit. `none`: the node does not move.",
            default="j2",
            form={
                "label": "The plane's drift",
                "choices": {"j2": "with J2", "none": "none (a fixed plane)"},
                "empty": "j2",
                "help": "with J2, a given node moves at the J2 rate of the target orbit",
            },
        ),
        c.quantity(
            "argument_of_perigee",
            "deg",
            "The argument of perigee at the end of the transfer. Without this key, it is free.",
            default=None,
            form={"label": "Argument of perigee", "empty": "free"},
        ),
        c.section(
            "tolerances",
            TOLERANCES,
            form={
                "title": "Target tolerances",
                "help": "The maximum difference between the end and the target.",
                "advanced": True,
            },
        ),
    ],
)

SPACECRAFT = c.Table(
    "Spacecraft",
    "The mass and the engine. The thrust and the specific impulse are constant.",
    [
        c.quantity(
            "mass",
            "kg",
            "The mass at the start of the transfer.",
            above=0.0,
            form={"label": "Mass"},
        ),
        c.quantity(
            "thrust",
            "mN",
            "The thrust of the engine.",
            above=0.0,
            units=("mN", "N"),
            form={"label": "Thrust"},
        ),
        c.quantity(
            "specific_impulse",
            "s",
            "The specific impulse of the engine.",
            above=0.0,
            units=("s",),
            form={"label": "Specific impulse"},
        ),
    ],
)

OPERATIONS_SECTION = c.Table(
    "Operations",
    "When the engine is on: the part of each revolution with thrust, the place of the coasts, the "
    "eclipses and the angle to the Sun.",
    [
        c.ratio(
            "thrust_fraction",
            "The part of the time of each revolution with the engine on. If `eclipses` is "
            "`coast`, it is the part of the time in the light.",
            default=1.0,
            above=0.0,
            at_most=1.0,
            percent=True,
            form={"label": "Thrust fraction", "empty": "100 %"},
        ),
        c.choice(
            "coasts",
            PLACEMENTS,
            "The place of the coasts in each revolution. `nodes`: halfway between the nodes of "
            "the orbit, so each thrust arc has its centre at a node. `effectivity`: where the "
            "thrust has the smallest effect.",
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
            "The minimum of a free thrust fraction. It must be more than 0 %. The fraction is "
            "free with `objective.minimise: propellant`.",
            0.05,
            label="Fraction, lowest",
            empty="5 %",
            help="if the fraction is free",
        ),
        percent(
            "thrust_fraction_max",
            "The maximum of a free thrust fraction. It must be less than 100 %, and not less than "
            "`thrust_fraction_min`.",
            0.95,
            label="Fraction, highest",
            empty="95 %",
            help="if the fraction is free",
        ),
        c.choice(
            "eclipses",
            ECLIPSES,
            "The engine in the shadow of the body. `coast`: it is off. `thrust`: it stays on.",
            default="coast",
            form={
                "label": "In eclipses",
                "choices": {
                    "coast": "coast: the engine off in the shadow",
                    "thrust": "thrust through them",
                },
                "empty": "coast",
                "help": "with coast, the thrust fraction is the part of the time in the light",
            },
        ),
        c.quantity(
            "sun_exclusion",
            "deg",
            "The minimum angle between the thrust and the line to the Sun when the engine is on. "
            "It applies to a thrust towards the Sun and away from the Sun. With 0, there is no "
            "limit.",
            default=0.0,
            at_least=0.0,
            at_most=60.0,
            form={
                "label": "Sun exclusion",
                "empty": "none",
                "help": "the minimum angle between the thrust and the line to the Sun, usually "
                "10 deg",
            },
        ),
    ],
)

ATTITUDE = c.Table(
    "Attitude",
    "The attitude of the spacecraft during the transfer. The +Z axis of the body has the "
    "direction of the thrust, and the solar array rotates about the Y axis. luneor finds the "
    "attitude with the most power within the limits for the rate and the acceleration. Without "
    "this section, luneor does not calculate the attitude.",
    [
        c.choice(
            "option",
            ATTITUDE_OPTIONS,
            "`profile`: calculate the attitude after the design. `joint`: solve the transfer and "
            "the attitude together.",
            default="profile",
            form={
                "label": "Solved",
                "choices": {
                    "profile": "profile: after the transfer",
                    "joint": "joint: with the transfer",
                },
                "empty": "profile",
                "help": "with joint, the thrust law changes where the body cannot follow it",
            },
        ),
        c.quantity(
            "rate_limit",
            "rad/s",
            "The maximum angular rate about each body axis.",
            default=math.radians(0.5),
            above=0.0,
            units=("deg/s", "rad/s"),
            form={
                "label": "Rate limit",
                "empty": "0.5 deg/s",
                "help": "about each body axis",
            },
        ),
        c.quantity(
            "acceleration_limit",
            "rad/s^2",
            "The maximum angular acceleration about each body axis.",
            default=math.radians(0.01),
            above=0.0,
            units=("deg/s^2", "rad/s^2"),
            form={
                "label": "Acceleration limit",
                "empty": "0.01 deg/s^2",
                "help": "about each body axis",
            },
        ),
        c.integer(
            "intervals",
            "The number of mesh intervals for the attitude in one revolution.",
            default=128,
            at_least=4,
            form={
                "label": "Intervals a revolution",
                "empty": "128",
                "help": "the mesh for the attitude",
            },
        ),
        c.integer(
            "points",
            "The maximum number of points along the transfer for which the results contain the "
            "attitude during one revolution.",
            default=121,
            at_least=2,
            form={
                "label": "Points kept",
                "empty": "121",
                "help": "the points along the transfer with an attitude in the results",
            },
        ),
        c.number(
            "power_weight",
            "The weight of the lost power in the objective. Only `joint` uses it.",
            default=1.0,
            at_least=0.0,
            form={
                "label": "Power's weight",
                "empty": "1",
                "help": "with 1, a loss of 1 % of the power costs as much as 1 % of the objective",
                "when": {"key": "option", "value": "joint"},
            },
        ),
    ],
)

OBJECTIVE = c.Table(
    "Objective",
    "What the solver minimises: the duration, or the propellant for a given duration.",
    [
        c.choice(
            "minimise",
            ["time", "propellant"],
            "`time`: find the fastest transfer. `propellant`: find the transfer with the least "
            "propellant for the given `duration`. Then the thrust fraction is a free value.",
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
            "The duration of the transfer. `minimise: propellant` needs it, and `minimise: time` "
            "does not accept it.",
            default=None,
            above=0.0,
            units=DURATION,
            form={
                "label": "Duration",
                "help": "only for the least propellant",
                "when": {"key": "minimise", "value": "propellant"},
            },
        ),
        c.choice(
            "fraction",
            ["one", "nodes"],
            "The form of the free thrust fraction. `one`: one value for the full transfer. "
            "`nodes`: one value for each costate node, so the fraction can change during the "
            "transfer.",
            default="nodes",
            form={
                "label": "Free fraction",
                "choices": {
                    "nodes": "one per node (evolving)",
                    "one": "one for the transfer",
                },
                "empty": "nodes",
                "help": "only for the least propellant",
                "when": {"key": "minimise", "value": "propellant"},
            },
        ),
    ],
)

DRAG = c.Table(
    "Drag",
    "Drag, averaged over each revolution. The density decreases exponentially with the height, "
    "and the atmosphere rotates with the Earth. Use it only for a transfer about the Earth. "
    "Without this section, the design has no drag.",
    [
        c.number("cd", "The drag coefficient.", above=0.0, form={"label": "Drag coefficient"}),
        c.quantity(
            "area",
            "m^2",
            "The area for the drag.",
            above=0.0,
            units=("m^2",),
            form={"label": "Area"},
        ),
        c.quantity(
            "reference_height",
            "km",
            "The height at which the atmosphere has `reference_density`.",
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
            "The height difference over which the density decreases by the factor e.",
            default=63.822,
            above=0.0,
            form={"label": "Scale height", "empty": "63.822 km"},
        ),
    ],
)

FORCES = c.Table(
    "Forces",
    "The forces of the averaged dynamics. They always include the gravity of the body as a point "
    "mass.",
    [
        c.boolean(
            "j2",
            "The secular effect of J2 of the body: the orbit plane and the perigee turn.",
            default=True,
            form={"label": "J2", "empty": "true"},
        ),
        c.boolean(
            "j3",
            "The effect of J3 of the body. It changes the eccentricity, for example of a frozen "
            "orbit.",
            default=False,
            form={
                "label": "J3",
                "empty": "false",
                "help": "changes the eccentricity, for example of a frozen orbit",
            },
        ),
        c.boolean(
            "sun",
            "The gravity of the Sun, averaged over each revolution.",
            default=False,
            form={"label": "The Sun", "empty": "false"},
        ),
        c.boolean(
            "moon",
            "The gravity of the Moon, averaged over each revolution. Use it only for a transfer "
            "about the Earth.",
            default=False,
            form={"label": "The Moon", "empty": "false", "help": "for a transfer about the Earth"},
        ),
        c.boolean(
            "earth",
            "The gravity of the Earth, averaged over each revolution. Use it only for a transfer "
            "about the Moon.",
            default=False,
            form={"label": "The Earth", "empty": "false", "help": "for a transfer about the Moon"},
        ),
        c.section(
            "drag",
            DRAG,
            optional=True,
            form={
                "title": "Drag",
                "help": DRAG.doc,
                "advanced": True,
            },
        ),
    ],
)

PATH = c.Table(
    "Path",
    "Limits for the mean elements during the full transfer. Give `min`, `max` or both for each "
    "element.",
    [
        c.bounds(
            "perigee_altitude",
            c.quantity("", "km", at_least=0.0),
            "The altitude of the perigee.",
            form={"label": "Perigee altitude"},
        ),
        c.bounds(
            "apogee_altitude",
            c.quantity("", "km", at_least=0.0),
            "The altitude of the apogee.",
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
    "The accuracy of the mesh. luneor propagates the thrust law in the averaged dynamics, and "
    "compares the end with the last point of the mesh. If a difference is larger than its "
    "tolerance, luneor refines the mesh.",
    [
        c.quantity(
            "semi_major_axis",
            "m",
            "The tolerance of the semi-major axis.",
            default=100.0,
            above=0.0,
            units=SMALL_LENGTH,
            form={"label": "Semi-major axis", "empty": "100 m"},
        ),
        c.number(
            "eccentricity",
            "The tolerance of the eccentricity.",
            default=1e-5,
            above=0.0,
            form={"label": "Eccentricity", "empty": "1e-5"},
        ),
        c.quantity(
            "inclination",
            "deg",
            "The tolerance of the inclination.",
            default=1e-3,
            above=0.0,
            form={"label": "Inclination", "empty": "0.001 deg"},
        ),
    ],
)

SETTINGS = c.Table(
    "Settings",
    "The settings of the mesh and of the solver.",
    [
        c.integer(
            "nodes",
            "The number of costate nodes. The costates of the thrust law are linear in time "
            "between them.",
            default=10,
            at_least=2,
            form={"label": "Law nodes", "empty": "10"},
        ),
        c.integer(
            "intervals",
            "The number of mesh intervals. It must be a multiple of `nodes` minus 1. With 0, "
            "luneor selects it.",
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
            "Refine the mesh until its error is less than `mesh_tolerances`. luneor doubles the "
            "number of intervals a maximum of three times.",
            default=True,
            form={
                "label": "Refine the mesh",
                "empty": "true",
                "help": "until the error is less than the mesh tolerances",
            },
        ),
        c.integer(
            "samples",
            "The number of points for the average over one revolution, 8 or more. With 0, luneor "
            "selects 64, or 256 if there are coasts, eclipses or a Sun exclusion.",
            default=0,
            at_least=0,
            form={
                "label": "Points a revolution",
                "empty": "auto (64; 256 with coasts, eclipses or a Sun exclusion)",
            },
        ),
        c.number(
            "switch_width",
            "The width of the smooth change between thrust and coast, as a part of the standard "
            "deviation of the value that selects the coasts.",
            default=0.05,
            above=0.0,
            form={"label": "Switch width", "empty": "0.05"},
        ),
        c.integer(
            "max_iterations",
            "The maximum number of iterations of each solve.",
            default=200,
            at_least=1,
            form={"label": "Iterations, most", "empty": "200"},
        ),
        c.quantity(
            "time_limit",
            "s",
            "The maximum duration of each solve. At the limit, the solver returns the best point "
            "that reaches the target, if it found one.",
            default=None,
            above=0.0,
            units=TIME_LIMIT,
            form={
                "label": "Time limit",
                "empty": "none",
                "help": "for each solve",
            },
        ),
        c.integer(
            "place_rounds",
            "The maximum number of times that luneor adds places for the Sun exclusion and "
            "solves again. With 0, the limit applies at the costate nodes only.",
            default=12,
            at_least=0,
            form={
                "label": "Sun exclusion rounds",
                "empty": "12",
                "help": "in each round, luneor adds places where the thrust is too near to the "
                "line to the Sun, and solves again",
            },
        ),
        c.integer(
            "threads",
            "The number of CPU threads. With 0, luneor uses all of them.",
            default=0,
            at_least=0,
            form={"label": "Threads", "empty": "0 (all)"},
        ),
        c.choice(
            "device",
            DEVICES,
            "Where luneor calculates the derivatives at the mesh points: on the CPU, or on an "
            "NVIDIA GPU with a driver for CUDA 13.",
            default="cpu",
            form={
                "label": "Computed on",
                "choices": {"cpu": "CPU (the threads)", "gpu": "GPU (CUDA)"},
                "empty": "cpu",
                "help": "the GPU needs a driver for CUDA 13",
            },
        ),
        c.section(
            "mesh_tolerances",
            MESH_TOLERANCES,
            form={
                "title": "Mesh tolerances",
                "help": MESH_TOLERANCES.doc,
                "advanced": True,
            },
        ),
    ],
)

RESOLVE = c.Table(
    "Resolve",
    "With this section, luneor solves the transfer again in the model of the flight. It uses "
    "multiple shooting, and the design is the first guess. It finds only the fastest transfer, "
    "and the thrust arcs have their centres at the nodes of the orbit.",
    [
        c.quantity(
            "segment",
            "d",
            "The duration of each segment of the multiple shooting.",
            default=1.0,
            above=0.0,
            units=DURATION,
            form={
                "label": "Segment",
                "empty": "1 d",
                "help": "the duration of each segment of the multiple shooting",
            },
        ),
        c.integer(
            "stages",
            "The number of steps in which the target moves from the end of the first guess to "
            "the true target.",
            default=8,
            at_least=1,
            form={
                "label": "Stages",
                "empty": "8",
                "help": "the steps of the target, from the end of the first guess to the true "
                "target",
            },
        ),
        c.integer(
            "max_iterations",
            "The maximum number of iterations.",
            default=200,
            at_least=1,
            form={"label": "Iterations, most", "empty": "200"},
        ),
        c.quantity(
            "time_limit",
            "s",
            "The maximum duration of the solve. At the limit, the solver returns the best point "
            "that reaches the target, if it found one.",
            default=None,
            above=0.0,
            units=TIME_LIMIT,
            form={"label": "Time limit", "empty": "none"},
        ),
        c.number(
            "tolerance",
            "The relative and the absolute tolerance of the integrator.",
            default=1e-11,
            above=0.0,
            form={"label": "Integrator tolerance", "empty": "1e-11"},
        ),
    ],
)


def flight_fields() -> list[c.Field]:
    """Return the fields that say where luneor propagates a thrust law: the model and the start."""
    return [
        c.text(
            "model",
            "The model for the propagation. `j2` is built in: a point mass and J2. You can also "
            "give the path of a model file or of a universe document of lunorbit, relative to the "
            "case file.",
            default=BUILT_IN_MODEL,
            form={
                "input": "model",
                "words": [BUILT_IN_MODEL],
                "label": "Model",
                "empty": "j2",
                "help": "j2 (built in), or a model file",
            },
        ),
        c.epoch(
            "epoch",
            f"The epoch of the start. The default is `start.epoch`, or {EPOCH}. If you give both "
            "epochs, they must be the same.",
            default=None,
            form={"label": "Epoch (TDB)", "empty": EPOCH},
        ),
        c.quantity(
            "true_longitude",
            "deg",
            "The position on the initial orbit at which the thrust starts: the node plus the "
            "argument of perigee plus the true anomaly.",
            default=0.0,
            form={
                "label": "True longitude",
                "empty": "0 deg",
                "help": "the position at which the thrust starts",
            },
        ),
        c.text(
            "dynamics",
            "The name of the dynamics, if `model` is a universe document. The default is the first "
            "dynamics about the body of the transfer.",
            default=None,
            form={"label": "Dynamics", "empty": "the first about the body", "advanced": True},
        ),
        c.text(
            "axes",
            "The name of the axes for the elements of the transfer, if `model` is a universe "
            "document. luneor uses their directions at the start. The default is the equator of "
            "the body. For a transfer about the Moon, you cannot change it.",
            default=None,
            form={"label": "Axes", "empty": "the body's equator", "advanced": True},
        ),
    ]


FLIGHT = c.Table(
    "Flight",
    "The propagation of the thrust law in a model with all its forces. Without this section, "
    "luneor does not propagate the thrust law.",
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
    "A low-thrust transfer with many revolutions, from an initial orbit to a target orbit.",
    [
        c.text(
            "name",
            "The name of the transfer in the results. The default is the name of the file.",
            default=None,
            form={"label": "Name"},
        ),
        c.choice(
            "body",
            ["earth", "moon"],
            "The central body of the transfer. For the Moon, `flight.model` must be a universe "
            "document with dynamics about the Moon. luneor takes the constants of the Moon from "
            "this file.",
            default="earth",
            form={
                "label": "About",
                "choices": {"earth": "the Earth", "moon": "the Moon"},
                "empty": "earth",
                "help": "for the Moon, the model of the flight gives the constants",
            },
        ),
        c.section("start", START, form={"title": "Start", "help": START.doc}),
        c.section(
            "target",
            TARGET,
            form={
                "title": "Target",
                "help": "The orbit at the end of the transfer. If the node or the argument of "
                "perigee is empty, it is free.",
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
                "help": ATTITUDE.doc,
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
    "A key of the design case with its values: a list, or equal steps between two values.",
    [
        c.text(
            "key", "The key of the design case, with dots between its parts: `spacecraft.thrust`."
        ),
        c.values(
            "values",
            c.text("", "A value, as you write it in the design case."),
            "The values, as you write them in the design case.",
        ),
        c.text("from", "The first value."),
        c.text("to", "The last value."),
        c.integer("count", "The number of values, with the first and the last.", at_least=2),
        c.one_of(
            "values",
            [["values"], ["from", "to", "count"]],
            "the values: a list in values, or from with to and count",
        ),
    ],
)

SWEEP_CASE = c.Table(
    "Sweep",
    "The designs of one case for all combinations of the values of some keys.",
    [
        c.text(
            "name",
            "The name of the sweep in the results. The default is the name of the file.",
            default=None,
        ),
        c.part(
            "design",
            DESIGN_CASE,
            "The design case: the path of its file, relative to this file, or the case itself.",
        ),
        c.boolean(
            "fly",
            "Propagate the thrust law of each point. The design case must have a section `flight`.",
            default=False,
        ),
        c.integer(
            "processes",
            "The number of processes, with a maximum of one for each point. With 0, luneor uses "
            "80 % of the processor cores.",
            default=0,
            at_least=0,
        ),
        c.boolean(
            "details",
            "Write the full results of each point too, to the folder `points/`.",
            default=False,
        ),
        c.sections("variables", VARIABLE, "The keys that change, with their values."),
    ],
    kind=SWEEP,
)


# ---------------------------------------------------------------------------------------------
# A budget (`kind: budget`)

HOLD = c.Table(
    "Hold",
    "An interval before the transfer, in which the spacecraft stays in the initial orbit. The "
    "engine compensates the drag. Give the Δv for this, or a model with the drag.",
    [
        c.quantity("duration", "d", "The duration of the hold.", above=0.0, units=DURATION),
        percent("margin", "The margin for the Δv of the hold.", 0.0),
        c.quantity("delta_v", "m/s", "The Δv of the hold.", at_least=0.0, units=("m/s", "km/s")),
        c.text(
            "model",
            "The path of a model file with drag, relative to this file. luneor calculates the Δv "
            "from the drag in this model.",
        ),
        c.epoch("epoch", "The epoch of the start of the hold.", default=EPOCH),
        c.quantity(
            "area",
            "m^2",
            "The area of the spacecraft for the drag. The default is the area in the model.",
            default=None,
            above=0.0,
        ),
        c.number(
            "drag_coefficient",
            "The drag coefficient. The default is the coefficient in the model.",
            default=None,
            above=0.0,
        ),
        c.one_of(
            "amount",
            [["delta_v"], ["model", "epoch", "area", "drag_coefficient"]],
            "a model file with the drag, or the Δv of the hold",
        ),
    ],
)

TRANSFER_LINE = c.Table(
    "Transfer",
    "The transfer of the design case. Its initial mass is the mass after the hold.",
    [percent("margin", "The margin for the Δv of the transfer.", 0.0)],
)

NAVIGATION_LINE = c.Table(
    "NavigationLine",
    "The cost of the navigation: the manoeuvres that correct the errors of the orbit and of the "
    "thrust. Give a Δv, a propellant mass, or a part of the Δv of the transfer.",
    [
        c.quantity(
            "delta_v", "m/s", "The Δv of the navigation.", at_least=0.0, units=("m/s", "km/s")
        ),
        c.quantity("propellant", "kg", "The propellant of the navigation.", at_least=0.0),
        percent(
            "of_transfer",
            "The Δv of the navigation, as a percentage of the Δv of the transfer.",
            0.0,
            at_most=10.0,
        ),
        c.quantity(
            "duration",
            "d",
            "The duration that the navigation adds to the mission.",
            default=0.0,
            at_least=0.0,
            units=DURATION,
        ),
        percent("margin", "The margin for the Δv or for the propellant.", 0.0),
        c.one_of(
            "amount",
            [["delta_v"], ["propellant"], ["of_transfer"]],
            "the Δv, the propellant, or the part of the Δv of the transfer",
        ),
    ],
)

LINE = c.Table(
    "Line",
    "One more item of the budget, for example a station acquisition or a disposal. Give its Δv or "
    "its propellant.",
    [
        c.text("name", "The name of the item."),
        c.quantity("delta_v", "m/s", "The Δv of the item.", at_least=0.0, units=("m/s", "km/s")),
        c.quantity("propellant", "kg", "The propellant of the item.", at_least=0.0),
        percent("margin", "The margin for the Δv or for the propellant.", 0.0),
        c.quantity(
            "duration",
            "d",
            "The duration that the item adds to the mission.",
            default=0.0,
            at_least=0.0,
            units=DURATION,
        ),
        c.one_of("amount", [["delta_v"], ["propellant"]], "the Δv or the propellant of the item"),
    ],
)

MARGINS = c.Table(
    "Margins",
    "The system margin and the residual propellant.",
    [
        percent(
            "system", "The system margin, as a percentage of the propellant of all items.", 0.0
        ),
        percent(
            "residual",
            "The part of the loaded propellant that the engine cannot use.",
            0.0,
            at_most=0.5,
        ),
    ],
)

TANK = c.Table(
    "Tank",
    "The propellant tank. luneor checks if the propellant fits in it.",
    [c.quantity("capacity", "kg", "The maximum mass of propellant in the tank.", above=0.0)],
)

BUDGET_CASE = c.Table(
    "Budget",
    "The propellant and the duration of a mission: an optional hold, the transfer, the navigation, "
    "other items and the margins.",
    [
        c.text(
            "name",
            "The name of the budget in the results. The default is the name of the file.",
            default=None,
        ),
        c.text("design", "The path of the design case, relative to this file."),
        c.section("hold", HOLD, optional=True),
        c.section("transfer", TRANSFER_LINE),
        c.section("navigation", NAVIGATION_LINE, optional=True),
        c.sections("lines", LINE, "Other items of the budget.", optional=True),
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
