"""Group nodes by the container they run in (UI-independent, unit-testable)."""

from typing import List, NamedTuple

HOST_GROUP = "host"

# Sort attributes for which groups are ordered by their summed total.
_TOTAL_ATTRS = {
    "cpu_percent": "cpu",
    "ram_mb": "ram",
    "gpu_memory_mb": "gmem",
    "gpu_utilization": "gmem",  # utilization can't be summed; use memory
}


class Group(NamedTuple):
    name: str
    nodes: list      # NodeInfo, already sorted
    cpu: float       # summed %CPU of the group's nodes
    ram: float       # summed RAM (MB)
    gmem: int        # summed GPU memory (MB)


def node_sort_key(attr: str):
    """Sort key for NodeInfo by attribute (case-insensitive for strings)."""
    def key(node):
        value = getattr(node, attr, 0)
        return value.lower() if isinstance(value, str) else value
    return key


def group_nodes(nodes, sort_attr: str, reverse: bool) -> List[Group]:
    """Group nodes by container; totals cover the ROS nodes only.

    Nodes within a group follow the current sort. Groups are ordered by their
    total for the active sort column when it is CPU/RAM/GPU and alphabetically
    otherwise; the ``host`` group always comes last.
    """
    by_name = {}
    for node in nodes:
        by_name.setdefault(node.container or HOST_GROUP, []).append(node)

    groups = []
    for name, members in by_name.items():
        members = sorted(members, key=node_sort_key(sort_attr), reverse=reverse)
        groups.append(Group(
            name=name,
            nodes=members,
            cpu=sum(n.cpu_percent for n in members),
            ram=sum(n.ram_mb for n in members),
            gmem=sum(max(0, n.gpu_memory_mb) for n in members),
        ))

    total_field = _TOTAL_ATTRS.get(sort_attr)
    if total_field:
        groups.sort(key=lambda g: getattr(g, total_field), reverse=reverse)
    else:
        groups.sort(key=lambda g: g.name.lower())

    # Host last, regardless of ordering.
    groups.sort(key=lambda g: g.name == HOST_GROUP)
    return groups
