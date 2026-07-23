#!/usr/bin/env python3
"""
GPU monitoring backends.

``GPUMonitor`` (in gpu_monitor.py) is a thin facade that delegates to one of
these backends, chosen at runtime:

- :class:`NvmlBackend`    desktop / discrete NVIDIA GPUs via NVML (pynvml).
- :class:`JetsonGPUBackend`  NVIDIA Jetson/Tegra via the shared jtop instance.
- :class:`NullBackend`    no GPU available.

All backends share the same public surface so the facade is a pure delegate.
"""

from abc import ABC, abstractmethod
from typing import List, Optional, Tuple

import psutil

from . import jetson

try:
    import pynvml
    NVML_AVAILABLE = True
except ImportError:
    NVML_AVAILABLE = False
    pynvml = None


class GPUBackend(ABC):
    """Common interface for GPU monitoring backends."""

    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    def get_gpu_count(self) -> int: ...

    @abstractmethod
    def get_gpu_ids(self) -> List[int]: ...

    @abstractmethod
    def get_gpu_usage(self, pid: int) -> Tuple[int, float, int]: ...

    @abstractmethod
    def get_gpu_info(self, device_id: int) -> Optional[dict]: ...

    def get_all_gpu_processes(self) -> list:
        return []

    def shutdown(self) -> None:
        pass


class NullBackend(GPUBackend):
    """Used when no GPU monitoring is available."""

    def is_available(self) -> bool:
        return False

    def get_gpu_count(self) -> int:
        return 0

    def get_gpu_ids(self) -> List[int]:
        return []

    def get_gpu_usage(self, pid: int) -> Tuple[int, float, int]:
        return 0, 0.0, -1

    def get_gpu_info(self, device_id: int) -> Optional[dict]:
        return None


class NvmlBackend(GPUBackend):
    """Desktop/discrete NVIDIA GPU monitoring via NVML (pynvml)."""

    def __init__(self):
        self.gpu_available = False
        self.device_count = 0

        if NVML_AVAILABLE:
            try:
                pynvml.nvmlInit()
                self.device_count = pynvml.nvmlDeviceGetCount()
                self.gpu_available = True
            except Exception:
                self.gpu_available = False

    def is_available(self) -> bool:
        return self.gpu_available

    def get_gpu_count(self) -> int:
        return self.device_count if self.gpu_available else 0

    def get_gpu_ids(self) -> List[int]:
        return list(range(self.device_count)) if self.gpu_available else []

    def get_gpu_usage(self, pid: int) -> Tuple[int, float, int]:
        """GPU (memory_mb, utilization_pct, device_id) for a process + children.

        Returns (0, 0.0, -1) if no GPU usage found.
        """
        if not self.gpu_available:
            return 0, 0.0, -1

        try:
            pids_to_check = [pid]
            try:
                process = psutil.Process(pid)
                children = process.children(recursive=True)
                pids_to_check.extend([child.pid for child in children])
            except psutil.NoSuchProcess:
                pass

            for i in range(self.device_count):
                handle = pynvml.nvmlDeviceGetHandleByIndex(i)
                try:
                    procs = pynvml.nvmlDeviceGetComputeRunningProcesses(handle)
                    for proc in procs:
                        if proc.pid in pids_to_check:
                            gpu_mem = proc.usedGpuMemory // (1024 * 1024)
                            # Device-wide utilization, not per-process.
                            util = pynvml.nvmlDeviceGetUtilizationRates(handle)
                            return gpu_mem, float(util.gpu), i
                except pynvml.NVMLError:
                    continue

            return 0, 0.0, -1
        except Exception:
            return 0, 0.0, -1

    def get_all_gpu_processes(self) -> List[Tuple[int, str, int, int, int]]:
        """Debug helper: all GPU compute processes with names."""
        if not self.gpu_available:
            return []

        try:
            all_procs = []
            for i in range(self.device_count):
                handle = pynvml.nvmlDeviceGetHandleByIndex(i)
                try:
                    procs = pynvml.nvmlDeviceGetComputeRunningProcesses(handle)
                    for proc in procs:
                        try:
                            process_name = psutil.Process(proc.pid).name()
                            parent_pid = psutil.Process(proc.pid).ppid()
                        except psutil.NoSuchProcess:
                            process_name = "unknown"
                            parent_pid = -1
                        gpu_mem_mb = proc.usedGpuMemory // (1024 * 1024)
                        all_procs.append((proc.pid, process_name, parent_pid, gpu_mem_mb, i))
                except pynvml.NVMLError:
                    continue
            return all_procs
        except Exception:
            return []

    def get_gpu_info(self, device_id: int) -> Optional[dict]:
        if not self.gpu_available or device_id >= self.device_count:
            return None

        try:
            handle = pynvml.nvmlDeviceGetHandleByIndex(device_id)

            raw_name = pynvml.nvmlDeviceGetName(handle)
            name = raw_name.decode("utf-8") if isinstance(raw_name, bytes) else str(raw_name)

            memory_info = pynvml.nvmlDeviceGetMemoryInfo(handle)
            utilization = pynvml.nvmlDeviceGetUtilizationRates(handle)

            temperature_c = None
            try:
                temperature_c = float(pynvml.nvmlDeviceGetTemperature(
                    handle, pynvml.NVML_TEMPERATURE_GPU))
            except Exception:
                temperature_c = None

            return {
                'name': name,
                'memory_total_mb': memory_info.total // (1024 * 1024),
                'memory_used_mb': memory_info.used // (1024 * 1024),
                'memory_free_mb': memory_info.free // (1024 * 1024),
                'utilization_gpu': utilization.gpu,
                'utilization_memory': utilization.memory,
                'temperature_c': temperature_c,
            }
        except Exception:
            return None

    def shutdown(self):
        if self.gpu_available:
            try:
                pynvml.nvmlShutdown()
            except Exception:
                pass


