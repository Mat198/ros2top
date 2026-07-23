#!/usr/bin/env python3
"""
Example ROS2 node for trying out ros2top.

ros2top auto-discovers any running ROS2 node -- no integration code is
required. Just run this node in one terminal and ``ros2top`` in another; it
will appear in the table by its process name.

This node publishes on ``example_topic``, subscribes to ``example_input``, and
burns a little CPU each tick so it shows a non-zero %CPU in ros2top.
"""

import time

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import String


class ExampleNode(Node):
    """A minimal publisher/subscriber node that does a bit of work."""

    def __init__(self):
        super().__init__('example_node')

        self.publisher = self.create_publisher(String, 'example_topic', 10)
        self.subscription = self.create_subscription(
            String, 'example_input', self.listener_callback, 10)
        self.timer = self.create_timer(1.0, self.timer_callback)
        self.message_count = 0

        self.get_logger().info('Example node started (run "ros2top" to see it)')

    def timer_callback(self):
        msg = String()
        msg.data = f'Hello from example_node! Message #{self.message_count}'
        self.publisher.publish(msg)
        self.get_logger().info(f'Published: {msg.data}')
        self.message_count += 1

        # Simulate ~100 ms of CPU work so ros2top shows a non-zero %CPU.
        start = time.time()
        while time.time() - start < 0.1:
            _ = sum(i * i for i in range(1000))

    def listener_callback(self, msg):
        self.get_logger().info(f'Received: {msg.data}')
        time.sleep(0.05)  # simulate processing


def main(args=None):
    rclpy.init(args=args)
    node = ExampleNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        try:
            node.destroy_node()
        except KeyboardInterrupt:
            pass
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
