#!/usr/bin/env python3
"""
NVIDIA Jetson (Tegra) detection and a single shared ``jtop`` instance.

On Jetson boards GPU and thermal data come from the ``jtop`` library
(jetson-stats), which runs a background thread backed by the ``jtop.service``
systemd unit. Both the GPU backend and the temperature source need this data,
so this module owns exactly ONE lazily-created jtop instance that they share.

``jtop`` is imported lazily inside :func:`get_jtop` and is NEVER imported on a
non-Jetson host.
"""

import os
from typing import Optional

# Cached Jetson detection result.
_JETSON_DETECTED: Optional[bool] = None

# Shared jtop instance state.
_JTOP = None
_JTOP_TRIED = False


def _read_tegra_release_exists() -> bool:
    """True if /etc/nv_tegra_release exists (patchable in tests)."""
    return os.path.exists("/etc/nv_tegra_release")


def _read_device_tree_model() -> str:
    """Return /proc/device-tree/model as text, or '' (patchable in tests).

    The file is NUL-terminated bytes on device-tree platforms.
    """
    try:
        with open("/proc/device-tree/model", "rb") as f:
            return f.read().rstrip(b"\x00").decode("utf-8", "ignore")
    except (FileNotFoundError, OSError):
        return ""


def is_jetson() -> bool:
    """Return True when running on an NVIDIA Jetson/Tegra board (cached)."""
    global _JETSON_DETECTED
    if _JETSON_DETECTED is None:
        detected = False
        try:
            if _read_tegra_release_exists():
                detected = True
            else:
                model = _read_device_tree_model().lower()
                detected = "jetson" in model or "nvidia" in model
        except Exception:
            detected = False
        _JETSON_DETECTED = detected
    return _JETSON_DETECTED


def get_jtop():
    """Return a started ``jtop`` instance, or ``None`` if unavailable.

    Lazily imports and starts jtop exactly once; on any failure (jtop not
    installed, ``jtop.service`` not running, etc.) caches the failure and
    returns ``None`` without retrying.
    """
    global _JTOP, _JTOP_TRIED
    if _JTOP_TRIED:
        return _JTOP
    _JTOP_TRIED = True
    try:
        from jtop import jtop  # lazy: never imported on desktop
        instance = jtop()
        instance.start()
        _JTOP = instance
    except Exception:
        _JTOP = None
    return _JTOP


def jtop_available() -> bool:
    """True if a live jtop instance has been created."""
    return get_jtop() is not None


def close_jtop() -> None:
    """Stop and drop the shared jtop instance if one exists (idempotent)."""
    global _JTOP, _JTOP_TRIED
    instance = _JTOP
    _JTOP = None
    _JTOP_TRIED = False
    if instance is not None:
        try:
            instance.close()
        except Exception:
            pass
