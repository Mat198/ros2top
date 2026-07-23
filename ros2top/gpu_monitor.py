#!/usr/bin/env python3
"""
GPU monitoring facade.

``GPUMonitor`` keeps a stable public API and delegates to whichever backend
fits the host (NVML on desktop, jtop on Jetson, or a null backend). See
``gpu_backends.py`` for the implementations.
"""

from typing import List, Optional, Tuple

from . import jetson
from .gpu_backends import (
    NVML_AVAILABLE,  # re-exported; also a test patch point
    JetsonGPUBackend,
    NullBackend,
    NvmlBackend,
)


def _select_backend():
    """Pick a GPU backend for this host."""
    if jetson.is_jetson():
        backend = JetsonGPUBackend()
        # Never fall back to NVML on Tegra (NVML is unsupported there).
        return backend if backend.is_available() else NullBackend()

    if not NVML_AVAILABLE:
        return NullBackend()
    backend = NvmlBackend()
    return backend if backend.is_available() else NullBackend()


class GPUMonitor:
    """Monitor GPU usage for processes, delegating to a platform backend."""

    def __init__(self):
        self._backend = _select_backend()

    def is_available(self) -> bool:
        return self._backend.is_available()

    def get_gpu_count(self) -> int:
        return self._backend.get_gpu_count()

    def get_gpu_ids(self) -> List[int]:
        return self._backend.get_gpu_ids()

    def get_gpu_usage(self, pid: int) -> Tuple[int, float, int]:
        return self._backend.get_gpu_usage(pid)

    def get_gpu_info(self, device_id: int) -> Optional[dict]:
        return self._backend.get_gpu_info(device_id)

    def get_all_gpu_processes(self) -> list:
        return self._backend.get_all_gpu_processes()

    def shutdown(self):
        self._backend.shutdown()
