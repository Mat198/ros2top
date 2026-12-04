#!/usr/bin/env python3
"""
Basic tests for ros2top functionality
"""

import unittest
from unittest.mock import patch, MagicMock
import sys
import os

# Add the parent directory to the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from ros2top.ros2_utils import is_ros2_available
from ros2top.gpu_monitor import GPUMonitor
from ros2top.node_monitor import NodeMonitor, NodeInfo
import psutil


class TestROS2Utils(unittest.TestCase):
    """Test ROS2 utility functions"""

    @patch('subprocess.run')
    def test_is_ros2_available_success(self, mock_run):
        """Test ROS2 availability check when ROS2 is available"""
        mock_run.return_value.returncode = 0
        self.assertTrue(is_ros2_available())

    @patch('subprocess.run')
    def test_is_ros2_available_failure(self, mock_run):
        """Test ROS2 availability check when ROS2 is not available"""
        mock_run.side_effect = FileNotFoundError()
        self.assertFalse(is_ros2_available())


class TestGPUMonitor(unittest.TestCase):
    """Test GPU monitoring functionality"""

    def test_gpu_monitor_init_no_nvml(self):
        """Test GPU monitor initialization when NVML is not available"""
        with patch('ros2top.gpu_monitor.NVML_AVAILABLE', False):
            monitor = GPUMonitor()
            self.assertFalse(monitor.is_available())
            self.assertEqual(monitor.get_gpu_count(), 0)

    def test_gpu_usage_no_gpu(self):
        """Test GPU usage when no GPU is available"""
        with patch('ros2top.gpu_monitor.NVML_AVAILABLE', False):
            monitor = GPUMonitor()
            gpu_mem, gpu_util, gpu_id = monitor.get_gpu_usage(1234)
            self.assertEqual((gpu_mem, gpu_util, gpu_id), (0, 0.0, -1))


class TestNodeMonitor(unittest.TestCase):
    """Test node monitoring functionality"""

    @patch('ros2top.node_monitor.is_ros2_available')
    def test_node_monitor_init(self, mock_ros2_available):
        """Test node monitor initialization"""
        mock_ros2_available.return_value = True
        monitor = NodeMonitor()
        self.assertTrue(monitor.is_ros2_available())

    @patch('ros2top.node_monitor.is_ros2_available')
    def test_node_monitor_no_ros2(self, mock_ros2_available):
        """Test node monitor when ROS2 is not available"""
        mock_ros2_available.return_value = False
        monitor = NodeMonitor()
        self.assertFalse(monitor.is_ros2_available())

        # Should still be able to update nodes via discovery.
        result = monitor.update_nodes()
        self.assertIsInstance(result, bool)

    @patch('ros2top.node_monitor.discover_ros2_processes')
    @patch('ros2top.node_monitor.is_ros2_available')
    def test_node_monitor_with_discovered_nodes(self, mock_ros2_available, mock_discover):
        """Test node monitor picks up auto-discovered nodes"""
        mock_ros2_available.return_value = False
        mock_discover.return_value = [("/test_node", os.getpid())]

        monitor = NodeMonitor(refresh_interval=0.1)  # Fast refresh for testing
        result = monitor.update_nodes()
        self.assertTrue(result)

    def test_node_info_structure(self):
        """Test NodeInfo namedtuple structure"""
        node_info = NodeInfo(
            name="/test_node",
            pid=1234,
            cpu_percent=25.5,
            ram_mb=128.0,
            gpu_memory_mb=512,
            gpu_utilization=75.0,
            gpu_device_id=0,
            start_time=1234567890.0
        )

        self.assertEqual(node_info.name, "/test_node")
        self.assertEqual(node_info.pid, 1234)
        self.assertEqual(node_info.cpu_percent, 25.5)
        self.assertEqual(node_info.ram_mb, 128.0)
        self.assertEqual(node_info.gpu_memory_mb, 512)
        self.assertEqual(node_info.gpu_utilization, 75.0)
        self.assertEqual(node_info.gpu_device_id, 0)
        self.assertEqual(node_info.start_time, 1234567890.0)

    @patch('ros2top.node_monitor.is_ros2_available')
    def test_node_monitor_system_info(self, mock_ros2_available):
        """Test getting system information"""
        mock_ros2_available.return_value = True
        monitor = NodeMonitor()

        system_info = monitor.get_system_info()

        expected_keys = ['CPU Cores', 'GPU Count', 'Monitored Nodes']
        for key in expected_keys:
            self.assertIn(key, system_info)
            self.assertIsInstance(system_info[key], str)


class TestUptimeFormatting(unittest.TestCase):
    """Test uptime formatting used by the UI"""

    def test_format_uptime(self):
        from ros2top.tui.format import format_uptime
        cases = [
            (30, "30s"),
            (90, "01m:30s"),
            (3661, "01h:01m:01s"),
            (90061, "01d:01h:01m:01s"),
        ]
        for seconds, expected in cases:
            with self.subTest(seconds=seconds):
                self.assertEqual(format_uptime(seconds), expected)


