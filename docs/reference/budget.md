# The budget: `kind: budget`

<!-- Made by scripts/gen_reference.py; do not edit. -->

A quantity is written with its unit (`500 km`, `300 mN`), in any unit of its dimension; the units column lists the usual ones.

## Budget

A propellant budget: the hold, the transfer, the navigation, the analyst's lines, the margins.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `name` | text |  |  |  | Its name; none: the file's. |
| `design` | text |  | required |  | The design case file, relative to this one. |
| `hold` | [Hold](#hold) |  |  |  | A hold before the transfer: its Δv given, or its drag computed in a model. |
| `transfer` | [Transfer](#transfer) |  |  |  | The transfer's line. |
| `navigation` | [NavigationLine](#navigationline) |  |  |  | The navigation's line: its Δv, its propellant, or a share of the transfer's. |
| `lines` | list of [Line](#line) |  |  |  | The analyst's lines. |
| `margins` | [Margins](#margins) |  |  |  | The system margin and the residual. |
| `tank` | [Tank](#tank) |  |  |  | The tank. |

## Hold

A hold before the transfer: its Δv given, or its drag computed in a model.

One of: `delta_v`, or `model` and `epoch` and `area` and `drag_coefficient`.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `duration` | quantity | d, h | required | > 0 d | Its duration. |
| `margin` | percentage |  | `0 %` | ≥ 0 %, ≤ 100 % | Its margin. |
| `delta_v` | quantity | m/s, km/s |  | ≥ 0 m/s | Its Δv, given. |
| `model` | text |  |  |  | A model file (relative to this one) in which its drag is computed. |
| `epoch` | epoch (TDB) |  | `2027-01-01T00:00:00 TDB` |  | Where it starts. |
| `area` | quantity | m^2, km^2 |  | > 0 m^2 | The spacecraft's area; none: the model's. |
| `drag_coefficient` | number |  |  | > 0 | The drag coefficient; none: the model's. |

## Transfer

The transfer's line.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `margin` | percentage |  | `0 %` | ≥ 0 %, ≤ 100 % | Its margin. |

## NavigationLine

The navigation's line: its Δv, its propellant, or a share of the transfer's.

One of: `delta_v`, or `propellant`, or `of_transfer`.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `delta_v` | quantity | m/s, km/s |  | ≥ 0 m/s | Its Δv. |
| `propellant` | quantity | kg, g |  | ≥ 0 kg | Its propellant. |
| `of_transfer` | percentage |  | `0 %` | ≥ 0 %, ≤ 1000 % | A share of the transfer's Δv. |
| `duration` | quantity | d, h | `0 d` | ≥ 0 d | Its duration. |
| `margin` | percentage |  | `0 %` | ≥ 0 %, ≤ 100 % | Its margin. |

## Line

An analyst's line: its Δv or its propellant.

One of: `delta_v`, or `propellant`.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `name` | text |  | required |  | Its name. |
| `delta_v` | quantity | m/s, km/s |  | ≥ 0 m/s | Its Δv. |
| `propellant` | quantity | kg, g |  | ≥ 0 kg | Its propellant. |
| `margin` | percentage |  | `0 %` | ≥ 0 %, ≤ 100 % | Its margin. |
| `duration` | quantity | d, h | `0 d` | ≥ 0 d | Its duration. |

## Margins

The system margin and the residual.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `system` | percentage |  | `0 %` | ≥ 0 %, ≤ 100 % | The system margin, on the propellant. |
| `residual` | percentage |  | `0 %` | ≥ 0 %, ≤ 50 % | The residual, unusable propellant. |

## Tank

The tank.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `capacity` | quantity | kg, g | required | > 0 kg | Its capacity. |
