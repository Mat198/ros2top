# ros2top Python Example

`ros2top` **auto-discovers** running ROS2 nodes, so no integration code is
needed in your nodes. This example is just an ordinary ROS2 node you can run to
see it appear in `ros2top`.

## example_node.py

A minimal ROS2 node that publishes on `example_topic`, subscribes to
`example_input`, and burns a little CPU each tick so it shows a non-zero %CPU.

### Usage

1. **Prerequisites:**
   - ROS2 installed and sourced
   - ros2top installed (`pip install -e .` from the project root)

2. **Run the example node:**

   ```bash
   cd examples/python
   python3 example_node.py
   ```

3. **Monitor with ros2top:**

   ```bash
   # In another terminal
   ros2top
   ```

   The node appears in the table (named after its process). Sort by `%CPU` to
   find the busiest nodes.

## Monitoring your own nodes

Nothing to do — just run your nodes and launch `ros2top`. It finds every ROS2
process owned by your user by detecting the `rmw` library every node loads, and
names each row from its command line.

## Troubleshooting

- **Node not appearing:** Confirm the node is actually running (`ros2 node
  list`) and owned by the same user as `ros2top`. Press `r` in ros2top to force
  an immediate rescan.
