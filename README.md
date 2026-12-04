# ROS2Top

A real-time monitor for ROS2 nodes showing CPU, RAM, and GPU usage - like `htop` but for ROS2 nodes.

<!-- ![ROS2Top Demo]() -->

## Features

- 🔍 **Automatic discovery** of all running ROS2 nodes — no code changes needed
- 🐳 **Docker / container aware**: finds nodes running inside containers and
  shows which container each node is in, with an optional per-container view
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

`ros2top` **auto-discovers** every ROS2 node already running on the machine,
including nodes inside Docker containers, with no code changes required. See
[Docker / containers](#docker--containers) for what running with or without
`sudo` changes.

### Command Line Options

```bash
ros2top --help                # Show help
ros2top --refresh 2          # Refresh every 2 seconds (default: 1)
ros2top --version            # Show version
```

### Interactive Controls

| Key                 | Action                                     |
| ------------------- | ------------------------------------------ |
| `q`                 | Quit                                       |
| `r`                 | Force refresh of the node list             |
| `p`                 | Pause / resume                             |
| `k`                 | Kill the selected node (with confirmation) |
| `c` / `m` / `g`     | Sort by CPU / RAM / GPU (again to reverse) |
| `n` / `P`           | Sort by name / PID                         |
| `v`                 | Toggle the per-container (grouped) view    |
| `Enter` on a group  | Collapse / expand that container group     |
| `+` or `=` / `-`    | Faster / slower refresh                    |
| `↑` / `↓`           | Move the selection                         |
| Click a header      | Sort by that column                        |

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
| **PID**       | Process ID (host PID, also for container nodes)   |
| **Node**      | ROS2 node name                                  |
| **Container** | Container name (or short ID); `host` otherwise  |
| **%CPU**    | CPU usage percentage (normalized by core count) |
| **RAM(MB)** | RAM usage in megabytes                          |
| **GPU#**    | GPU device number (if using GPU)                |
| **GPU%**    | GPU utilization percentage                      |
| **GMEM**    | GPU memory usage in MB                          |

## Docker / containers

Nodes running inside containers are discovered automatically: container
processes are visible from the host, so `ros2top` runs **on the host** and
needs no changes inside the containers.

- **Container column**: each node shows the container it runs in. The name is
  read from the Docker daemon socket (`/var/run/docker.sock`, or `DOCKER_HOST`
  when it is a `unix://` path), which needs root or membership in the `docker`
  group; otherwise the 12-character container ID is shown. Docker, containerd,
  Podman and Kubernetes containers are recognized, on cgroup v1 and v2.
- **Per-container view**: press `v` to group the table by container. Each
  group header shows the summed CPU, RAM and GPU memory of the ROS nodes in
  that container; press `Enter` on a header to collapse or expand it.
- **Running with `sudo`** gives the most reliable detection and lets you kill
  container nodes. Containers usually run as root, and a regular user cannot
  inspect root processes' loaded libraries or signal them. Without `sudo`,
  root-owned nodes are still detected when they were started with
  `--ros-args` (e.g. by `ros2 launch`) or from an ament executable path
  (`/opt/ros/<distro>/lib/<pkg>/<exe>`, `<ws>/install/.../lib/<pkg>/<exe>`).
  For a virtualenv install, call the venv's binary:

  ```bash
  sudo ~/ros2top/.venv/bin/ros2top
  ```

- **Jetson**: works the same on Jetson (JetPack 5 and 6). Per-node GPU columns
  still show `--` (Tegra has no per-process GPU accounting); running with
  `sudo` also gives access to `jtop`.
- **Running `ros2top` itself in a container**: the container needs the host
  PID namespace, plus the Docker socket for names and, on Jetson, the jtop
  socket:

  ```bash
  docker run --rm -it --pid=host \
    -v /var/run/docker.sock:/var/run/docker.sock \
    -v /run/jtop.sock:/run/jtop.sock \
    <image-with-ros2top> ros2top
  ```

## Examples

### Monitor nodes with 2-second refresh

```bash
ros2top --refresh 2
```

## How It Works

1. **Node Discovery**: scans all host processes (including those inside
   containers) and identifies ROS2 nodes by a `--ros-args` block, the
   `rmw`/`rcl` shared libraries every node loads, or — when those libraries
   can't be inspected — an ament executable path. The node name is derived
   best-effort from the command line. `ros2 launch` orchestrators and the
   ROS2 CLI daemon are excluded.
2. **Container Identification**: reads `/proc/<pid>/cgroup` to find the
   container and asks the Docker daemon for its name.
3. **Resource Monitoring**: Uses `psutil` for CPU/RAM, NVML (desktop) or jtop
   (Jetson) for GPU, and the host's sensors for temperatures.
4. **Display**: [Textual](https://textual.textualize.io/) terminal UI.

## Troubleshooting

### No GPU monitoring

- Install NVIDIA drivers
- Install pynvml: `pip install pynvml`

### Nodes not showing up

- Verify nodes are running: `ros2 node list`
- Nodes in containers owned by root: run `ros2top` with `sudo` (see
  [Docker / containers](#docker--containers))
- Press `r` to force an immediate rescan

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
│   ├── containers.py       # Container identification (cgroup + Docker API)
│   ├── gpu_monitor.py      # GPU monitoring
│   ├── ros2_utils.py       # ROS2 utilities
│   └── tui/                # Textual terminal UI
│       ├── app.py          # Textual App (node table, sorting, controls)
│       ├── grouping.py     # Per-container grouping of nodes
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

### Unreleased

- Discover ROS2 nodes running inside Docker (and containerd/Podman/k8s)
  containers, including root-owned ones.
- New Container column and per-container grouped view (`v`).
- Kill failures caused by missing permissions now suggest running with `sudo`.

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
registration needed. It scans all host processes, including those inside
containers, and identifies ROS2 nodes by the `rmw`/`rcl` shared libraries every
node loads (works for both C++ `rclcpp` and Python `rclpy` nodes). Each row is named
best-effort from the process command line (an explicit `__node:=` remap when
present, otherwise the script or executable name). `ros2 launch` orchestrators
and the ROS2 CLI daemon are excluded.

Just run your nodes and launch `ros2top`. Press `r` to force an immediate
rescan.