class TestKillProcess(unittest.TestCase):
    """Test kill process functionality"""

    def setUp(self):
        """Set up test environment"""
        self.monitor = NodeMonitor()

    @patch('psutil.Process')
    def test_kill_process_success(self, mock_process_class):
        """Test successful process termination"""
        mock_proc = MagicMock()
        mock_proc.terminate.return_value = None
        mock_proc.wait.return_value = None
        mock_process_class.return_value = mock_proc

        # Processes are keyed as "name:pid".
        self.monitor.processes["/test_node:1234"] = mock_proc

        result = self.monitor.kill_process("/test_node", force=False)

        self.assertTrue(result)
        mock_proc.terminate.assert_called_once()
        mock_proc.wait.assert_called_once_with(timeout=1.0)

    @patch('psutil.Process')
    def test_kill_process_force(self, mock_process_class):
        """Test force kill with SIGKILL"""
        mock_proc = MagicMock()
        mock_proc.kill.return_value = None
        mock_proc.wait.return_value = None
        mock_process_class.return_value = mock_proc

        self.monitor.processes["/test_node:1234"] = mock_proc

        result = self.monitor.kill_process("/test_node", force=True)

        self.assertTrue(result)
        mock_proc.kill.assert_called_once()
        mock_proc.wait.assert_called_once_with(timeout=1.0)

    def test_kill_nonexistent_process(self):
        """Test attempting to kill non-existent process"""
        result = self.monitor.kill_process("/nonexistent_node")
        self.assertFalse(result)

    @patch('psutil.Process')
    def test_kill_process_no_such_process(self, mock_process_class):
        """Test handling of NoSuchProcess exception"""
        mock_proc = MagicMock()
        mock_proc.terminate.side_effect = psutil.NoSuchProcess(1234)
        mock_process_class.return_value = mock_proc

        self.monitor.processes["/test_node:1234"] = mock_proc

        result = self.monitor.kill_process("/test_node")

        self.assertFalse(result)

    @patch('psutil.Process')
    def test_kill_process_access_denied(self, mock_process_class):
        """Test handling of AccessDenied exception"""
        mock_proc = MagicMock()
        mock_proc.terminate.side_effect = psutil.AccessDenied(1234)
        mock_process_class.return_value = mock_proc

        self.monitor.processes["/test_node:1234"] = mock_proc

        result = self.monitor.kill_process("/test_node")

        self.assertFalse(result)
        self.assertEqual(self.monitor.last_kill_error, "permission denied")


class TestRosDiscovery(unittest.TestCase):
    """Test automatic ROS2 node discovery helpers"""

    def test_derive_name_prefers_node_remap(self):
        from ros2top.ros_discovery import _derive_name
        cmdline = ['/opt/ros/humble/lib/demo/talker',
                   '--ros-args', '-r', '__node:=my_talker']
        self.assertEqual(_derive_name(cmdline, None), '/my_talker')

    def test_derive_name_python_script(self):
        from ros2top.ros_discovery import _derive_name
        cmdline = ['python3', '/ws/src/pkg/my_node.py', '--ros-args']
        self.assertEqual(_derive_name(cmdline, None), '/my_node')

    def test_derive_name_python_wrapper_without_extension(self):
        from ros2top.ros_discovery import _derive_name
        # ament-installed Python entry points have no .py extension.
        cmdline = ['python3.10', '-u', '/ws/install/pkg/lib/pkg/planner']
        self.assertEqual(_derive_name(cmdline, None), '/planner')

    def test_derive_name_executable_basename(self):
        from ros2top.ros_discovery import _derive_name
        exe = '/ws/install/pkg/lib/pkg/listener'
        self.assertEqual(_derive_name([exe], exe), '/listener')

    def test_launch_process_detected(self):
        from ros2top.ros_discovery import _is_launch_process
        self.assertTrue(_is_launch_process(
            ['/usr/bin/python3', '/opt/ros/humble/bin/ros2', 'launch',
             'pkg', 'bringup.launch.py']))

    def test_non_launch_process_not_detected(self):
        from ros2top.ros_discovery import _is_launch_process
        self.assertFalse(_is_launch_process(
            ['/ws/install/pkg/lib/pkg/planner', '--ros-args']))

    def test_discovery_excludes_given_pids(self):
        from ros2top import ros_discovery
        with patch.object(ros_discovery, '_cache',
                          [('/a', 111), ('/b', 222)]), \
             patch.object(ros_discovery, '_cache_time', 1e18):
            result = ros_discovery.discover_ros2_processes(exclude_pids={222})
        self.assertEqual(result, [('/a', 111)])


