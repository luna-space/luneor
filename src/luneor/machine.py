# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""Describe the computer: its CPU and its GPUs.

Each result contains this description, because the calculation time depends on the computer.
"""

from __future__ import annotations

import os
import platform
from pathlib import Path
from typing import Any

import lunorbit


def gpus() -> list[dict[str, Any]]:
    """Return the GPUs that lunorbit can use.

    Returns:
        For each GPU, a dictionary with its index, its name, its compute capability, its number of
        multiprocessors and its memory [bytes]. The list is empty if lunorbit has no CUDA, or if the
        computer has no driver or no GPU.
    """
    return list(lunorbit.cuda_devices()) if lunorbit.cuda else []


def _processor() -> str:
    """The processor's model name (Linux's /proc/cpuinfo), else the platform's word for it."""
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def describe() -> dict[str, Any]:
    """Return the description of the computer.

    Returns:
        A dictionary with the name of the CPU and the GPUs. It also contains the number of cores of
        the computer and the number that this process can use. `lunorbit_cuda` is `True` if lunorbit
        has CUDA.
    """
    usable = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count()
    return {
        "cores": usable,
        "machine_cores": os.cpu_count(),
        "processor": _processor(),
        "gpus": [
            {
                "name": g["name"],
                "compute_capability": g["compute_capability"],
                "memory_bytes": g["memory_bytes"],
            }
            for g in gpus()
        ],
        "lunorbit_cuda": bool(lunorbit.cuda),
    }
