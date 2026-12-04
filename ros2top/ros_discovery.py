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
import re
import time
import psutil
from typing import Dict, List, Tuple, Optional


# Substrings in a process's memory map that identify it as a ROS2 participant.
# Every rmw implementation ships an ``librmw*`` library, and the rcl layer
# ships ``librcl``; both are loaded by C++ and Python nodes alike.
_ROS2_LIB_MARKERS = ('librmw', '/librcl')

# Discovery is relatively expensive (it inspects every process on the host,
# including those inside containers), so results are cached and only
# refreshed every few seconds, independently of the much faster CPU-sampling
# refresh interval.
_CACHE_TTL = 3.0

_cache: List[Tuple[str, int]] = []
_cache_time: float = 0.0

# Per-process "is this a ROS2 node?" verdicts, keyed by (pid, create_time) so a
# recycled PID is never confused with the process that previously held it.
# This keeps the periodic full scan cheap on small CPUs (e.g. Jetson): each
# process's /proc/<pid>/maps is read at most once instead of every scan.
_verdicts: Dict[Tuple[int, float], bool] = {}

# rclpy loads its rmw/rcl libraries a moment *after* the Python interpreter
# starts, so a "not ROS" verdict is only trusted (cached) once a process is at
# least this old. Positive verdicts are cached immediately.
_NEGATIVE_VERDICT_MIN_AGE = 10.0

# An ament-installed node executable: <prefix>/lib/<package>/<executable>,
# where <prefix> is /opt/ros/<distro> or a workspace install dir (isolated
# "install/<pkg>" or merged "install"). The ros2 CLI lives in .../bin/ and so
# does not match.
_AMENT_EXECUTABLE_RE = re.compile(r'(/opt/ros/[^/]+|/install(/[^/]+)?)/lib/[^/]+/[^/]+$')


def _is_ros2_process(pid: int) -> Optional[bool]:
    """Check ``/proc/<pid>/maps`` for an rmw/rcl library (Linux only).

    Returns:
        True if a ROS2 library is mapped, False if the maps file was read and
        has none, or None if it could not be read. Reading another user's
        maps needs ptrace permission, so a non-root ros2top gets None for
        root-owned processes -- typically nodes running inside containers.
    """
    try:
        with open(f'/proc/{pid}/maps', 'r') as f:
            for line in f:
                for marker in _ROS2_LIB_MARKERS:
                    if marker in line:
                        return True
    except PermissionError:
        return None
    except (FileNotFoundError, ProcessLookupError, OSError):
        return False
    return False


def _looks_like_ros2_cmdline(cmdline: List[str]) -> bool:
    """Heuristic ROS2 check from the (world-readable) command line.

    Used only when ``/proc/<pid>/maps`` cannot be read. Matches processes whose
    executable -- or, for Python nodes, the script run by the interpreter -- is
    an ament-installed node executable (``.../lib/<package>/<executable>``).
    """
    if not cmdline:
        return False
    candidates = [cmdline[0]]
    if _is_python_interpreter(cmdline[0]):
        for token in cmdline[1:]:
            if token.startswith('-'):
                continue  # interpreter flag (e.g. -u)
            candidates.append(token)
            break
    return any(_AMENT_EXECUTABLE_RE.search(c) for c in candidates)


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


def _classify(pid: int, cmdline: List[str], create_time: Optional[float],
              now: float) -> bool:
    """Decide whether a process is a ROS2 node, using the verdict cache."""
    key = (pid, create_time or 0.0)
    cached = _verdicts.get(key)
    if cached is not None:
        return cached

    # 1. A "--ros-args" block is a strong ROS2 signal and lets us skip
    #    reading /proc maps for launched nodes.
    if '--ros-args' in cmdline:
        verdict = True
    else:
        # 2. Authoritative when readable (always, when ros2top runs as root).
        verdict = _is_ros2_process(pid)
        # 3. Maps unreadable (another user's process, e.g. a root container):
        #    fall back to the command line.
        if verdict is None:
            verdict = _looks_like_ros2_cmdline(cmdline)

    old_enough = create_time is not None and now - create_time >= _NEGATIVE_VERDICT_MIN_AGE
    if verdict or old_enough:
        _verdicts[key] = verdict
    return verdict


def discover_ros2_processes(exclude_pids: Optional[set] = None) -> List[Tuple[str, int]]:
    """Discover running ROS2 node processes on the host.

    All users' processes are inspected, so nodes running inside containers
    (usually as root) are found as well as the current user's own nodes.

    Args:
        exclude_pids: PIDs to skip (e.g. ros2top's own PID).

    Returns:
        List of ``(node_name, pid)`` tuples. Results are cached for a few
        seconds; repeated calls within that window are essentially free.
    """
    global _cache, _cache_time

    now = time.time()
    if now - _cache_time < _CACHE_TTL and _cache_time > 0.0:
        return _filter_excluded(_cache, exclude_pids)

    own_pid = os.getpid()
    discovered: List[Tuple[str, int]] = []
    live_keys = set()

    for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'exe', 'create_time']):
        try:
            info = proc.info
            pid = info['pid']

            if pid == own_pid:
                continue

            cmdline = info.get('cmdline') or []
            if not cmdline:
                # Kernel threads and the like have no command line.
                continue

            create_time = info.get('create_time')
            live_keys.add((pid, create_time or 0.0))

            # Don't monitor ros2top itself or the ROS2 CLI daemon.
            joined = ' '.join(cmdline)
            if ('ros2top' in joined or '_ros2_daemon' in joined
                    or 'ros2cli.daemon' in joined):
                continue

            # Skip "ros2 launch" orchestrator processes -- they manage nodes
            # but are not nodes themselves.
            if _is_launch_process(cmdline):
                continue

            if not _classify(pid, cmdline, create_time, now):
                continue

            name = _derive_name(cmdline, info.get('exe'))
            discovered.append((name, pid))

        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
        except Exception:
            continue

    # Forget verdicts for processes that no longer exist.
    for key in [k for k in _verdicts if k not in live_keys]:
        del _verdicts[key]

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
