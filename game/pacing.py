"""Keeps the game smooth on slow computers.

Pure logic, no window. Each frame the game reports how long its own work
took (physics + drawing) and how long the whole frame lasted. From that the
governor decides two things:

- how much roadside scenery to draw: when the work no longer fits the time
  budget, far scenery is dropped step by step, and it comes back only when
  there is plenty of time to spare;
- whether vsync is hurting: frames that last much longer than the work in
  them mean the wait for the monitor is the slow part, so the game should
  switch to its own timer.
"""
from typing import Any, Dict


class FrameGovernor:
    def __init__(self, cfg: Dict[str, Any]) -> None:
        self.cfg = cfg
        self.levels = list(cfg["scenery_levels"])  # segments of scenery, most first
        self.level = 0
        self.work_ms = 0.0     # smoothed time of the game's own work per frame
        self.frame_ms = 0.0    # smoothed time from one frame to the next
        self._over = 0.0       # s the work has been over budget
        self._under = 0.0      # s the work has been comfortably under it
        self._stalled = 0.0    # s the frames have been long although the work is short

    @property
    def scenery_segments(self) -> int:
        return self.levels[self.level]

    def update(self, work_s: float, frame_s: float) -> None:
        """Feed one frame: its work time and its full duration, in seconds."""
        cfg = self.cfg
        k = cfg["smoothing"]
        self.work_ms += k * (work_s * 1000 - self.work_ms)
        self.frame_ms += k * (frame_s * 1000 - self.frame_ms)
        self._over = self._over + frame_s if self.work_ms > cfg["budget_ms"] else 0.0
        self._under = self._under + frame_s if self.work_ms < cfg["comfortable_ms"] else 0.0
        if self._over > cfg["patience"] and self.level < len(self.levels) - 1:
            self.level += 1
            self._over = 0.0
        elif self._under > 2 * cfg["patience"] and self.level > 0:
            self.level -= 1
            self._under = 0.0
        slow = self.frame_ms > 1000 / cfg["vsync_min_fps"] and self.work_ms < cfg["budget_ms"]
        self._stalled = self._stalled + frame_s if slow else 0.0

    def vsync_stalled(self) -> bool:
        """True once frames have been slow for a while with little work in them."""
        if self._stalled > self.cfg["patience"]:
            self._stalled = 0.0
            return True
        return False
