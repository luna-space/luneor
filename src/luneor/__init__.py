# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""luneor: low-thrust transfers of many revolutions, designed, flown and budgeted on lunorbit.

`luneor.design` designs a transfer from a case (`design.read_case`, `design.solve`), `luneor.flown`
flies its law in a model's full dynamics, `luneor.resolved` solves it again there, `luneor.attitude`
finds the attitude along it, `luneor.sweeps` runs a case over a grid of its values and
`luneor.budgets` puts the propellant and the time line by line; `luneor.run.carry_out` is the
sequence the command `luneor design` runs. The guide is docs/guide/.
"""

__version__ = "0.1.1"
