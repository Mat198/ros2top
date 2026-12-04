#!/usr/bin/env python3
"""
Core node monitoring functionality
"""

import time
import psutil
from typing import Dict, List, Optional, NamedTuple, Tuple
from .ros2_utils import is_ros2_available, check_ros2_environment
from .gpu_monitor import GPUMonitor
from .temperature import TemperatureMonitor
from .ros_discovery import discover_ros2_processes, invalidate_cache as invalidate_discovery_cache
from . import containers


class NodeInfo(NamedTuple):
    """Information about a monitored process/node"""
    name: str
    pid: int
    cpu_percent: float
    ram_mb: float
    gpu_memory_mb: int
    gpu_utilization: float
    gpu_device_id: int
    start_time: float  # Unix timestamp
    container: str = ""  # container name (or short ID); "" for host processes


class NodeMonitor:
    """Monitor registered processes and their resource usage (supports both ROS2 nodes and generic processes)"""
    
    def __init__(self, refresh_interval: float = 5.0):
        self.refresh_interval = refresh_interval
        self.last_refresh = 0.0
        self.processes: Dict[str, psutil.Process] = {}
        self.cores = psutil.cpu_count()
        self.gpu_monitor = GPUMonitor()
        self.temperature_monitor = TemperatureMonitor()
        # Why the last kill_process() call failed, if it did (for the UI).
        self.last_kill_error: Optional[str] = None

        # Check ROS2 availability
        self.ros2_available = is_ros2_available()

    def cleanup(self):
        """Cleanup resources.

        This is the teardown path that actually runs (main.py calls it in its
        finally block), so it must release the GPU/jtop resources.
        """
        self.shutdown()

    def get_temperatures(self) -> List[dict]:
        """Host temperature sensors: [{label, current, high, critical}, ...]."""
        return self.temperature_monitor.get_temperatures()
        
    def is_ros2_available(self) -> bool:
        """Check if ROS2 is available"""
        return self.ros2_available
    
    def is_gpu_available(self) -> bool:
        """Check if GPU monitoring is available"""
        return self.gpu_monitor.is_available()
    
    def get_gpu_count(self) -> int:
        """Get number of available GPUs"""
        return self.gpu_monitor.get_gpu_count()

    def get_gpu_info(self, device_id: int):
        """Get detailed info for a GPU device (name, memory, utilization)."""
        return self.gpu_monitor.get_gpu_info(device_id)
    
    def update_nodes(self) -> bool:
        """
        Update the list of monitored nodes and processes
        
        Returns:
            True if nodes were updated, False otherwise
        """
        current_time = time.time()
        
        if current_time - self.last_refresh < self.refresh_interval:
            return False
            
        try:
            # Get all processes to monitor (ROS2 nodes + registered processes)
            all_processes = self._get_all_processes_to_monitor()
            
            # Update processes based on discovered nodes
            current_names = [name for name, pid in all_processes]
            self._remove_dead_nodes(current_names)
            self._add_new_nodes_with_pids(all_processes)
            
            self.last_refresh = current_time
            return True
            
        except Exception:
            return False
    
    def _get_all_processes_to_monitor(self) -> List[Tuple[str, int]]:
        """Get all ROS2 node processes to monitor via auto-discovery."""
        try:
            return discover_ros2_processes()
        except Exception:
            return []
    
    def _remove_dead_nodes(self, current_nodes: List[str]):
        """Remove processes for nodes that no longer exist"""
        # Convert current_nodes to set of unique keys for comparison
        current_unique_keys = set()
        for node_name, pid in self._get_all_processes_to_monitor():
            current_unique_keys.add(f"{node_name}:{pid}")
        
        nodes_to_remove = [key for key in self.processes if key not in current_unique_keys]
        for key in nodes_to_remove:
            del self.processes[key]
    
    def _add_new_nodes_with_pids(self, nodes_with_pids: List[Tuple[str, int]]):
        """Add new nodes to monitoring using pre-discovered PIDs"""
        for node, pid in nodes_with_pids:
            # Use a unique key combining node name and PID to allow multiple nodes with same name
            unique_key = f"{node}:{pid}"
            if unique_key not in self.processes:
                try:
                    proc = psutil.Process(pid)
                    # Initialize CPU measurement
                    proc.cpu_percent()
                    self.processes[unique_key] = proc
                except psutil.NoSuchProcess:
                    pass
    
    def cleanup_dead_processes(self):
        """Remove processes that are no longer running"""
        nodes_to_remove = []
        for node, process in self.processes.items():
            try:
                if not process.is_running():
                    nodes_to_remove.append(node)
            except psutil.NoSuchProcess:
                nodes_to_remove.append(node)
        
        for node in nodes_to_remove:
            del self.processes[node]

        containers.forget_dead({p.pid for p in self.processes.values()})
    
    def get_node_info_list(self) -> List[NodeInfo]:
        """
        Get information for all monitored nodes
        
        Returns:
            List of NodeInfo objects
        """
        node_infos = []
        
        for unique_key, process in self.processes.items():
            try:
                # Extract original node name from unique key (format: "node_name:pid")
                node_name = unique_key.rsplit(':', 1)[0]
                
                # Get CPU usage (normalized by number of cores)
                raw_cpu = process.cpu_percent()
                cpu_pct = raw_cpu / self.cores if self.cores > 0 else raw_cpu
                
                # Get RAM memory usage in MB
                memory_info = process.memory_info()
                ram_mb = memory_info.rss / (1024 * 1024)  # Resident Set Size in MB
                
                # Get process start time - prefer registry registration time
                start_time = self._get_process_start_time(node_name, process)
                
                # Get GPU usage
                gpu_mem, gpu_util, gpu_id = self.gpu_monitor.get_gpu_usage(process.pid)

                # Container the node runs in ("" for host processes)
                container = containers.get_container(process.pid)
                
                node_info = NodeInfo(
                    name=node_name,
                    pid=process.pid,
                    cpu_percent=cpu_pct,
                    ram_mb=ram_mb,
                    gpu_memory_mb=gpu_mem,
                    gpu_utilization=gpu_util,
                    gpu_device_id=gpu_id,
                    start_time=start_time,
                    container=container.name if container else "",
                )
                
                node_infos.append(node_info)
                
            except psutil.NoSuchProcess:
                # Process died, will be cleaned up in next update
                continue
            except Exception:
                # Skip this process if we can't get info
                continue
        
        return node_infos
    
    def _get_process_start_time(self, node_name: str, process: psutil.Process) -> float:
        """Get the process start time (Unix timestamp)."""
        try:
            return process.create_time()
        except Exception:
            # If all else fails, use current time
            return time.time()
    
    def get_nodes_count(self) -> int:
        """Get number of monitored nodes"""
        return len(self.processes)
    
    def force_refresh(self):
        """Force refresh of node list on next update"""
        self.last_refresh = 0.0
        invalidate_discovery_cache()
        containers.clear_cache()
    
    def kill_process(self, node_name: str, pid: int = None, force: bool = False) -> bool:
        """
        Kill a monitored process
        
        Args:
            node_name: Name of the node/process to kill
            pid: Specific PID to kill (optional, if not provided kills first match)
            force: If True, use SIGKILL instead of SIGTERM
            
        Returns:
            True if kill was successful, False otherwise
        """
        self.last_kill_error = None

        # Find the process to kill
        process_to_kill = None
        key_to_remove = None
        
        if pid is not None:
            # Look for specific node name and PID combination
            unique_key = f"{node_name}:{pid}"
            if unique_key in self.processes:
                process_to_kill = self.processes[unique_key]
                key_to_remove = unique_key
        else:
            # Find first process matching the node name
            for key, process in self.processes.items():
                if key.startswith(f"{node_name}:"):
                    process_to_kill = process
                    key_to_remove = key
                    break
        
        if process_to_kill is None:
            self.last_kill_error = "not found"
            return False
            
        try:
            if force:
                # Force kill with SIGKILL
                process_to_kill.kill()
            else:
                # Graceful termination with SIGTERM
                process_to_kill.terminate()
            
            # Wait briefly to see if process terminates
            try:
                process_to_kill.wait(timeout=1.0)
            except psutil.TimeoutExpired:
                # Process didn't terminate within timeout
                pass
                
            return True
            
        except psutil.AccessDenied:
            # Typically a root-owned process (e.g. inside a container) while
            # ros2top runs as a regular user.
            self.last_kill_error = "permission denied"
            return False
        except psutil.NoSuchProcess:
            self.last_kill_error = "no such process"
            return False
    
    def shutdown(self):
        """Clean shutdown of monitoring"""
        self.processes.clear()
        self.gpu_monitor.shutdown()
        # Stop the shared jtop background thread, if any (Jetson only).
        from . import jetson
        jetson.close_jtop()
    
    def get_system_info(self) -> Dict[str, str]:
        """Get system information"""
        info = {
            'CPU Cores': str(self.cores),
            'GPU Count': str(self.get_gpu_count()),
            'Monitored Nodes': str(self.get_nodes_count()),
        }
        
        # Add ROS2 environment info if available
        try:
            ros2_env = check_ros2_environment()
            info.update(ros2_env)
        except Exception:
            # If ROS2 environment check fails, just skip it
            info['ROS2 Available'] = str(self.ros2_available)
        
        return info
