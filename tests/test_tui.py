#!/usr/bin/env python3
"""
Pilot-based tests for the Textual UI.

These drive the real app headless via ``App.run_test()`` with a mocked
NodeMonitor, so they exercise mounting, table population, sorting, and
selection handling without a terminal or any live ROS2 nodes.
"""

import asyncio
import os
import sys
import unittest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from ros2top.node_monitor import NodeInfo
from ros2top.tui.app import Ros2TopApp


def _node(name, pid, cpu, ram, gpu_util=0.0, gpu_id=-1):
    return NodeInfo(
        name=name, pid=pid, cpu_percent=cpu, ram_mb=ram,
        gpu_memory_mb=0, gpu_utilization=gpu_util, gpu_device_id=gpu_id,
        start_time=1.0,
    )


def _make_monitor(nodes, gpu=False, temps=None):
    monitor = MagicMock()
    monitor.get_node_info_list.return_value = nodes
    monitor.is_gpu_available.return_value = gpu
    monitor.get_gpu_count.return_value = 1 if gpu else 0
    monitor.get_gpu_info.return_value = {
        'name': 'Test GPU', 'memory_total_mb': 4096, 'memory_used_mb': 512,
        'memory_free_mb': 3584, 'utilization_gpu': 30, 'utilization_memory': 12,
        'temperature_c': 58.0,
    } if gpu else None
    monitor.get_temperatures.return_value = temps if temps is not None else []
    monitor.update_nodes.return_value = True
    return monitor


# Three nodes with distinct CPU/RAM/name orderings so each sort is unambiguous.
NODES = [
    _node('/alpha', 10, cpu=5.0, ram=100.0),
    _node('/bravo', 20, cpu=50.0, ram=20.0),
    _node('/charlie', 30, cpu=25.0, ram=300.0),
]


class TestTui(unittest.TestCase):

    def _run(self, coro_factory):
        """Run a coroutine that receives a mounted app + pilot."""
        async def runner():
            app = Ros2TopApp(_make_monitor(list(NODES)), interval=10.0)
            async with app.run_test() as pilot:
                await pilot.pause()
                await coro_factory(app, pilot)
        asyncio.run(runner())

    def test_table_populates(self):
        async def body(app, pilot):
            self.assertEqual(app.table.row_count, 3)
            self.assertEqual(len(list(app.table.columns)), 8)
        self._run(body)

    def test_default_sort_is_cpu_desc(self):
        async def body(app, pilot):
            # bravo(50) > charlie(25) > alpha(5)
            self.assertEqual(app._row_keys, ['/bravo:20', '/charlie:30', '/alpha:10'])
        self._run(body)

    def test_sort_by_ram(self):
        async def body(app, pilot):
            await pilot.press('m')  # RAM desc: charlie(300) > alpha(100) > bravo(20)
            self.assertEqual(app.sort_attr, 'ram_mb')
            self.assertEqual(app._row_keys, ['/charlie:30', '/alpha:10', '/bravo:20'])
        self._run(body)

    def test_sort_toggles_direction(self):
        async def body(app, pilot):
            await pilot.press('m')  # RAM desc
            await pilot.press('m')  # RAM asc: bravo(20) < alpha(100) < charlie(300)
            self.assertFalse(app.sort_reverse)
            self.assertEqual(app._row_keys, ['/bravo:20', '/alpha:10', '/charlie:30'])
        self._run(body)

    def test_sort_by_name_ascending(self):
        async def body(app, pilot):
            await pilot.press('n')
            self.assertEqual(app.sort_attr, 'name')
            self.assertEqual(app._row_keys, ['/alpha:10', '/bravo:20', '/charlie:30'])
        self._run(body)

    def test_pause_toggles(self):
        async def body(app, pilot):
            self.assertFalse(app.paused)
            await pilot.press('p')
            self.assertTrue(app.paused)
            await pilot.press('p')
            self.assertFalse(app.paused)
        self._run(body)

    def test_selection_preserved_across_refresh(self):
        async def body(app, pilot):
            await pilot.press('down')  # move to second row (/charlie:30)
            self.assertEqual(app._row_keys[app.table.cursor_row], '/charlie:30')
            await pilot.press('r')     # force refresh re-populates the table
            self.assertEqual(app._row_keys[app.table.cursor_row], '/charlie:30')
        self._run(body)

    def test_mounts_with_gpu_and_temperatures(self):
        """System panel renders without error when GPU + temps are present."""
        temps = [
            {'label': 'coretemp Core 0', 'current': 57.0, 'high': 90.0, 'critical': 100.0},
            {'label': 'nvme', 'current': 45.0, 'high': None, 'critical': None},
        ]

        async def runner():
            app = Ros2TopApp(_make_monitor(list(NODES), gpu=True, temps=temps), interval=10.0)
            async with app.run_test() as pilot:
                await pilot.pause()
                self.assertEqual(app.table.row_count, 3)
        asyncio.run(runner())


if __name__ == '__main__':
    unittest.main()
