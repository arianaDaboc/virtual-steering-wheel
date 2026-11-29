"""Runtime metrics: live FPS and latency, and the 30-second benchmark.

The benchmark records one row per camera frame and turns them into four
numbers: camera FPS, end-to-end latency (frame captured -> controller
updated), hand detection rate and steering jitter while the hands are held
still, before and after the One Euro filter. Pure logic, testable without
a camera.
"""
import csv
import math
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional


class FrameTimer:
    """Call `start()` when a frame arrives and `stop()` when it is handled.

    Pass the capture time to `start()` and `latency_ms` becomes the real
    delay from the camera read to the controller update, hand tracking included.
    """

    def __init__(self, smoothing: float = 0.1) -> None:
        self.smoothing = smoothing  # weight of the newest frame in the FPS average
        self.fps = 0.0
        self.latency_ms = 0.0
        self._t0 = time.perf_counter()
        self._last = self._t0

    def start(self, t_capture: Optional[float] = None) -> float:
        """Mark when this frame's work began (default: now) and return it, in seconds."""
        self._t0 = time.perf_counter() if t_capture is None else t_capture
        return self._t0

    def stop(self) -> None:
        """Mark the end of processing and update `fps` and `latency_ms`."""
        now = time.perf_counter()
        self.latency_ms = (now - self._t0) * 1000
        instant_fps = 1.0 / max(now - self._last, 1e-6)
        # exponential moving average keeps the number readable on screen
        self.fps += self.smoothing * (instant_fps - self.fps)
        self._last = now


@dataclass
class Sample:
    t: float                 # capture time, s
    latency_ms: float        # capture -> controller update
    both_hands: bool
    unfiltered: float        # steering value before the One Euro filter
    filtered: float          # after the filter (before the dead zone)
    output: float            # final value sent to the controller


class BenchmarkRecorder:
    """Collects one Sample per camera frame and summarizes them."""

    def __init__(self, window_s: float = 1.0, min_hands_share: float = 0.9,
                 still_range: float = 0.15) -> None:
        self.window_s = window_s              # jitter is measured in windows this long
        self.min_hands_share = min_hands_share  # a window needs both hands this often
        self.still_range = still_range        # ...and this little movement to count as "still"
        self.samples: List[Sample] = []

    def add(self, t: float, latency_ms: float, both_hands: bool,
            unfiltered: float = 0.0, filtered: float = 0.0, output: float = 0.0) -> None:
        self.samples.append(Sample(t, latency_ms, both_hands, unfiltered, filtered, output))

    def _still_windows(self) -> List[List[Sample]]:
        """Windows where both hands were seen and the unfiltered value barely moved."""
        if not self.samples:
            return []
        start, windows, current = self.samples[0].t, [], []
        for s in self.samples:
            if s.t - start >= self.window_s:
                windows.append(current)
                start, current = s.t, []
            current.append(s)
        windows.append(current)
        still = []
        for w in windows:
            hands = [s for s in w if s.both_hands]
            if len(w) < 5 or len(hands) < self.min_hands_share * len(w):
                continue
            values = [s.unfiltered for s in hands]
            if max(values) - min(values) <= self.still_range:
                still.append(hands)
        return still

    def summary(self) -> Dict[str, float]:
        """The benchmark numbers. Jitter is the median of the per-window standard deviations."""
        n = len(self.samples)
        if n < 2:
            raise ValueError("not enough frames recorded")
        duration = self.samples[-1].t - self.samples[0].t
        lat = sorted(s.latency_ms for s in self.samples)
        still = self._still_windows()

        def jitter(attr: str) -> float:
            if not still:
                return math.nan
            return statistics.median(statistics.pstdev(getattr(s, attr) for s in w) for w in still)

        return {
            "frames": n,
            "duration_s": duration,
            "fps": (n - 1) / duration if duration > 0 else math.nan,
            "latency_mean_ms": statistics.fmean(lat),
            "latency_p95_ms": lat[min(n - 1, int(0.95 * n))],
            "detection_rate": sum(s.both_hands for s in self.samples) / n,
            "still_windows": len(still),
            "jitter_unfiltered": jitter("unfiltered"),
            "jitter_filtered": jitter("filtered"),
            "jitter_output": jitter("output"),
        }

    def write_csv(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["t_s", "latency_ms", "both_hands", "unfiltered", "filtered", "output"])
            t0 = self.samples[0].t if self.samples else 0.0
            for s in self.samples:
                w.writerow([f"{s.t - t0:.4f}", f"{s.latency_ms:.2f}", int(s.both_hands),
                            f"{s.unfiltered:.5f}", f"{s.filtered:.5f}", f"{s.output:.5f}"])


def format_summary(r: Dict[str, float]) -> str:
    """The summary as a small Markdown table, ready for the README."""
    def jit(v: float) -> str:
        return "n/a (hands never held still)" if math.isnan(v) else f"{v:.4f}"
    reduction = ""
    if not math.isnan(r["jitter_unfiltered"]) and r["jitter_unfiltered"] > 0:
        reduction = f" ({100 * (1 - r['jitter_filtered'] / r['jitter_unfiltered']):.0f}% less)"
    rows = [
        ("Recorded", f"{r['duration_s']:.1f} s, {r['frames']:.0f} frames"),
        ("Camera + tracking rate", f"{r['fps']:.1f} FPS"),
        ("Latency, frame captured -> controller updated", f"{r['latency_mean_ms']:.1f} ms mean, {r['latency_p95_ms']:.1f} ms 95th percentile"),
        ("Both hands detected", f"{100 * r['detection_rate']:.1f}% of frames"),
        ("Steering jitter at rest, before the One Euro filter", jit(r["jitter_unfiltered"])),
        ("Steering jitter at rest, after the filter", jit(r["jitter_filtered"]) + reduction),
        ("Steering jitter at rest, final output (with dead zone)", jit(r["jitter_output"])),
    ]
    lines = ["| Metric | Result |", "|---|---|"] + [f"| {a} | {b} |" for a, b in rows]
    lines.append(f"\nJitter = standard deviation of the steering value (1.0 = full lock), "
                 f"median over {r['still_windows']:.0f} one-second windows with the hands held still.")
    return "\n".join(lines)
