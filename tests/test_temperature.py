#!/usr/bin/env python3
"""Tests for temperature monitoring sources."""

import os
import sys
import unittest
from collections import namedtuple
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import psutil

from ros2top.temperature import TemperatureMonitor

_Shw = namedtuple('shwtemp', ['label', 'current', 'high', 'critical'])


class FakeJtop:
    temperature = {'CPU': 55.0, 'GPU': {'temp': 60.0}}


class TestTemperature(unittest.TestCase):

    def test_psutil_source(self):
        sensors = {'coretemp': [_Shw('Core 0', 45.0, 90.0, 100.0)]}
        with patch('ros2top.temperature.jetson.is_jetson', return_value=False), \
             patch.object(psutil, 'sensors_temperatures', return_value=sensors, create=True):
            mon = TemperatureMonitor()
            self.assertEqual(mon._source, 'psutil')
            temps = mon.get_temperatures()
        self.assertEqual(len(temps), 1)
        self.assertEqual(temps[0]['label'], 'coretemp Core 0')
        self.assertEqual(temps[0]['current'], 45.0)
        self.assertEqual(temps[0]['high'], 90.0)
        self.assertEqual(temps[0]['critical'], 100.0)

    def test_sysfs_fallback(self):
        zones = [{'label': 'x86_pkg_temp', 'current': 48.0, 'high': None, 'critical': None}]
        with patch('ros2top.temperature.jetson.is_jetson', return_value=False), \
             patch.object(psutil, 'sensors_temperatures', return_value={}, create=True), \
             patch('ros2top.temperature._read_sysfs_temps', return_value=zones):
            mon = TemperatureMonitor()
            self.assertEqual(mon._source, 'sysfs')
            self.assertEqual(mon.get_temperatures(), zones)

    def test_jetson_source(self):
        with patch('ros2top.temperature.jetson.is_jetson', return_value=True), \
             patch('ros2top.temperature.jetson.jtop_available', return_value=True), \
             patch('ros2top.temperature.jetson.get_jtop', return_value=FakeJtop()):
            mon = TemperatureMonitor()
            self.assertEqual(mon._source, 'jetson')
            temps = mon.get_temperatures()
        labels = {t['label']: t['current'] for t in temps}
        self.assertEqual(labels['CPU'], 55.0)
        self.assertEqual(labels['GPU'], 60.0)  # coerced from {'temp': 60.0}
        self.assertTrue(all(t['high'] is None for t in temps))

    def test_none_when_no_sources(self):
        with patch('ros2top.temperature.jetson.is_jetson', return_value=False), \
             patch.object(psutil, 'sensors_temperatures', return_value={}, create=True), \
             patch('ros2top.temperature._read_sysfs_temps', return_value=[]):
            mon = TemperatureMonitor()
            self.assertEqual(mon._source, 'none')
            self.assertEqual(mon.get_temperatures(), [])

    def test_platform_without_sensors_temperatures(self):
        # Simulate psutil lacking sensors_temperatures (macOS/Windows).
        with patch('ros2top.temperature.jetson.is_jetson', return_value=False), \
             patch('ros2top.temperature._read_sysfs_temps', return_value=[]):
            saved = getattr(psutil, 'sensors_temperatures', None)
            try:
                if hasattr(psutil, 'sensors_temperatures'):
                    del psutil.sensors_temperatures
                mon = TemperatureMonitor()
                self.assertEqual(mon._source, 'none')
                self.assertEqual(mon.get_temperatures(), [])
            finally:
                if saved is not None:
                    psutil.sensors_temperatures = saved


if __name__ == '__main__':
    unittest.main()
