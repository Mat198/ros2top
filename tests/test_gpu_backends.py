#!/usr/bin/env python3
"""Tests for GPU backend selection and behavior (no real GPU/Jetson needed)."""

import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from ros2top import gpu_monitor
from ros2top.gpu_backends import (
    JetsonGPUBackend,
    NullBackend,
    NvmlBackend,
)


class FakeJtop:
    """Minimal jtop stand-in exposing the attributes the backend reads."""
    gpu = {'GR3D': {'val': 42}}
    memory = {'RAM': {'tot': 8000000, 'used': 2000000}}   # kB
    temperature = {'GPU': 60.5, 'CPU': 55.0}


class TestBackendSelection(unittest.TestCase):

    def test_selects_jetson_when_on_jetson(self):
        with patch('ros2top.jetson.is_jetson', return_value=True), \
             patch('ros2top.jetson.get_jtop', return_value=FakeJtop()):
            mon = gpu_monitor.GPUMonitor()
            self.assertIsInstance(mon._backend, JetsonGPUBackend)
            self.assertTrue(mon.is_available())
            self.assertEqual(mon.get_gpu_count(), 1)
            self.assertEqual(mon.get_gpu_ids(), [0])

    def test_jetson_detected_but_jtop_unavailable_falls_to_null(self):
        with patch('ros2top.jetson.is_jetson', return_value=True), \
             patch('ros2top.jetson.get_jtop', return_value=None):
            mon = gpu_monitor.GPUMonitor()
            self.assertIsInstance(mon._backend, NullBackend)
            self.assertFalse(mon.is_available())

    def test_selects_null_when_no_nvml_and_not_jetson(self):
        with patch('ros2top.jetson.is_jetson', return_value=False), \
             patch('ros2top.gpu_monitor.NVML_AVAILABLE', False):
            mon = gpu_monitor.GPUMonitor()
            self.assertIsInstance(mon._backend, NullBackend)
            self.assertFalse(mon.is_available())
            self.assertEqual(mon.get_gpu_usage(1234), (0, 0.0, -1))
            self.assertIsNone(mon.get_gpu_info(0))


class TestJetsonBackend(unittest.TestCase):

    def _backend(self):
        with patch('ros2top.jetson.get_jtop', return_value=FakeJtop()):
            return JetsonGPUBackend()

    def test_no_per_process_gpu_accounting(self):
        backend = self._backend()
        for pid in (1, os.getpid(), 999999):
            with self.subTest(pid=pid):
                self.assertEqual(backend.get_gpu_usage(pid), (0, 0.0, -1))

    def test_aggregate_gpu_info(self):
        backend = self._backend()
        info = backend.get_gpu_info(0)
        self.assertIsNotNone(info)
        self.assertEqual(info['utilization_gpu'], 42.0)
        self.assertEqual(info['memory_total_mb'], 8000000 // 1024)
        self.assertEqual(info['memory_used_mb'], 2000000 // 1024)
        self.assertEqual(info['temperature_c'], 60.5)

    def test_only_one_device(self):
        backend = self._backend()
        self.assertIsNone(backend.get_gpu_info(1))

    def test_unavailable_when_no_jtop(self):
        with patch('ros2top.jetson.get_jtop', return_value=None):
            backend = JetsonGPUBackend()
            self.assertFalse(backend.is_available())
            self.assertEqual(backend.get_gpu_count(), 0)
            self.assertIsNone(backend.get_gpu_info(0))


class TestNullBackend(unittest.TestCase):

    def test_empty_everything(self):
        b = NullBackend()
        self.assertFalse(b.is_available())
        self.assertEqual(b.get_gpu_count(), 0)
        self.assertEqual(b.get_gpu_ids(), [])
        self.assertEqual(b.get_gpu_usage(1), (0, 0.0, -1))
        self.assertIsNone(b.get_gpu_info(0))
        self.assertEqual(b.get_all_gpu_processes(), [])


if __name__ == '__main__':
    unittest.main()
