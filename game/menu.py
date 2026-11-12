"""Start-screen logic: choose a track with the wheel, start with a fist.

Pure logic, no drawing, so it can be tested without a window. The steering
value moves the selection one card per turn (turn, come back to the
center, turn again), and holding the brake (a fist) for `start_hold`
seconds starts the race. The keyboard does the same with arrows and Enter.
"""
from typing import Any, Dict, Sequence


class Menu:
    def __init__(self, options: Sequence[str], selected: str, cfg: Dict[str, Any]) -> None:
        self.options = list(options)
        self.index = self.options.index(selected)
        self.cfg = cfg
        self.reset()

    def reset(self) -> None:
        """Called when the menu opens: hands must first come back to neutral."""
        self.progress = 0.0     # 0..1, how long the fist has been held
        self.armed = False      # the wheel was back at the center since the last move
        self.released = False   # the brake was let go since the menu opened

    @property
    def selected(self) -> str:
        return self.options[self.index]

    def move(self, step: int) -> None:
        """Select the card `step` places to the right (stops at the ends)."""
        self.index = max(0, min(len(self.options) - 1, self.index + step))
        self.progress = 0.0

    def update(self, steer: float, brake: float, dt: float) -> bool:
        """Feed one frame of inputs; returns True when the race should start."""
        cfg = self.cfg
        if abs(steer) < cfg["rearm_threshold"]:
            self.armed = True
        elif self.armed and abs(steer) > cfg["select_threshold"]:
            self.move(1 if steer > 0 else -1)
            self.armed = False
        if brake < 0.5:
            self.released = True
            self.progress = 0.0
        elif self.released:
            # a fist still closed from braking in the race must not start a new one
            self.progress += dt / cfg["start_hold"]
            if self.progress >= 1.0:
                self.progress = 0.0
                return True
        return False
