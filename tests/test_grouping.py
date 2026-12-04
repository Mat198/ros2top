#!/usr/bin/env python3
"""Tests for grouping nodes by container (ros2top.tui.grouping)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from ros2top.node_monitor import NodeInfo
from ros2top.tui.grouping import HOST_GROUP, group_nodes


def _node(name, pid, cpu, ram, gmem=0, container=""):
    return NodeInfo(
        name=name, pid=pid, cpu_percent=cpu, ram_mb=ram,
        gpu_memory_mb=gmem, gpu_utilization=0.0, gpu_device_id=0 if gmem else -1,
        start_time=1.0, container=container,
    )


NODES = [
    _node('/cam', 1, cpu=20.0, ram=300.0, gmem=0, container='perception'),
    _node('/det', 2, cpu=40.0, ram=1500.0, gmem=900, container='perception'),
    _node('/planner', 3, cpu=60.0, ram=400.0, container='navigation'),
    _node('/joy', 4, cpu=1.0, ram=50.0),
    _node('/zeta', 5, cpu=99.0, ram=10.0, container='zz_tools'),
]


class TestGroupNodes(unittest.TestCase):

    def _by_name(self, groups):
        return {g.name: g for g in groups}

    def test_totals_sum_ros_nodes(self):
        groups = self._by_name(group_nodes(NODES, 'cpu_percent', True))
        perception = groups['perception']
        self.assertEqual(perception.cpu, 60.0)
        self.assertEqual(perception.ram, 1800.0)
        self.assertEqual(perception.gmem, 900)
        self.assertEqual(len(perception.nodes), 2)

    def test_host_nodes_grouped_and_last(self):
        for attr, reverse in [('cpu_percent', True), ('cpu_percent', False),
                              ('ram_mb', True), ('name', False)]:
            with self.subTest(attr=attr, reverse=reverse):
                groups = group_nodes(NODES, attr, reverse)
                self.assertEqual(groups[-1].name, HOST_GROUP)
                self.assertEqual([n.name for n in groups[-1].nodes], ['/joy'])

    def test_groups_ordered_by_cpu_total(self):
        groups = group_nodes(NODES, 'cpu_percent', True)
        # zz_tools 99 > perception 60 = navigation 60 (stable), host last.
        self.assertEqual(groups[0].name, 'zz_tools')
        self.assertEqual(groups[-1].name, HOST_GROUP)

    def test_groups_ordered_by_ram_total(self):
        groups = group_nodes(NODES, 'ram_mb', True)
        self.assertEqual([g.name for g in groups],
                         ['perception', 'navigation', 'zz_tools', HOST_GROUP])

    def test_groups_alphabetical_for_name_sort(self):
        groups = group_nodes(NODES, 'name', False)
        self.assertEqual([g.name for g in groups],
                         ['navigation', 'perception', 'zz_tools', HOST_GROUP])

    def test_nodes_within_group_follow_sort(self):
        groups = self._by_name(group_nodes(NODES, 'cpu_percent', True))
        self.assertEqual([n.name for n in groups['perception'].nodes], ['/det', '/cam'])
        groups = self._by_name(group_nodes(NODES, 'cpu_percent', False))
        self.assertEqual([n.name for n in groups['perception'].nodes], ['/cam', '/det'])

    def test_empty(self):
        self.assertEqual(group_nodes([], 'cpu_percent', True), [])


if __name__ == '__main__':
    unittest.main()
