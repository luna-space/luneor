# SPDX-License-Identifier: MPL-2.0
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a
# copy of the MPL was not distributed with this file, You can obtain one at
# https://mozilla.org/MPL/2.0/.
"""The machine a run is computed on: its cores, its processor and its CUDA devices, recorded with
each result (a solve's time is this machine's) and asked by `settings.device: gpu`."""

from __future__ import annotations

import os
import platform
from pathlib import Path
from typing import Any

import lunorbit


def gpus() -> list[dict[str, Any]]:
    """The CUDA devices lunorbit can solve on: each its index, name, compute capability,
    multiprocessors and memory [bytes]; none where lunorbit's wheel has no CUDA, or the machine no
    driver or device."""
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
    """The cores this process may use (its affinity) and the machine's, the processor, the GPUs."""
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