class JetsonGPUBackend(GPUBackend):
    """NVIDIA Jetson/Tegra GPU monitoring via the shared jtop instance.

    Tegra exposes only *aggregate* GPU data — there is no per-process GPU
    accounting — so :meth:`get_gpu_usage` always reports "none" and per-node
    GPU columns render as "--".
    """

    def __init__(self):
        self._jtop = jetson.get_jtop()
        self._available = self._jtop is not None

    def is_available(self) -> bool:
        return self._available

    def get_gpu_count(self) -> int:
        return 1 if self._available else 0

    def get_gpu_ids(self) -> List[int]:
        return [0] if self._available else []

    def get_gpu_usage(self, pid: int) -> Tuple[int, float, int]:
        # No per-process GPU accounting on Tegra.
        return 0, 0.0, -1

    def get_gpu_info(self, device_id: int) -> Optional[dict]:
        if not self._available or device_id != 0:
            return None
        try:
            util = self._read_gpu_util()
            total_mb, used_mb = self._read_gpu_memory_mb()
            free_mb = max(0, total_mb - used_mb)
            mem_pct = (used_mb / total_mb * 100.0) if total_mb else 0.0
            return {
                'name': 'Jetson GPU (shared)',
                'memory_total_mb': total_mb,
                'memory_used_mb': used_mb,
                'memory_free_mb': free_mb,
                'utilization_gpu': util,
                'utilization_memory': mem_pct,
                'temperature_c': self._read_gpu_temp(),
            }
        except Exception:
            return None

    # jetson-stats key shapes differ across v3/v4; read defensively.
    def _read_gpu_util(self) -> float:
        try:
            gpu = getattr(self._jtop, "gpu", None)
            if isinstance(gpu, dict) and gpu:
                # v3: {'GR3D': {'val': 42}}  |  v4: {'gpu': {'status': {'load': 42}}}
                first = next(iter(gpu.values()))
                if isinstance(first, dict):
                    if 'val' in first:
                        return float(first['val'])
                    status = first.get('status', {})
                    if isinstance(status, dict) and 'load' in status:
                        return float(status['load'])
        except Exception:
            pass
        return 0.0

    def _read_gpu_memory_mb(self) -> Tuple[int, int]:
        try:
            mem = getattr(self._jtop, "memory", None)
            if isinstance(mem, dict):
                ram = mem.get('RAM', mem)
                if isinstance(ram, dict):
                    # jtop reports RAM in kB.
                    total = int(ram.get('tot', 0)) // 1024
                    used = int(ram.get('used', 0)) // 1024
                    return total, used
        except Exception:
            pass
        return 0, 0

    def _read_gpu_temp(self) -> Optional[float]:
        try:
            temps = getattr(self._jtop, "temperature", None)
            if isinstance(temps, dict):
                for key in ('GPU', 'gpu'):
                    if key in temps:
                        return _coerce_temp(temps[key])
        except Exception:
            pass
        return None

    def shutdown(self):
        # jtop lifecycle is owned by jetson.close_jtop().
        pass


def _coerce_temp(value) -> Optional[float]:
    """Extract a °C float from a jtop temperature value (float or dict)."""
    try:
        if isinstance(value, dict):
            for key in ('temp', 'value', 'cur'):
                if key in value:
                    return float(value[key])
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
