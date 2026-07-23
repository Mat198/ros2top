#!/usr/bin/env python3
"""
ROS2 environment helpers.
"""

import subprocess
from typing import Dict


def is_ros2_available() -> bool:
    """Check if ROS2 is available in the environment"""
    try:
        result = subprocess.run(['ros2', '--help'],
                              capture_output=True,
                              text=True,
                              timeout=5)
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def check_ros2_environment() -> Dict[str, str]:
    """Check ROS2 environment variables and status"""
    import os
    
    env_info = {}
    
    # Check key ROS2 environment variables
    ros_vars = [
        'ROS_DOMAIN_ID',
        'ROS_LOCALHOST_ONLY', 
        'RMW_IMPLEMENTATION',
        'ROS_DISTRO'
    ]
    
    for var in ros_vars:
        env_info[var] = os.environ.get(var, 'Not set')
    
    # Check if ROS2 is available
    env_info['ros2_available'] = str(is_ros2_available())
    
    return env_info