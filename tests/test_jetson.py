#!/usr/bin/env python3
"""Tests for Jetson detection and the shared jtop singleton."""

import os
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from ros2top import jetson


class _FakeJtop:
    created = 0

    def __init__(self):
        _FakeJtop.created += 1
        self.started = False
        self.closed = False

    def start(self):
        self.started = True

    def close(self):
        self.closed = True


def _install_fake_jtop_module(cls=_FakeJtop):
    module = types.ModuleType('jtop')
    module.jtop = cls
    module.JtopException = Exception
    sys.modules['jtop'] = module


class TestJetsonDetection(unittest.TestCase):

    def setUp(self):
        jetson._JETSON_DETECTED = None

    def tearDown(self):
        jetson._JETSON_DETECTED = None

    def test_detected_via_nv_tegra_release(self):
        with patch.object(jetson, '_read_tegra_release_exists', return_value=True), \
             patch.object(jetson, '_read_device_tree_model', return_value=''):
            self.assertTrue(jetson.is_jetson())

    def test_detected_via_device_tree_model(self):
        with patch.object(jetson, '_read_tegra_release_exists', return_value=False), \
             patch.object(jetson, '_read_device_tree_model', return_value='NVIDIA Jetson Orin Nano'):
            self.assertTrue(jetson.is_jetson())

    def test_not_jetson_on_desktop(self):
        with patch.object(jetson, '_read_tegra_release_exists', return_value=False), \
             patch.object(jetson, '_read_device_tree_model', return_value='Some Desktop Board'):
            self.assertFalse(jetson.is_jetson())

    def test_detection_is_cached(self):
        with patch.object(jetson, '_read_tegra_release_exists', return_value=True) as m:
            jetson.is_jetson()
            jetson.is_jetson()
            self.assertEqual(m.call_count, 1)


class TestJtopSingleton(unittest.TestCase):

    def setUp(self):
        jetson._JTOP = None
        jetson._JTOP_TRIED = False
        _FakeJtop.created = 0

    def tearDown(self):
        jetson._JTOP = None
        jetson._JTOP_TRIED = False
        sys.modules.pop('jtop', None)

    def test_get_jtop_returns_shared_instance(self):
        _install_fake_jtop_module()
        first = jetson.get_jtop()
        second = jetson.get_jtop()
        self.assertIs(first, second)
        self.assertEqual(_FakeJtop.created, 1)   # constructed once
        self.assertTrue(first.started)
        self.assertTrue(jetson.jtop_available())

    def test_close_jtop_closes_and_resets(self):
        _install_fake_jtop_module()
        instance = jetson.get_jtop()
        jetson.close_jtop()
        self.assertTrue(instance.closed)
        self.assertIsNone(jetson._JTOP)
        self.assertFalse(jetson._JTOP_TRIED)

    def test_failure_returns_none_and_does_not_retry(self):
        class Boom(_FakeJtop):
            def __init__(self):
                raise RuntimeError("jtop.service not running")

        _install_fake_jtop_module(Boom)
        self.assertIsNone(jetson.get_jtop())
        self.assertFalse(jetson.jtop_available())
        # A second call must not retry construction.
        with patch.dict(sys.modules):  # keep module present
            self.assertIsNone(jetson.get_jtop())

    def test_close_when_never_created_is_safe(self):
        jetson.close_jtop()  # must not raise


if __name__ == '__main__':
    unittest.main()
