"""System-overview widget: per-core CPU, RAM, and GPU usage bars."""

import psutil
from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual.widgets import Static

from .format import bar, temp_color, usage_color


class SystemPanel(Static):
    """Top panel showing host CPU/RAM/GPU. Refreshed each tick by the app."""

    def update_stats(self, monitor, sample_cpu: bool = True) -> None:
        """Rebuild the panel from live system data.

        Args:
            monitor: the NodeMonitor (for GPU access).
            sample_cpu: when False (paused), skip CPU/RAM sampling and keep the
                bars static rather than showing misleading fresh values.
        """
        self.update(self._build_content(monitor, sample_cpu))

    def _build_content(self, monitor, sample_cpu: bool):
        renderables = []

        # --- CPU (per-core mini bars, wrapped into a grid) ---
        if sample_cpu:
            per_core = psutil.cpu_percent(percpu=True)
        else:
            per_core = []

        if per_core:
            cores_per_row = max(1, min(8, len(per_core)))
            grid = Table.grid(padding=(0, 2))
            for _ in range(cores_per_row):
                grid.add_column()
            row = []
            for i, pct in enumerate(per_core):
                cell = Text.assemble(
                    (f"{i:>2} ", "dim"), bar(pct, 8), (f" {pct:4.0f}%", usage_color(pct))
                )
                row.append(cell)
                if len(row) == cores_per_row:
                    grid.add_row(*row)
                    row = []
            if row:
                grid.add_row(*row)
            renderables.append(grid)

        # --- RAM ---
        if sample_cpu:
            mem = psutil.virtual_memory()
            used_g = mem.used / (1024 ** 3)
            total_g = mem.total / (1024 ** 3)
            ram_line = Text.assemble(
                ("RAM ", "bold"),
                bar(mem.percent, 30),
                (f" {used_g:5.2f}/{total_g:5.2f} GB", usage_color(mem.percent)),
            )
            renderables.append(ram_line)

        # --- GPU ---
        gpu_temp = None
        if monitor.is_gpu_available():
            for gpu_id in range(monitor.get_gpu_count()):
                info = monitor.get_gpu_info(gpu_id)
                if not info:
                    continue
                util = float(info.get("utilization_gpu", 0))
                used = info.get("memory_used_mb", 0)
                total = info.get("memory_total_mb", 0)
                mem_pct = (used / total * 100.0) if total else 0.0
                name = info.get("name", f"GPU{gpu_id}")
                parts = [
                    (f"GPU{gpu_id} ", "bold"),
                    bar(util, 20),
                    (f" {util:4.0f}%  ", usage_color(util)),
                    bar(mem_pct, 12),
                    (f" {used}/{total} MB  ", usage_color(mem_pct)),
                    (name, "dim"),
                ]
                temp_c = info.get("temperature_c")
                if temp_c is not None:
                    gpu_temp = temp_c if gpu_temp is None else max(gpu_temp, temp_c)
                    parts.append((f"  {temp_c:.0f}°C", temp_color(temp_c)))
                renderables.append(Text.assemble(*parts))

        # --- Temperatures (compact summary line) ---
        if sample_cpu:
            temp_line = self._temperature_line(monitor, gpu_temp)
            if temp_line is not None:
                renderables.append(temp_line)

        if not renderables:
            renderables.append(Text("(paused)", style="dim"))

        return Group(*renderables)

    def _temperature_line(self, monitor, gpu_temp):
        """One compact line: CPU / GPU / hottest zone, color-coded.

        Returns None when no temperature data is available.
        """
        try:
            temps = monitor.get_temperatures()
        except Exception:
            temps = []

        cpu_temp = None
        for entry in temps:
            label = entry.get("label", "").lower()
            if any(tag in label for tag in ("cpu", "core", "package", "tdie", "k10temp")):
                cpu_temp = entry.get("current")
                break

        hottest = None
        for entry in temps:
            current = entry.get("current")
            if current is None:
                continue
            if hottest is None or current > hottest[1]:
                hottest = (entry.get("label", "?"), current)

        if cpu_temp is None and gpu_temp is None and hottest is None:
            return None

        parts = [("TEMP ", "bold")]
        if cpu_temp is not None:
            parts.append((f" CPU {cpu_temp:.0f}°C", temp_color(cpu_temp)))
        if gpu_temp is not None:
            parts.append((f"  GPU {gpu_temp:.0f}°C", temp_color(gpu_temp)))
        if hottest is not None:
            parts.append((f"  hottest {hottest[0]} {hottest[1]:.0f}°C",
                          temp_color(hottest[1])))
        return Text.assemble(*parts)