def _fake_proc(pid, cmdline, create_time, username='root'):
    proc = MagicMock()
    proc.info = {'pid': pid, 'name': os.path.basename(cmdline[0]),
                 'cmdline': cmdline, 'exe': None, 'create_time': create_time,
                 'username': username}
    return proc


class TestContainerDiscovery(unittest.TestCase):
    """Discovery of nodes owned by other users (e.g. root inside containers)"""

    def setUp(self):
        from ros2top import ros_discovery
        self.rd = ros_discovery
        ros_discovery._verdicts.clear()
        ros_discovery.invalidate_cache()
        self.addCleanup(ros_discovery._verdicts.clear)
        self.addCleanup(ros_discovery.invalidate_cache)

    def _discover(self, procs, maps_result):
        self.rd.invalidate_cache()
        with patch.object(self.rd.psutil, 'process_iter', return_value=procs), \
             patch.object(self.rd, '_is_ros2_process', return_value=maps_result) as maps:
            return self.rd.discover_ros2_processes(), maps

    def test_looks_like_ros2_cmdline(self):
        f = self.rd._looks_like_ros2_cmdline
        self.assertTrue(f(['/opt/ros/humble/lib/demo_nodes_cpp/talker']))
        self.assertTrue(f(['/ws/install/my_pkg/lib/my_pkg/driver']))
        self.assertTrue(f(['/ws/install/lib/my_pkg/driver']))  # merged install
        self.assertTrue(f(['/usr/bin/python3', '-u', '/ws/install/pkg/lib/pkg/planner']))
        self.assertTrue(f(['/opt/ros/humble/lib/rclcpp_components/component_container']))
        self.assertFalse(f(['/usr/bin/python3', '/opt/ros/humble/bin/ros2', 'launch', 'p', 'x.py']))
        self.assertFalse(f(['/opt/ros/humble/bin/ros2']))
        self.assertFalse(f(['/usr/bin/bash']))
        self.assertFalse(f(['/usr/bin/python3', '/home/u/script.py']))
        self.assertFalse(f([]))

    def test_root_node_with_unreadable_maps_found_by_path(self):
        procs = [_fake_proc(500, ['/opt/ros/humble/lib/demo_nodes_cpp/talker'], 1.0)]
        result, _ = self._discover(procs, None)
        self.assertEqual(result, [('/talker', 500)])

    def test_root_non_ros_with_unreadable_maps_skipped(self):
        procs = [_fake_proc(501, ['/usr/sbin/sshd', '-D'], 1.0)]
        result, _ = self._discover(procs, None)
        self.assertEqual(result, [])

    def test_username_does_not_matter(self):
        procs = [_fake_proc(502, ['/ws/install/p/lib/p/a', '--ros-args'], 1.0, 'root'),
                 _fake_proc(503, ['/ws/install/p/lib/p/b', '--ros-args'], 1.0, 'someone')]
        result, _ = self._discover(procs, None)
        self.assertEqual(sorted(pid for _, pid in result), [502, 503])

    def test_readable_maps_are_authoritative(self):
        # An ament path whose maps were read and show no ROS libs is not a node.
        procs = [_fake_proc(504, ['/opt/ros/humble/lib/pkg/not_a_node'], 1.0)]
        result, _ = self._discover(procs, False)
        self.assertEqual(result, [])

    def test_verdict_cached_for_known_process(self):
        procs = [_fake_proc(505, ['/usr/bin/python3', '/x/node.py'], 1.0)]
        _, maps = self._discover(procs, True)
        self.assertEqual(maps.call_count, 1)
        _, maps = self._discover(procs, True)
        self.assertEqual(maps.call_count, 0)  # positive verdict reused

    def test_negative_verdict_not_cached_for_young_process(self):
        import time
        young = [_fake_proc(506, ['/usr/bin/python3', '/x/node.py'], time.time())]
        _, maps = self._discover(young, False)
        _, maps = self._discover(young, False)
        self.assertEqual(maps.call_count, 1)  # re-checked: rclpy may still be loading

        old = [_fake_proc(507, ['/usr/bin/python3', '/x/other.py'], 1.0)]
        self._discover(old, False)
        _, maps = self._discover(old, False)
        self.assertEqual(maps.call_count, 0)  # old enough: "not ROS" is trusted

    def test_verdicts_pruned_for_dead_processes(self):
        procs = [_fake_proc(508, ['/usr/bin/python3', '/x/node.py'], 1.0)]
        self._discover(procs, True)
        self.assertIn((508, 1.0), self.rd._verdicts)
        self._discover([], True)
        self.assertNotIn((508, 1.0), self.rd._verdicts)

    def test_node_info_container_defaults_to_host(self):
        info = NodeInfo(name='/n', pid=1, cpu_percent=0.0, ram_mb=0.0,
                        gpu_memory_mb=0, gpu_utilization=0.0, gpu_device_id=-1,
                        start_time=0.0)
        self.assertEqual(info.container, '')


if __name__ == '__main__':
    unittest.main()
