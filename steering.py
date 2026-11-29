"""Steering math: hand-line angle, calibration, One Euro filter and deadzone.

Everything here is pure logic, so it can be tested without a camera.
"""
import math
from typing import Optional, Sequence, Tuple

from calibration import Calibration


class OneEuroFilter:
    """Adaptive low-pass filter (Casiez et al., 2012).

    Smooths heavily when the signal moves slowly (kills jitter) and lightly
    when it moves fast (keeps latency low).
    """

    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.0, d_cutoff: float = 1.0) -> None:
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.reset()

    def reset(self) -> None:
        """Forget the history; the next sample passes through unchanged."""
        self.x_prev: Optional[float] = None
        self.dx_prev = 0.0
        self.t_prev: Optional[float] = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x: float, t: float) -> float:
        """Filter sample `x` taken at time `t` (seconds)."""
        if self.x_prev is None or self.t_prev is None:
            self.x_prev, self.t_prev = x, t
            return x
        dt = max(t - self.t_prev, 1e-6)
        dx = (x - self.x_prev) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        dx_hat = a_d * dx + (1 - a_d) * self.dx_prev
        # faster movement -> higher cutoff -> less smoothing
        cutoff = self.min_cutoff + self.beta * abs(dx_hat)
        a = self._alpha(cutoff, dt)
        x_hat = a * x + (1 - a) * self.x_prev
        self.x_prev, self.dx_prev, self.t_prev = x_hat, dx_hat, t
        return x_hat


def steering_angle_deg(left_pt: Sequence[float], right_pt: Sequence[float]) -> float:
    """Angle of the left->right hand line against the horizontal, in degrees.

    Image y grows downwards, so positive = right hand lower = turning right.
    """
    dx = right_pt[0] - left_pt[0]
    dy = right_pt[1] - left_pt[1]
    return math.degrees(math.atan2(dy, dx))


def apply_deadzone(value: float, deadzone: float) -> float:
    """Zero out |value| < deadzone and rescale the rest back to the full range.

    The rescale avoids a jump from 0 to `deadzone` at the edge of the zone.
    """
    if abs(value) < deadzone:
        return 0.0
    return math.copysign((abs(value) - deadzone) / (1 - deadzone), value)


def response_curve(value: float, exponent: float) -> float:
    """Shape the output: exponent > 1 makes small hand movements gentler.

    With 1.5, half a turn gives 0.35 instead of 0.5, while full lock stays
    1.0. Hands are not precise, so this makes small corrections easier.
    """
    return math.copysign(abs(value) ** exponent, value)


def clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    """Limit `value` to [low, high]."""
    return max(low, min(high, value))


def balance_spans(left: float, right: float, max_ratio: float) -> Tuple[float, float]:
    """Bring the left and right ranges closer if one is much bigger than the other.

    A calibration can measure a short side when a hand leaves the camera
    image, and then that side reaches full lock much sooner (it feels too
    sensitive while the other side feels late). The spans keep their
    geometric mean but may differ by at most `max_ratio` (1.0 = always equal).
    """
    ratio = max(left, right) / min(left, right)
    if ratio <= max_ratio:
        return left, right
    mean = math.sqrt(left * right)
    big, small = mean * math.sqrt(max_ratio), mean / math.sqrt(max_ratio)
    return (big, small) if left > right else (small, big)


class SteeringProcessor:
    """Turns two palm positions into a steering value in [-1, 1].

    Full lock is `max_angle_deg` away from neutral on each side, unless a
    calibration measured the user's own left/right range. The two sides can
    differ, because people rarely turn exactly as far both ways, but only by
    `max_span_ratio` (see `balance_spans`).
    """

    def __init__(self, max_angle_deg: float, deadzone: float,
                 min_cutoff: float, beta: float, d_cutoff: float = 1.0,
                 response_exponent: float = 1.0, gain: float = 1.0,
                 max_span_ratio: float = 1.2) -> None:
        self.max_angle_deg = max_angle_deg
        self.gain = gain  # full lock at 1/gain of the calibrated turn
        self.deadzone = deadzone
        self.response_exponent = response_exponent
        self.filter = OneEuroFilter(min_cutoff, beta, d_cutoff)
        self.neutral_offset = 0.0
        self.max_span_ratio = max_span_ratio
        # measured ranges (saved as they are) and the balanced ones in use
        self.left_span_deg: Optional[float] = None   # None = use max_angle_deg
        self.right_span_deg: Optional[float] = None
        self._spans = (max_angle_deg, max_angle_deg)
        self.last_raw_angle: Optional[float] = None
        self.last_unfiltered = 0.0   # steering value before the One Euro filter
        self.last_filtered = 0.0     # ...and after it (before the dead zone)

    def update(self, left_pt: Sequence[float], right_pt: Sequence[float], t: float) -> float:
        """Process one frame and return the steering value."""
        self.last_raw_angle = steering_angle_deg(left_pt, right_pt)
        offset = self.last_raw_angle - self.neutral_offset
        span = self._spans[1] if offset >= 0 else self._spans[0]
        # gain > 1: full lock comes before the hands reach the calibrated
        # maximum, which people rarely turn to while actually driving
        value = clamp(self.gain * offset / span)
        self.last_unfiltered = value          # kept for the benchmark's jitter numbers
        value = self.filter(value, t)
        self.last_filtered = value
        return response_curve(apply_deadzone(value, self.deadzone), self.response_exponent)

    def apply_calibration(self, cal: Calibration) -> None:
        """Use a measured neutral angle and (if present) the measured lock range."""
        self.neutral_offset = cal.neutral_deg
        self.left_span_deg = cal.left_span_deg
        self.right_span_deg = cal.right_span_deg
        if cal.left_span_deg is None or cal.right_span_deg is None:
            self._spans = (self.max_angle_deg, self.max_angle_deg)
        else:
            self._spans = balance_spans(cal.left_span_deg, cal.right_span_deg,
                                        self.max_span_ratio)
        if cal.sensitivity is not None:  # a fresh calibration keeps the current one
            self.gain = cal.sensitivity
        self.filter.reset()

    @property
    def spans_in_use(self) -> Tuple[float, float]:
        """(left, right) range in degrees after balancing."""
        return self._spans

    def current_calibration(self) -> Calibration:
        """The calibration in use, ready to be saved."""
        return Calibration(self.neutral_offset, self.left_span_deg, self.right_span_deg,
                           self.gain)

    def calibrate(self, raw_angle: Optional[float] = None) -> bool:
        """Treat `raw_angle` (default: the last measured angle) as straight ahead.

        Returns False if there is no angle to calibrate from yet.
        """
        angle = self.last_raw_angle if raw_angle is None else raw_angle
        if angle is None:
            return False
        self.neutral_offset = angle
        self.filter.reset()  # old samples were relative to the previous offset
        return True
