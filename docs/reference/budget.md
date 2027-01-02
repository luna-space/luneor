# The budget: `kind: budget`

<!-- Made by scripts/gen_reference.py. Do not edit. -->

Write each quantity with its unit, for example `500 km` or `300 mN`. The column Units shows the usual units. You can use all other units of the same dimension too.

In the column Default, `required` means that you must give the key. If you omit a section, luneor uses the defaults of its keys, or does what its description says.

## Budget

The propellant and the duration of a mission: an optional hold, the transfer, the navigation, other items and the margins.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `name` | text |  |  |  | The name of the budget in the results. The default is the name of the file. |
| `design` | text |  | required |  | The path of the design case, relative to this file. |
| `hold` | [Hold](#hold) |  |  |  | An interval before the transfer, in which the spacecraft stays in the initial orbit. The engine compensates the drag. Give the Δv for this, or a model with the drag. |
| `transfer` | [Transfer](#transfer) |  |  |  | The transfer of the design case. Its initial mass is the mass after the hold. |
| `navigation` | [NavigationLine](#navigationline) |  |  |  | The cost of the navigation: the manoeuvres that correct the errors of the orbit and of the thrust. Give a Δv, a propellant mass, or a part of the Δv of the transfer. |
| `lines` | list of [Line](#line) |  |  |  | Other items of the budget. |
| `margins` | [Margins](#margins) |  |  |  | The system margin and the residual propellant. |
| `tank` | [Tank](#tank) |  |  |  | The propellant tank. luneor checks if the propellant fits in it. |

## Hold

An interval before the transfer, in which the spacecraft stays in the initial orbit. The engine compensates the drag. Give the Δv for this, or a model with the drag.

Give the keys of only one of these groups:

- `delta_v`
- `model`, `epoch`, `area` and `drag_coefficient`

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `duration` | quantity | d, h | required | > 0 d | The duration of the hold. |
| `margin` | percentage |  | `0 %` | ≥ 0 %, ≤ 100 % | The margin for the Δv of the hold. |
| `delta_v` | quantity | m/s, km/s |  | ≥ 0 m/s | The Δv of the hold. |
| `model` | text |  |  |  | The path of a model file with drag, relative to this file. luneor calculates the Δv from the drag in this model. |
| `epoch` | epoch (TDB) |  | `2027-01-01T00:00:00 TDB` |  | The epoch of the start of the hold. |
| `area` | quantity | m^2, km^2 |  | > 0 m^2 | The area of the spacecraft for the drag. The default is the area in the model. |
| `drag_coefficient` | number |  |  | > 0 | The drag coefficient. The default is the coefficient in the model. |

## Transfer

The transfer of the design case. Its initial mass is the mass after the hold.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `margin` | percentage |  | `0 %` | ≥ 0 %, ≤ 100 % | The margin for the Δv of the transfer. |

## NavigationLine

The cost of the navigation: the manoeuvres that correct the errors of the orbit and of the thrust. Give a Δv, a propellant mass, or a part of the Δv of the transfer.

Give the keys of only one of these groups:

- `delta_v`
- `propellant`
- `of_transfer`

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `delta_v` | quantity | m/s, km/s |  | ≥ 0 m/s | The Δv of the navigation. |
| `propellant` | quantity | kg, g |  | ≥ 0 kg | The propellant of the navigation. |
| `of_transfer` | percentage |  | `0 %` | ≥ 0 %, ≤ 1000 % | The Δv of the navigation, as a percentage of the Δv of the transfer. |
| `duration` | quantity | d, h | `0 d` | ≥ 0 d | The duration that the navigation adds to the mission. |
| `margin` | percentage |  | `0 %` | ≥ 0 %, ≤ 100 % | The margin for the Δv or for the propellant. |

## Line

One more item of the budget, for example a station acquisition or a disposal. Give its Δv or its propellant.

Give the keys of only one of these groups:

- `delta_v`
- `propellant`

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `name` | text |  | required |  | The name of the item. |
| `delta_v` | quantity | m/s, km/s |  | ≥ 0 m/s | The Δv of the item. |
| `propellant` | quantity | kg, g |  | ≥ 0 kg | The propellant of the item. |
| `margin` | percentage |  | `0 %` | ≥ 0 %, ≤ 100 % | The margin for the Δv or for the propellant. |
| `duration` | quantity | d, h | `0 d` | ≥ 0 d | The duration that the item adds to the mission. |

## Margins

The system margin and the residual propellant.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `system` | percentage |  | `0 %` | ≥ 0 %, ≤ 100 % | The system margin, as a percentage of the propellant of all items. |
| `residual` | percentage |  | `0 %` | ≥ 0 %, ≤ 50 % | The part of the loaded propellant that the engine cannot use. |

## Tank

The propellant tank. luneor checks if the propellant fits in it.

| Key | Type | Units | Default | Limits | Description |
|---|---|---|---|---|---|
| `capacity` | quantity | kg, g | required | > 0 kg | The maximum mass of propellant in the tank. |
