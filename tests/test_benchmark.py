import math
import random
import types

import numpy as np
import pytest

from metrics import BenchmarkRecorder, format_summary


def record(rec, seconds, fps=30.0, latency=20.0, hands=lambda t: True, value=lambda t: 0.0, noise=0.0):
    rng = random.Random(1)
    for k in range(int(seconds * fps)):
        t = k / fps
        v = value(t)
        raw = v + rng.gauss(0, noise)
        rec.add(t, latency, hands(t), raw, v + 0.2 * (raw - v), v)


def test_fps_latency_and_detection_rate():
    rec = BenchmarkRecorder()
    record(rec, 10, fps=30, latency=18, hands=lambda t: int(t * 10) % 4 != 0)  # hands lost 1/4 of the time
    r = rec.summary()
    assert r["fps"] == pytest.approx(30, rel=0.01)
    assert r["latency_mean_ms"] == pytest.approx(18)
    assert r["detection_rate"] == pytest.approx(0.75, abs=0.02)


def test_jitter_is_measured_only_while_the_hands_are_still():
    rec = BenchmarkRecorder()
    # 5 s still with noise, then 5 s of big steering movements
    record(rec, 10, value=lambda t: 0.0 if t < 5 else 0.8 * math.sin(3 * t), noise=0.01)
    r = rec.summary()
    assert r["still_windows"] in (4, 5)
    assert r["jitter_unfiltered"] == pytest.approx(0.01, rel=0.3)
    assert r["jitter_filtered"] < r["jitter_unfiltered"]


def test_no_still_hands_gives_no_jitter_number():
    rec = BenchmarkRecorder()
    record(rec, 5, value=lambda t: 0.8 * math.sin(4 * t))
    r = rec.summary()
    assert math.isnan(r["jitter_unfiltered"])
    assert "n/a" in format_summary(r)


def test_summary_table_and_csv(tmp_path):
    rec = BenchmarkRecorder()
    record(rec, 3, noise=0.01)
    table = format_summary(rec.summary())
    assert table.startswith("| Metric | Result |") and "FPS" in table and "% less" in table
    path = tmp_path / "logs" / "run.csv"
    rec.write_csv(path)
    lines = path.read_text().splitlines()
    assert lines[0].startswith("t_s,latency_ms,both_hands") and len(lines) == len(rec.samples) + 1


def test_too_few_frames_is_an_error():
    with pytest.raises(ValueError):
        BenchmarkRecorder().summary()


def test_benchmark_mode_records_and_stops_by_itself(tmp_path, monkeypatch):
    """The real main loop with a fake camera and fake hand tracking."""
    import sys
    try:
        import mediapipe as mp
        mp.solutions.drawing_utils  # noqa: B018 - only checks that the real package is there
    except (ImportError, AttributeError):
        # overlay.py imports mediapipe for drawing; the fake tracker needs none of it
        stub = types.SimpleNamespace(solutions=types.SimpleNamespace(
            drawing_utils=types.SimpleNamespace(draw_landmarks=lambda *a: None),
            hands=types.SimpleNamespace(HAND_CONNECTIONS=[])))
        monkeypatch.setitem(sys.modules, "mediapipe", stub)
    import main
    import hand_tracker
    from controller import create_controller

    def hand():
        pts = [types.SimpleNamespace(x=0.5, y=0.5)] * 21
        return types.SimpleNamespace(landmark=pts)

    class FakeTracker:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def find_two_hands(self, frame):
            return hand_tracker.TwoHands(hand(), hand(), np.array([200.0, 240.0]), np.array([440.0, 241.0]))

    class Cap:
        def read(self):
            return True, np.zeros((480, 640, 3), np.uint8)

    class Window:  # a display that shows nothing
        refresh_interval = None
        def show(self, frame, large=False): return -1
        def notify(self, text): pass
        def close(self): pass

    monkeypatch.setattr(main, "HandTracker", FakeTracker)
    monkeypatch.setattr(main, "draw_hands", lambda frame, hands: None)  # fake hands can't be drawn by MediaPipe
    monkeypatch.setattr(main, "PROJECT_DIR", tmp_path)
    cfg = main.load_config()
    cfg["benchmark"].update(seconds=0.6, warmup_seconds=0.2)
    cfg["controller"]["output"] = "none"
    rec = BenchmarkRecorder()
    main.run_loop(Cap(), create_controller(cfg["controller"]), Window(), cfg, bench=rec)
    r = rec.summary()
    assert r["detection_rate"] == 1.0 and 0.4 < r["duration_s"] < 0.7
    main.report_benchmark(rec, tmp_path / "logs")
    assert list((tmp_path / "logs").glob("benchmark-*.csv")) and list((tmp_path / "logs").glob("benchmark-*.md"))
