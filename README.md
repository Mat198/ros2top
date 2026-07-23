# ROS2Top

A real-time monitor for ROS2 nodes showing CPU, RAM, and GPU usage - like `htop` but for ROS2 nodes.

<!-- ![ROS2Top Demo]() -->

## Features

- 🔍 **Automatic discovery** of all running ROS2 nodes — no code changes needed
- 💻 **CPU** and 🧠 **RAM** usage tracked per node (process-tree aware)
- 🎮 **GPU usage** (NVIDIA desktop via NVML; **Jetson** via jtop — aggregate only)
- 🌡️ **Temperature** monitoring (CPU / GPU / thermal zones)
- 🖥️ **Modern terminal UI** ([Textual](https://textual.textualize.io/)):
  sortable columns, full scrolling, mouse support, kill dialog
- 🔄 **Auto-refresh** with configurable interval

## Installation

### From PyPI (when published)

```bash
pip install ros2top
```

### From Source

```bash
git clone https://github.com/AhmedARadwan/ros2top.git
cd ros2top
pip install -e .
```

### On NVIDIA Jetson

For GPU/temperature monitoring on Jetson, install the optional `jetson` extra,
which pulls in [jetson-stats](https://github.com/rbonghi/jetson_stats). It
requires `sudo` and a running `jtop.service`:

```bash
sudo pip install -U jetson-stats     # installs and enables jtop.service
pip install -e '.[jetson]'
```

Note: on Jetson, GPU usage is **aggregate only** (Tegra exposes no per-process
GPU accounting), so per-node GPU columns show `--`.

## Requirements

- Python 3.9+
- NVIDIA drivers (for GPU monitoring on desktop/discrete GPUs)
- NVIDIA Jetson: `jetson-stats` / `jtop.service` (via the `[jetson]` extra)

### Python Dependencies

- `psutil>=5.8.0`
- `pynvml>=11.0.0`
- `textual>=1.0`

## Usage

### Examples

- **[Python Example](examples/python/README.md)**: A ROS2 node you can run to see it auto-discovered by ros2top

### Basic Usage

```bash
# Run ros2top
ros2top
```

By default, `ros2top` **auto-discovers** every ROS2 node already running on
the machine (owned by the current user) with no code changes required. Nodes
that opt into the [registration API](#node-registration-api) are shown with
richer metadata and take precedence. Use `--no-discovery` to show only
registered nodes.

### Command Line Options

```bash
ros2top --help                # Show help
ros2top --refresh 2          # Refresh every 2 seconds (default: 5)
ros2top --no-discovery       # Only show nodes registered via the API
ros2top --version           # Show version
```

### Interactive Controls

The enhanced terminal UI provides responsive and interactive controls:

| Key        | Action                        |
| ---------- | ----------------------------- |
| `q` or `Q` | Quit application              |
| `h` or `H` | Show help dialog              |
| `r` or `R` | Force refresh node list       |
| `p` or `P` | Pause/resume monitoring       |
| `+` or `=` | Increase refresh rate         |
| `-`        | Decrease refresh rate         |
| `↑` / `↓`  | Navigate through nodes        |
| `Tab`      | Cycle focus between UI panels |
| `Space`    | Force immediate update        |
| `Home/End` | Jump to first/last node       |

## Terminal UI

### Visual Features

- **Color-coded usage bars**: Green (low), Yellow (medium), Red (high)
- **Real-time progress bars** for CPU, memory, and GPU
- **Interactive navigation** with keyboard shortcuts
- **Adaptive refresh rates** for optimal performance

### System Overview Panel

The top panel shows real-time system information:

- CPU usage (per-core or summary based on terminal size)
- Memory usage with progress bar
- GPU utilization and memory (if available)
- ROS2 status and active node count

## Display Columns

| Column      | Description                                     |
| ----------- | ----------------------------------------------- |
| **Node**    | ROS2 node name                                  |
| **PID**     | Process ID                                      |
| **%CPU**    | CPU usage percentage (normalized by core count) |
| **RAM(MB)** | RAM usage in megabytes                          |
| **GPU#**    | GPU device number (if using GPU)                |
| **GPU%**    | GPU utilization percentage                      |
| **GMEM**    | GPU memory usage in MB                          |

## Examples

### Monitor nodes with 2-second refresh

```bash
ros2top --refresh 2
```

## How It Works

1. **Node Discovery**: Two complementary sources are merged:
   - _Auto-discovery_ (default): scans processes owned by the current user and
     identifies ROS2 nodes by the `rmw`/`rcl` shared libraries every node
     loads. The node name is derived best-effort from the process command line
     (an explicit `__node:=` remap when present, otherwise the script or
     executable name). `ros2 launch` orchestrators and the ROS2 CLI daemon are
     excluded.
   - _Registration API_: nodes that call `register_node()` provide an exact
     name and PID plus extra metadata, and take precedence over discovery.
2. **Resource Monitoring**: Uses `psutil` for CPU/RAM and `pynvml` for GPU metrics.
3. **Display**: Curses-based terminal interface for real-time updates.

## Troubleshooting

### No GPU monitoring

- Install NVIDIA drivers
- Install pynvml: `pip install pynvml`

### Nodes not showing up

- Verify nodes are running: `ros2 node list`
- Check node info: `ros2 node info /your_node`
- Some nodes might not have detectable PIDs

## Development

### Setup Development Environment

```bash
git clone https://github.com/AhmedARadwan/ros2top.git
cd ros2top
pip install -e .
```

### Running Tests

```bash
python -m pytest tests/
```

### Code Style

```bash
black ros2top/
flake8 ros2top/
mypy ros2top/
```

## Architecture

```text
ros2top/
├── ros2top/                 # Python package
│   ├── __init__.py         # Package initialization and public API
│   ├── main.py             # CLI entry point
│   ├── node_monitor.py     # Core monitoring logic
│   ├── ros_discovery.py    # Auto-discovery of running ROS2 nodes
│   ├── gpu_monitor.py      # GPU monitoring
│   ├── ros2_utils.py       # ROS2 utilities
│   └── tui/                # Textual terminal UI
│       ├── app.py          # Textual App (node table, sorting, controls)
│       ├── widgets.py      # System-overview panel
│       ├── kill_dialog.py  # Kill confirmation modal
│       ├── format.py       # Formatting helpers
│       └── ros2top.tcss    # UI stylesheet
├── examples/               # Example nodes
│   └── python/
│       ├── README.md
│       └── example_node.py
├── tests/                  # Test suite
│   ├── __init__.py
│   └── test_ros2top.py
├── pyproject.toml          # Python build configuration
├── requirements.txt        # Python dependencies
├── LICENSE                 # MIT license
└── README.md              # This file
```

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests
5. Submit a pull request

## License

MIT License - see [LICENSE](LICENSE) file for details.

## Changelog

### v1.0.0

- New [Textual](https://textual.textualize.io/) UI: sortable columns
  (CPU/RAM/GPU/name/PID), full scrolling, mouse support, modal kill dialog.
- Auto-discovery is now the sole node source; the JSON node registry and the
  C++/Python registration API have been removed.
- Requires Python 3.9+.

### v0.1.3

- Remove dependency on ROS2 to start ros2top.

### v0.1.2

- Enhance README

### v0.1.1

- Add example usage
- Enhance README

### v0.1.0

- Initial release
- Basic node monitoring with CPU, RAM, GPU usage
- Terminal interface with curses
- Command line options
- Node registration and process mapping

## Similar Tools

- `htop` - System process monitor
- `nvtop` - GPU process monitor
- `ros2 node list` - Basic ROS2 node listing

## Acknowledgments

- Inspired by `htop` and `nvtop`
- Built for the ROS2 community
- Uses `psutil` for system monitoring and `pynvml` for GPU monitoring

## Node Detection

`ros2top` **auto-discovers** running ROS2 nodes — no code changes or
registration needed. It scans processes owned by the current user and
identifies ROS2 nodes by the `rmw`/`rcl` shared libraries every node loads
(works for both C++ `rclcpp` and Python `rclpy` nodes). Each row is named
best-effort from the process command line (an explicit `__node:=` remap when
present, otherwise the script or executable name). `ros2 launch` orchestrators
and the ROS2 CLI daemon are excluded.

Just run your nodes and launch `ros2top`. Press `r` to force an immediate
rescan.
