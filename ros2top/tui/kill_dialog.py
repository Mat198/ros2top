"""Kill-confirmation modal screen."""

from textual.app import ComposeResult
from textual.containers import Grid
from textual.screen import ModalScreen
from textual.widgets import Button, Label


class KillConfirm(ModalScreen[bool]):
    """Ask the user to confirm killing a process. Returns True if confirmed."""

    BINDINGS = [
        ("y", "confirm", "Kill"),
        ("n", "cancel", "Cancel"),
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(self, node_name: str, pid: int) -> None:
        super().__init__()
        self._node_name = node_name
        self._pid = pid

    def compose(self) -> ComposeResult:
        yield Grid(
            Label(
                f"Kill [b]{self._node_name}[/b]  (PID {self._pid})?",
                id="kill-question",
            ),
            Button("Kill", variant="error", id="kill-yes"),
            Button("Cancel", variant="primary", id="kill-no"),
            id="kill-dialog",
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "kill-yes")

    def action_confirm(self) -> None:
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)
