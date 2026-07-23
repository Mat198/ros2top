"""
ROS2Top - A real-time monitor for ROS2 nodes showing CPU, RAM, and GPU usage
"""

__version__ = "1.0.0"  # This will be automatically updated by GitHub Actions when publishing
__author__ = "Ahmed Radwan"
__email__ = "ahmed.ali.radwan94@gmail.com"

# Import main monitoring functionality
from .node_monitor import NodeMonitor
from .gpu_monitor import GPUMonitor
from .tui.app import Ros2TopApp, run_app
from .tui.app import run_app as run_ui  # backwards-compatible alias

__all__ = [
    'NodeMonitor',
    'GPUMonitor',
    'Ros2TopApp',
    'run_app',
    'run_ui',
]
