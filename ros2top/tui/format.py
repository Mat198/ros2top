"""Formatting and color helpers shared by the TUI."""

import time

from rich.text import Text

# Usage thresholds (percent) for green/yellow/red coloring.
USAGE_HIGH = 80.0
USAGE_MED = 50.0

# Temperature thresholds (absolute degrees Celsius).
TEMP_HIGH = 85.0
TEMP_MED = 70.0


def format_uptime(uptime_seconds: float) -> str:
    """Format a duration in seconds as ``DDd:HHh:MMm:SSs`` (trimmed).

    Only the largest non-zero unit and below are shown, e.g. 90s -> "01m:30s".
    """
    try:
        s = int(uptime_seconds)
        if s < 0:
            s = 0
        days = s // 86400
        hours = (s % 86400) // 3600
        minutes = (s % 3600) // 60
        seconds = s % 60

        if days > 0:
            return f"{days:02d}d:{hours:02d}h:{minutes:02d}m:{seconds:02d}s"
        if hours > 0:
            return f"{hours:02d}h:{minutes:02d}m:{seconds:02d}s"
        if minutes > 0:
            return f"{minutes:02d}m:{seconds:02d}s"
        return f"{seconds:02d}s"
    except (ValueError, TypeError, OSError):
        return "unknown"


def uptime_since(start_time: float) -> str:
    """Uptime string for a process given its Unix start timestamp."""
    return format_uptime(time.time() - start_time)


def usage_color(percent: float) -> str:
    """Rich color name for a usage percentage."""
    if percent >= USAGE_HIGH:
        return "red"
    if percent >= USAGE_MED:
        return "yellow"
    return "green"


def usage_text(value: float, suffix: str = "") -> Text:
    """A Rich ``Text`` for a usage value, colored by threshold."""
    return Text(f"{value:.1f}{suffix}", style=usage_color(value))


def temp_color(celsius: float) -> str:
    """Rich color name for a temperature in degrees Celsius."""
    if celsius >= TEMP_HIGH:
        return "red"
    if celsius >= TEMP_MED:
        return "yellow"
    return "green"


def bar(percent: float, width: int = 20) -> Text:
    """A colored horizontal bar of the given cell width."""
    pct = max(0.0, min(100.0, percent))
    filled = int(round(pct / 100.0 * width))
    filled = max(0, min(width, filled))
    t = Text()
    t.append("█" * filled, style=usage_color(pct))
    t.append("░" * (width - filled), style="grey37")
    return t
