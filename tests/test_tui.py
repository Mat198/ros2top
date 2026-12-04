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


def _node(name, pid, cpu, ram, gpu_util=0.0, gpu_id=-1, container=""):
    return NodeInfo(
        name=name, pid=pid, cpu_percent=cpu, ram_mb=ram,
        gpu_memory_mb=0, gpu_utilization=gpu_util, gpu_device_id=gpu_id,
        start_time=1.0, container=container,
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
            self.assertEqual(len(list(app.table.columns)), 9)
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



# /alpha and /charlie in "perception", /bravo in "navigation", /delta on host.
CONTAINER_NODES = [
    _node('/alpha', 10, cpu=5.0, ram=100.0, container='perception'),
    _node('/bravo', 20, cpu=50.0, ram=20.0, container='navigation'),
    _node('/charlie', 30, cpu=25.0, ram=300.0, container='perception'),
    _node('/delta', 40, cpu=1.0, ram=10.0),
]


class TestTuiContainers(unittest.TestCase):

    def _run(self, coro_factory, nodes=None):
        async def runner():
            monitor = _make_monitor(list(nodes or CONTAINER_NODES))
            app = Ros2TopApp(monitor, interval=10.0)
            async with app.run_test() as pilot:
                await pilot.pause()
                await coro_factory(app, pilot, monitor)
        asyncio.run(runner())

    def _cell(self, app, row_key, col_key):
        return str(app.table.get_cell(row_key, col_key))

    def test_container_column_shows_name_or_host(self):
        async def body(app, pilot, monitor):
            self.assertEqual(self._cell(app, '/alpha:10', 'container'), 'perception')
            self.assertEqual(self._cell(app, '/delta:40', 'container'), 'host')
        self._run(body)

    def test_group_toggle_inserts_headers_and_restores_flat(self):
        async def body(app, pilot, monitor):
            flat = list(app._row_keys)
            await pilot.press('v')
            self.assertTrue(app.grouped)
            # Groups by total CPU desc (navigation 50 > perception 30), host last.
            self.assertEqual(app._row_keys, [
                'group:navigation', '/bravo:20',
                'group:perception', '/charlie:30', '/alpha:10',
                'group:host', '/delta:40',
            ])
            self.assertEqual(self._cell(app, 'group:perception', 'cpu'), '30.0')
            self.assertEqual(self._cell(app, 'group:perception', 'ram'), '400.0')
            await pilot.press('v')
            self.assertFalse(app.grouped)
            self.assertEqual(app._row_keys, flat)
        self._run(body)

    def test_enter_on_header_collapses_and_expands(self):
        async def body(app, pilot, monitor):
            await pilot.press('v')
            # Grouping keeps the selected node (/bravo); move up to its header.
            self.assertEqual(app._row_keys[app.table.cursor_row], '/bravo:20')
            await pilot.press('up')
            self.assertEqual(app._row_keys[app.table.cursor_row], 'group:navigation')
            await pilot.press('enter')
            self.assertIn('navigation', app.collapsed)
            self.assertNotIn('/bravo:20', app._row_keys)
            self.assertEqual(app._row_keys[app.table.cursor_row], 'group:navigation')
            await pilot.press('enter')
            self.assertNotIn('navigation', app.collapsed)
            self.assertIn('/bravo:20', app._row_keys)
        self._run(body)

    def test_selection_preserved_in_grouped_mode(self):
        async def body(app, pilot, monitor):
            await pilot.press('v')
            await pilot.press('down', 'down')  # /bravo:20 -> header -> /charlie:30
            self.assertEqual(app._row_keys[app.table.cursor_row], '/charlie:30')
            await pilot.press('r')
            self.assertEqual(app._row_keys[app.table.cursor_row], '/charlie:30')
        self._run(body)

    def test_kill_on_header_does_nothing(self):
        async def body(app, pilot, monitor):
            await pilot.press('v', 'up')
            self.assertTrue(app._row_keys[app.table.cursor_row].startswith('group:'))
            await pilot.press('k')
            await pilot.pause()
            self.assertIsNone(app._pending_kill)
            monitor.kill_process.assert_not_called()
        self._run(body)


if __name__ == '__main__':
    unittest.main()
