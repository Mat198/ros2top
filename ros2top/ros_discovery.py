#!/usr/bin/env python3
"""
Automatic discovery of running ROS2 node processes.

This module finds ROS2 nodes that are already running without any code
changes on their side.

There is no portable way to map a ROS graph node name (from ``ros2 node
list``) to an OS PID, so discovery works at the process level instead: every
ROS2 node -- whether written in C++ (rclcpp) or Python (rclpy) -- loads an
``rmw`` implementation shared library into its address space. Scanning
``/proc/<pid>/maps`` for that library is a definitive signal that a process is
a live ROS2 participant. The displayed name is then derived best-effort from
the process command line.
"""

import os
import time
import psutil
from typing import List, Tuple, Optional


# Substrings in a process's memory map that identify it as a ROS2 participant.
# Every rmw implementation ships an ``librmw*`` library, and the rcl layer
# ships ``librcl``; both are loaded by C++ and Python nodes alike.
_ROS2_LIB_MARKERS = ('librmw', '/librcl')

# Discovery is relatively expensive (it stats every process owned by the
# current user), so results are cached and only refreshed every few seconds,
# independently of the much faster CPU-sampling refresh interval.
_CACHE_TTL = 3.0

_cache: List[Tuple[str, int]] = []
_cache_time: float = 0.0
_current_username: Optional[str] = None


def _get_current_username() -> Optional[str]:
    """Cache the current user's name so we only inspect our own processes."""
    global _current_username
    if _current_username is None:
        try:
            _current_username = psutil.Process().username()
        except Exception:
            _current_username = ''
    return _current_username or None


def _is_ros2_process(pid: int) -> bool:
    """Return True if the process has an rmw/rcl library mapped (Linux only).

    Reads ``/proc/<pid>/maps`` line by line and stops at the first match, so
    genuine ROS2 processes are identified cheaply. Non-ROS processes require
    reading the whole (usually small) maps file, which is still fast.
    """
    try:
        with open(f'/proc/{pid}/maps', 'r') as f:
            for line in f:
                for marker in _ROS2_LIB_MARKERS:
                    if marker in line:
                        return True
    except (FileNotFoundError, ProcessLookupError, PermissionError, OSError):
        pass
    return False


def _is_python_interpreter(path: str) -> bool:
    """True if ``path``'s basename looks like a Python interpreter."""
    base = os.path.basename(path)
    return base == 'python' or (base.startswith('python') and
                                base[6:].replace('.', '').isdigit())


def _derive_name(cmdline: List[str], exe: Optional[str]) -> str:
    """Best-effort human-readable name for a discovered node process.

    Preference order:
      1. An explicit ``__node:=`` remap on the command line (the actual graph
         node name, when the launcher set one).
      2. For a Python process, the entry-point script/wrapper basename -- the
         first non-flag argument after the interpreter (``.py`` stripped).
         ROS2 Python nodes are usually run as ``python3 install/.../node``,
         where the last path component is the meaningful name rather than
         "python3".
      3. The executable basename.
    """
    # 1. Explicit node-name remap (e.g. "-r __node:=foo" or "__node:=foo").
    for token in cmdline:
        if '__node:=' in token:
            name = token.split('__node:=', 1)[1].strip()
            if name:
                return name if name.startswith('/') else f'/{name}'

    # 2. Python process: name after the interpreter.
    if cmdline and _is_python_interpreter(cmdline[0]):
        for token in cmdline[1:]:
            if token.startswith('-'):
                continue  # interpreter flag (e.g. -u, -c)
            base = os.path.basename(token)
            if base.endswith('.py'):
                base = base[:-3]
            if base:
                return f'/{base}'
            break

    # 3. Executable basename.
    candidate = exe or (cmdline[0] if cmdline else '')
    base = os.path.basename(candidate)
    if base.endswith('.py'):
        base = base[:-3]
    return f'/{base}' if base else '/unknown'


def _is_launch_process(cmdline: List[str]) -> bool:
    """True for a ``ros2 launch`` orchestrator process (not a node itself)."""
    for i, token in enumerate(cmdline):
        if os.path.basename(token) == 'ros2':
            rest = cmdline[i + 1:]
            return any(t == 'launch' for t in rest)
    return False


def discover_ros2_processes(exclude_pids: Optional[set] = None) -> List[Tuple[str, int]]:
    """Discover running ROS2 node processes owned by the current user.

    Args:
        exclude_pids: PIDs to skip (e.g. already covered by the registry, or
            ros2top's own PID).

    Returns:
        List of ``(node_name, pid)`` tuples. Results are cached for a few
        seconds; repeated calls within that window are essentially free.
    """
    global _cache, _cache_time

    now = time.time()
    if now - _cache_time < _CACHE_TTL and _cache_time > 0.0:
        return _filter_excluded(_cache, exclude_pids)

    username = _get_current_username()
    own_pid = os.getpid()
    discovered: List[Tuple[str, int]] = []

    for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'exe', 'username']):
        try:
            info = proc.info
            pid = info['pid']

            if pid == own_pid:
                continue

            # Only inspect our own processes: avoids AccessDenied noise and
            # keeps the scan scoped to nodes this user is running.
            if username is not None and info.get('username') != username:
                continue

            cmdline = info.get('cmdline') or []
            if not cmdline:
                # Kernel threads and the like have no command line.
                continue

            # Don't monitor ros2top itself or the ROS2 CLI daemon.
            joined = ' '.join(cmdline)
            if ('ros2top' in joined or '_ros2_daemon' in joined
                    or 'ros2cli.daemon' in joined):
                continue

            # Skip "ros2 launch" orchestrator processes -- they manage nodes
            # but are not nodes themselves.
            if _is_launch_process(cmdline):
                continue

            # Fast path: a "--ros-args" block is a strong ROS2 signal and lets
            # us skip reading /proc maps for launched nodes.
            is_ros = '--ros-args' in cmdline or _is_ros2_process(pid)
            if not is_ros:
                continue

            name = _derive_name(cmdline, info.get('exe'))
            discovered.append((name, pid))

        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
        except Exception:
            continue

    _cache = discovered
    _cache_time = now
    return _filter_excluded(discovered, exclude_pids)


def _filter_excluded(nodes: List[Tuple[str, int]],
                     exclude_pids: Optional[set]) -> List[Tuple[str, int]]:
    if not exclude_pids:
        return list(nodes)
    return [(name, pid) for name, pid in nodes if pid not in exclude_pids]


def invalidate_cache() -> None:
    """Force the next discovery call to re-scan (used by manual refresh)."""
    global _cache_time
    _cache_time = 0.0
