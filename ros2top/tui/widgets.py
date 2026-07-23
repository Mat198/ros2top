"""System-overview widget: per-core CPU, RAM, and GPU usage bars."""

import psutil
from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual.widgets import Static

from .format import bar, usage_color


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
                gpu_line = Text.assemble(
                    (f"GPU{gpu_id} ", "bold"),
                    bar(util, 20),
                    (f" {util:4.0f}%  ", usage_color(util)),
                    bar(mem_pct, 12),
                    (f" {used}/{total} MB  ", usage_color(mem_pct)),
                    (name, "dim"),
                )
                renderables.append(gpu_line)

        if not renderables:
            renderables.append(Text("(paused)", style="dim"))

        return Group(*renderables)
