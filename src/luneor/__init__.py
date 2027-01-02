# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Design low-thrust transfers with many revolutions, on the flight dynamics library lunorbit.

These are the modules:

- `luneor.design` designs a transfer.
- `luneor.flown` propagates the thrust law of a design in the full dynamics of a model.
- `luneor.resolved` solves the transfer again in the full dynamics.
- `luneor.attitude` calculates the attitude of the spacecraft along the transfer.
- `luneor.sweeps` designs a case for a grid of values.
- `luneor.budgets` calculates the propellant and the time of a mission, with margins.
- `luneor.run` does all the steps of the command `luneor design`.
- `luneor.cases` reads and writes case files.
- `luneor.data` gets the public data files of the models.

Example:
    from luneor import design

    case = design.read_case("cases/gto-geo.yaml")
    transfer = design.solve(case)
    print(transfer.summary())
"""

__version__ = "0.1.4"
