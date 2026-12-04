#!/usr/bin/env python3
"""
Identify which container (if any) a host process belongs to.

Container processes are ordinary host processes in their own namespaces, so a
host-side ``/proc`` scan already sees them (with host PIDs). What is missing is
*which* container each one runs in. That comes from ``/proc/<pid>/cgroup``,
which is world-readable (no root needed) and names the container's cgroup:

    cgroup v2, systemd driver:  0::/system.slice/docker-<id>.scope
    cgroup v2, cgroupfs driver: 0::/docker/<id>
    cgroup v1 (e.g. JetPack 5): 12:memory:/docker/<id>

The container *name* is resolved best-effort through the Docker Engine API on
its Unix socket (stdlib only). Without access to the socket (not root, not in
the ``docker`` group) the 12-character short ID is shown instead.
"""

import http.client
import json
import os
import re
import socket
from typing import Dict, List, NamedTuple, Optional, Tuple

import psutil


class ContainerInfo(NamedTuple):
    """The container a process runs in."""
    id: str        # full 64-hex container ID
    short_id: str  # first 12 characters, as shown by `docker ps`
    name: str      # human-readable name, or short_id when unknown
    runtime: str   # docker | containerd | podman | k8s


# (runtime, pattern) pairs, tried in order on each cgroup path. Each pattern
# captures the 64-hex container ID.
_CGROUP_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ('k8s', re.compile(r'kubepods.*?(?:cri-containerd-|docker-|crio-|/)([0-9a-f]{64})')),
    ('docker', re.compile(r'docker-([0-9a-f]{64})\.scope')),
    ('docker', re.compile(r'/docker/([0-9a-f]{64})')),
    ('containerd', re.compile(r'cri-containerd-([0-9a-f]{64})\.scope')),
    ('containerd', re.compile(r'/containerd/([0-9a-f]{64})')),
    ('podman', re.compile(r'libpod-([0-9a-f]{64})\.scope')),
]

_DEFAULT_DOCKER_SOCKET = '/var/run/docker.sock'
_DOCKER_TIMEOUT = 0.5

# (pid, create_time) -> container (or None for a host process).
_by_process: Dict[Tuple[int, float], Optional[ContainerInfo]] = {}
# container ID -> resolved name (or None when the lookup failed).
_names: Dict[str, Optional[str]] = {}


def parse_cgroup(text: str) -> Optional[Tuple[str, str]]:
    """Extract ``(runtime, container_id)`` from ``/proc/<pid>/cgroup`` text.

    Returns None for a process that is not in a container.
    """
    for line in text.splitlines():
        # Format: hierarchy-ID:controller-list:cgroup-path
        path = line.split(':', 2)[-1]
        for runtime, pattern in _CGROUP_PATTERNS:
            match = pattern.search(path)
            if match:
                return runtime, match.group(1)
    return None


def _read_cgroup(pid: int) -> str:
    """Return ``/proc/<pid>/cgroup`` as text, or '' (patchable in tests)."""
    try:
        with open(f'/proc/{pid}/cgroup', 'r') as f:
            return f.read()
    except OSError:
        return ''


def _docker_socket_path() -> str:
    host = os.environ.get('DOCKER_HOST', '')
    if host.startswith('unix://'):
        return host[len('unix://'):]
    return _DEFAULT_DOCKER_SOCKET


class _UnixHTTPConnection(http.client.HTTPConnection):
    """HTTP over a Unix domain socket (for the Docker Engine API)."""

    def __init__(self, socket_path: str, timeout: float):
        super().__init__('localhost', timeout=timeout)
        self._socket_path = socket_path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._socket_path)
        self.sock = sock


def _docker_container_name(container_id: str) -> Optional[str]:
    """Ask the Docker daemon for a container's name; None if unavailable."""
    socket_path = _docker_socket_path()
    if not os.access(socket_path, os.R_OK | os.W_OK):
        return None
    conn = _UnixHTTPConnection(socket_path, _DOCKER_TIMEOUT)
    try:
        conn.request('GET', f'/containers/{container_id}/json')
        response = conn.getresponse()
        if response.status != 200:
            return None
        name = json.loads(response.read()).get('Name') or ''
        return name.lstrip('/') or None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def _resolve_name(runtime: str, container_id: str) -> Optional[str]:
    """Container name for an ID, cached (failures are cached too)."""
    if container_id not in _names:
        name = None
        if runtime == 'docker':
            name = _docker_container_name(container_id)
        _names[container_id] = name
    return _names[container_id]


def get_container(pid: int) -> Optional[ContainerInfo]:
    """Return the container a host process runs in, or None for host processes.

    Cached per process (PID + start time), so this is cheap to call on every
    refresh.
    """
    try:
        create_time = psutil.Process(pid).create_time()
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return None

    key = (pid, create_time)
    if key in _by_process:
        return _by_process[key]

    info = None
    parsed = parse_cgroup(_read_cgroup(pid))
    if parsed is not None:
        runtime, container_id = parsed
        short_id = container_id[:12]
        name = _resolve_name(runtime, container_id) or short_id
        info = ContainerInfo(container_id, short_id, name, runtime)

    _by_process[key] = info
    return info


def forget_dead(live_pids: set) -> None:
    """Drop cached entries for processes that are no longer monitored."""
    for key in [k for k in _by_process if k[0] not in live_pids]:
        del _by_process[key]


def clear_cache() -> None:
    """Forget all cached lookups (used by manual refresh and tests)."""
    _by_process.clear()
    _names.clear()
