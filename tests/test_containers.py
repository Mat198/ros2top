#!/usr/bin/env python3
"""Tests for container identification (ros2top.containers)."""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from ros2top import containers

CID = 'a1b2c3d4e5f6' + '0' * 52  # 64 hex chars
assert len(CID) == 64


class TestParseCgroup(unittest.TestCase):

    def test_docker_cgroup_v2_systemd_driver(self):
        text = f'0::/system.slice/docker-{CID}.scope\n'
        self.assertEqual(containers.parse_cgroup(text), ('docker', CID))

    def test_docker_cgroup_v2_cgroupfs_driver(self):
        text = f'0::/docker/{CID}\n'
        self.assertEqual(containers.parse_cgroup(text), ('docker', CID))

    def test_docker_cgroup_v1_jetson_style(self):
        # JetPack 5 (Ubuntu 20.04) uses cgroup v1: one line per hierarchy.
        text = (
            f'12:pids:/docker/{CID}\n'
            f'11:memory:/docker/{CID}\n'
            f'10:cpu,cpuacct:/docker/{CID}\n'
            '1:name=systemd:/docker/' + CID + '\n'
            '0::/system.slice/containerd.service\n'
        )
        self.assertEqual(containers.parse_cgroup(text), ('docker', CID))

    def test_containerd(self):
        text = f'0::/system.slice/cri-containerd-{CID}.scope\n'
        self.assertEqual(containers.parse_cgroup(text), ('containerd', CID))

    def test_podman(self):
        text = f'0::/user.slice/user-1000.slice/user@1000.service/user.slice/libpod-{CID}.scope/container\n'
        self.assertEqual(containers.parse_cgroup(text), ('podman', CID))

    def test_kubernetes(self):
        text = ('0::/kubepods.slice/kubepods-besteffort.slice/'
                'kubepods-besteffort-pod1234_5678.slice/'
                f'cri-containerd-{CID}.scope\n')
        self.assertEqual(containers.parse_cgroup(text), ('k8s', CID))

    def test_host_process(self):
        self.assertIsNone(containers.parse_cgroup(
            '0::/user.slice/user-1000.slice/session-2.scope\n'))
        self.assertIsNone(containers.parse_cgroup(
            '0::/system.slice/docker.service\n'))  # the docker daemon itself
        self.assertIsNone(containers.parse_cgroup(''))


class TestGetContainer(unittest.TestCase):

    def setUp(self):
        containers.clear_cache()
        self.addCleanup(containers.clear_cache)
        proc = MagicMock()
        proc.create_time.return_value = 100.0
        patcher = patch('ros2top.containers.psutil.Process', return_value=proc)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_host_process_returns_none(self):
        with patch.object(containers, '_read_cgroup', return_value='0::/user.slice\n'):
            self.assertIsNone(containers.get_container(42))

    def test_name_resolved_via_docker(self):
        with patch.object(containers, '_read_cgroup',
                          return_value=f'0::/docker/{CID}\n'), \
             patch.object(containers, '_docker_container_name',
                          return_value='perception') as lookup:
            info = containers.get_container(42)
        self.assertEqual(info.name, 'perception')
        self.assertEqual(info.short_id, CID[:12])
        self.assertEqual(info.runtime, 'docker')
        lookup.assert_called_once_with(CID)

    def test_falls_back_to_short_id(self):
        with patch.object(containers, '_read_cgroup',
                          return_value=f'0::/docker/{CID}\n'), \
             patch.object(containers, '_docker_container_name', return_value=None):
            info = containers.get_container(42)
        self.assertEqual(info.name, CID[:12])

    def test_name_lookup_cached_per_container(self):
        with patch.object(containers, '_read_cgroup',
                          return_value=f'0::/docker/{CID}\n'), \
             patch.object(containers, '_docker_container_name',
                          return_value=None) as lookup:
            containers.get_container(42)
            containers.get_container(43)  # same container, other process
            containers.get_container(42)  # cached process
        lookup.assert_called_once()

    def test_forget_dead(self):
        with patch.object(containers, '_read_cgroup', return_value='') as read:
            containers.get_container(42)
            containers.forget_dead(set())
            containers.get_container(42)
        self.assertEqual(read.call_count, 2)


class TestDockerSocket(unittest.TestCase):

    def test_unreachable_socket_returns_none(self):
        with patch.dict(os.environ, {'DOCKER_HOST': 'unix:///nonexistent/docker.sock'}):
            self.assertIsNone(containers._docker_container_name(CID))

    def test_socket_path_from_docker_host(self):
        with patch.dict(os.environ, {'DOCKER_HOST': 'unix:///run/user/1000/docker.sock'}):
            self.assertEqual(containers._docker_socket_path(), '/run/user/1000/docker.sock')
        with patch.dict(os.environ, {'DOCKER_HOST': 'tcp://10.0.0.1:2375'}):
            self.assertEqual(containers._docker_socket_path(), '/var/run/docker.sock')

    def test_name_from_engine_api(self):
        response = MagicMock(status=200)
        response.read.return_value = b'{"Name": "/perception", "Id": "x"}'
        conn = MagicMock()
        conn.getresponse.return_value = response
        with patch.object(containers.os, 'access', return_value=True), \
             patch.object(containers, '_UnixHTTPConnection', return_value=conn):
            self.assertEqual(containers._docker_container_name(CID), 'perception')
        conn.request.assert_called_once_with('GET', f'/containers/{CID}/json')

    def test_engine_api_error_returns_none(self):
        conn = MagicMock()
        conn.getresponse.return_value = MagicMock(status=404)
        with patch.object(containers.os, 'access', return_value=True), \
             patch.object(containers, '_UnixHTTPConnection', return_value=conn):
            self.assertIsNone(containers._docker_container_name(CID))


if __name__ == '__main__':
    unittest.main()
