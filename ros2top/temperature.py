#!/usr/bin/env python3
"""
Hardware temperature monitoring (system-level, shown in the system panel).

Temperature is a property of hardware, not processes, so it is never a
per-node column. Sources, tried in order: Jetson (jtop) -> desktop
(psutil.sensors_temperatures) -> Linux sysfs thermal zones -> none.

GPU temperature is NOT reported here; it rides on
``GPUMonitor.get_gpu_info()['temperature_c']``. This module covers CPU/board
sensors only.
"""

import glob
import os
from typing import List, Optional

import psutil

from . import jetson
from .gpu_backends import _coerce_temp


class TemperatureMonitor:
    """Reads host temperature sensors from the best available source."""

    def __init__(self):
        self._source = self._select_source()

    def _select_source(self) -> str:
        if jetson.is_jetson() and jetson.jtop_available():
            return "jetson"
        if getattr(psutil, "sensors_temperatures", None):
            try:
                if psutil.sensors_temperatures():
                    return "psutil"
            except Exception:
                pass
        if _read_sysfs_temps():
            return "sysfs"
        return "none"

    def get_temperatures(self) -> List[dict]:
        """Return ``[{label, current, high, critical}, ...]`` (may be empty)."""
        try:
            if self._source == "jetson":
                return self._from_jetson()
            if self._source == "psutil":
                return self._from_psutil()
            if self._source == "sysfs":
                return _read_sysfs_temps()
        except Exception:
            return []
        return []

    def _from_jetson(self) -> List[dict]:
        entries = []
        instance = jetson.get_jtop()
        temps = getattr(instance, "temperature", None) if instance else None
        if isinstance(temps, dict):
            for label, value in temps.items():
                current = _coerce_temp(value)
                if current is not None:
                    entries.append({
                        "label": str(label),
                        "current": current,
                        "high": None,
                        "critical": None,
                    })
        return entries

    def _from_psutil(self) -> List[dict]:
        entries = []
        data = psutil.sensors_temperatures() or {}
        for chip, readings in data.items():
            for reading in readings:
                label = getattr(reading, "label", "") or chip
                if getattr(reading, "label", ""):
                    label = f"{chip} {reading.label}"
                entries.append({
                    "label": label,
                    "current": float(reading.current),
                    "high": float(reading.high) if reading.high is not None else None,
                    "critical": float(reading.critical) if reading.critical is not None else None,
                })
        return entries


def _read_sysfs_temps() -> List[dict]:
    """Read /sys/class/thermal/thermal_zone*/temp (millidegrees -> °C)."""
    entries = []
    for temp_path in sorted(glob.glob("/sys/class/thermal/thermal_zone*/temp")):
        try:
            with open(temp_path) as f:
                millideg = int(f.read().strip())
            label = os.path.basename(os.path.dirname(temp_path))
            type_path = os.path.join(os.path.dirname(temp_path), "type")
            try:
                with open(type_path) as tf:
                    label = tf.read().strip() or label
            except OSError:
                pass
            entries.append({
                "label": label,
                "current": millideg / 1000.0,
                "high": None,
                "critical": None,
            })
        except (OSError, ValueError):
            continue
    return entries
