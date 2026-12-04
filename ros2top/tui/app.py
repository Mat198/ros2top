"""Textual application: the ros2top node table and controls."""

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import DataTable, Footer, Header

from .format import uptime_since, usage_text
from .grouping import group_nodes, node_sort_key
from .kill_dialog import KillConfirm
from .widgets import SystemPanel

# (column key, header label, NodeInfo attribute, default sort descending?)
COLUMNS = [
    ("pid", "PID", "pid", False),
    ("name", "Node", "name", False),
    ("container", "Container", "container", False),
    ("cpu", "%CPU", "cpu_percent", True),
    ("ram", "RAM(MB)", "ram_mb", True),
    ("gpunum", "GPU#", "gpu_device_id", True),
    ("gpu", "%GPU", "gpu_utilization", True),
    ("gmem", "GMEM", "gpu_memory_mb", True),
    ("uptime", "Uptime", "start_time", False),
]

_ATTR_LABEL = {attr: label for _, label, attr, _ in COLUMNS}
_DEFAULT_DESC = {attr: desc for _, _, attr, desc in COLUMNS}
_ATTR_BY_COLKEY = {col: attr for col, _, attr, _ in COLUMNS}

_MIN_INTERVAL = 0.2
_MAX_INTERVAL = 10.0


class Ros2TopApp(App):
    """htop-style monitor for auto-discovered ROS2 nodes."""

    CSS_PATH = "ros2top.tcss"

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "force_refresh", "Refresh"),
        Binding("p", "toggle_pause", "Pause"),
        Binding("k", "kill", "Kill"),
        Binding("c", "sort('cpu_percent')", "Sort CPU"),
        Binding("m", "sort('ram_mb')", "Sort RAM"),
        Binding("g", "sort('gpu_utilization')", "Sort GPU"),
        Binding("n", "sort('name')", "Sort name"),
        Binding("v", "toggle_group", "Group"),
        Binding("P", "sort('pid')", "Sort PID", show=False),
        Binding("plus", "faster", "Faster", show=False),
        Binding("equals_sign", "faster", "Faster", show=False),
        Binding("minus", "slower", "Slower", show=False),
    ]

    def __init__(self, monitor, interval: float = 1.0):
        super().__init__()
        self.monitor = monitor
        self.interval = max(_MIN_INTERVAL, min(_MAX_INTERVAL, interval))
        self.paused = False
        self.sort_attr = "cpu_percent"
        self.sort_reverse = True
        self._node_infos = []
        self._row_keys = []
        self._pending_kill = None
        self._timer = None
        self.grouped = False
        self.collapsed = set()  # names of collapsed container groups

    # ------------------------------------------------------------------ setup
    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield SystemPanel(id="system-panel")
        yield DataTable(id="nodes-table", cursor_type="row", zebra_stripes=True)
        yield Footer()

    def on_mount(self) -> None:
        self.title = "ros2top"
        self.table = self.query_one("#nodes-table", DataTable)
        self.system_panel = self.query_one("#system-panel", SystemPanel)
        for col_key, label, _attr, _desc in COLUMNS:
            self.table.add_column(label, key=col_key)
        self.table.focus()
        self._update_subtitle()
        self._refresh_data()
        self._timer = self.set_interval(self.interval, self._refresh_data)

    # --------------------------------------------------------------- data flow
    def _refresh_data(self) -> None:
        if not self.paused:
            try:
                self.monitor.update_nodes()
                self.monitor.cleanup_dead_processes()
                self._node_infos = self.monitor.get_node_info_list()
            except Exception:
                pass
        self.system_panel.update_stats(self.monitor, sample_cpu=not self.paused)
        self._populate()

    def _populate(self) -> None:
        table = self.table

        # Preserve the current selection across the clear/re-add.
        prev_key = None
        if self._row_keys and 0 <= table.cursor_row < len(self._row_keys):
            prev_key = self._row_keys[table.cursor_row]

        table.clear()
        self._row_keys = []

        if self.grouped:
            for group in group_nodes(self._node_infos, self.sort_attr, self.sort_reverse):
                self._add_group_row(group)
                if group.name not in self.collapsed:
                    for node in group.nodes:
                        self._add_node_row(node, indent="  ")
        else:
            nodes = sorted(self._node_infos, key=node_sort_key(self.sort_attr),
                           reverse=self.sort_reverse)
            for node in nodes:
                self._add_node_row(node)

        if prev_key in self._row_keys:
            table.move_cursor(row=self._row_keys.index(prev_key), animate=False)

    def _add_node_row(self, node, indent: str = "") -> None:
        has_gpu = node.gpu_device_id >= 0
        key = f"{node.name}:{node.pid}"
        self.table.add_row(
            str(node.pid),
            f"{indent}{node.name}",
            node.container or Text("host", style="dim"),
            usage_text(node.cpu_percent),
            Text(f"{node.ram_mb:.1f}"),
            str(node.gpu_device_id) if has_gpu else Text("--", style="dim"),
            usage_text(node.gpu_utilization) if has_gpu else Text("--", style="dim"),
            str(node.gpu_memory_mb) if has_gpu else Text("--", style="dim"),
            uptime_since(node.start_time),
            key=key,
        )
        self._row_keys.append(key)

    def _add_group_row(self, group) -> None:
        arrow = "▶" if group.name in self.collapsed else "▼"
        count = len(group.nodes)
        label = Text.assemble(
            (f"{arrow} {group.name}", "bold"),
            (f"  ({count} node{'s' if count != 1 else ''})", "dim"),
        )
        cpu = usage_text(group.cpu)
        cpu.stylize("bold")
        key = f"group:{group.name}"
        self.table.add_row(
            "",
            label,
            "",
            cpu,
            Text(f"{group.ram:.1f}", style="bold"),
            Text("--", style="dim"),
            Text("--", style="dim"),
            Text(str(group.gmem), style="bold") if group.gmem else Text("--", style="dim"),
            "",
            key=key,
        )
        self._row_keys.append(key)

    # ---------------------------------------------------------------- actions
    def action_sort(self, attr: str) -> None:
        if attr == self.sort_attr:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_attr = attr
            self.sort_reverse = _DEFAULT_DESC.get(attr, True)
        self._update_subtitle()
        self._populate()

    def on_data_table_header_selected(self, event: DataTable.HeaderSelected) -> None:
        col_key = getattr(event.column_key, "value", event.column_key)
        attr = _ATTR_BY_COLKEY.get(col_key)
        if attr:
            self.action_sort(attr)

    def action_toggle_group(self) -> None:
        self.grouped = not self.grouped
        self._update_subtitle()
        self._populate()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Enter on a container header collapses / expands that group."""
        key = getattr(event.row_key, "value", event.row_key)
        if isinstance(key, str) and key.startswith("group:"):
            name = key[len("group:"):]
            if name in self.collapsed:
                self.collapsed.discard(name)
            else:
                self.collapsed.add(name)
            self._populate()

    def action_toggle_pause(self) -> None:
        self.paused = not self.paused
        self._update_subtitle()

    def action_force_refresh(self) -> None:
        self.monitor.force_refresh()
        self._refresh_data()

    def action_faster(self) -> None:
        self.interval = max(_MIN_INTERVAL, round(self.interval - 0.2, 1))
        self._reschedule()

    def action_slower(self) -> None:
        self.interval = min(_MAX_INTERVAL, round(self.interval + 0.2, 1))
        self._reschedule()

    def action_kill(self) -> None:
        node = self._selected_node()
        if node is None:
            if self._row_keys:
                self.notify("Select a node to kill", severity="warning")
            return
        self._pending_kill = node
        self.push_screen(KillConfirm(node.name, node.pid), self._after_kill)

    # --------------------------------------------------------------- helpers
    def _after_kill(self, confirmed: bool) -> None:
        node = self._pending_kill
        self._pending_kill = None
        if confirmed and node is not None:
            ok = self.monitor.kill_process(node.name, node.pid)
            message = f"{'Killed' if ok else 'Failed to kill'} {node.name} (PID {node.pid})"
            if not ok and getattr(self.monitor, "last_kill_error", None) == "permission denied":
                message += ": permission denied, run ros2top with sudo"
            self.notify(message, severity="information" if ok else "error")
            self.monitor.force_refresh()
            self._refresh_data()

    def _selected_node(self):
        if not self._row_keys:
            return None
        idx = self.table.cursor_row
        if idx is None or idx < 0 or idx >= len(self._row_keys):
            return None
        key = self._row_keys[idx]
        for node in self._node_infos:
            if f"{node.name}:{node.pid}" == key:
                return node
        return None

    def _reschedule(self) -> None:
        if self._timer is not None:
            self._timer.stop()
        self._timer = self.set_interval(self.interval, self._refresh_data)
        self._update_subtitle()

    def _update_subtitle(self) -> None:
        arrow = "v" if self.sort_reverse else "^"
        label = _ATTR_LABEL.get(self.sort_attr, self.sort_attr)
        grouped = "  |  grouped" if self.grouped else ""
        paused = "  |  PAUSED" if self.paused else ""
        self.sub_title = f"sort: {label} {arrow}  |  every {self.interval:g}s{grouped}{paused}"


def run_app(monitor, interval: float = 1.0) -> bool:
    """Entry point used by the CLI; runs the Textual app to completion."""
    Ros2TopApp(monitor, interval=interval).run()
    return True
