# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The tests side by side (pytest-xdist; the gate runs `pytest -n`): each worker's runs take their
share of the cores a single run would take, so that together they stay within it."""

import os

from luneor import results

workers = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "0"))
if workers:
    os.environ.setdefault(results.CORES, str(max(1, results.cores() // workers)))
