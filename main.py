"""
Virtual Steering Wheel
Drive a racing game with two hands in front of the webcam.

Keys:  k     = guided calibration (straight, full left, full right)
       c     = quick re-center (hold your hands in the "wheel straight" position)
       g     = toggle sending inputs to the controller
       SPACE = skip the rest of the guided calibration
       q     = quit

Options:
       --calibrate                 force the guided calibration on start
       --output {auto,gamepad,keyboard,none,game}   override controller.output
                                   (game = built-in PyGame track, no external game needed)
       --benchmark [SECONDS]       measure FPS, latency, detection rate and jitter
                                   (default 30 s), print a summary and save a CSV in logs/
"""
import argparse
import ctypes
import math
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

import cv2
import numpy as np
import yaml

from calibration import CalibrationSession, load_calibration, save_calibration
from camera_worker import CameraWorker
from controller import Controller, create_controller
from display import QUIT_KEY, CvWindow, Display
from gestures import is_fist
from hand_tracker import HandTracker, TwoHands
from metrics import BenchmarkRecorder, FrameTimer, format_summary
from overlay import draw_calibration, draw_hands, draw_hud, draw_message
from steering import SteeringProcessor, steering_angle_deg

PROJECT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = PROJECT_DIR / "config.yaml"
KEY_SPACE = 32


def load_config(path: Path = CONFIG_PATH) -> Dict[str, Any]:
    """Read the YAML config into a nested dict."""
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Webcam hand-tracking steering wheel")
    p.add_argument("--calibrate", action="store_true",
                   help="run the guided calibration even if a saved one exists")
    p.add_argument("--output", choices=["auto", "gamepad", "keyboard", "none", "game"],
                   help="controller output (overrides config.yaml)")
    p.add_argument("--benchmark", nargs="?", type=float, const=-1.0, metavar="SECONDS",
                   help="measure FPS, latency, detection rate and steering jitter "
                        "(default length from config.yaml), then print a summary")
    return p.parse_args()


def open_camera(cfg: Dict[str, Any]) -> cv2.VideoCapture:
    """Open the webcam through DirectShow with the configured resolution."""
    cap = cv2.VideoCapture(cfg["index"], cv2.CAP_DSHOW)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg["width"])
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg["height"])
    cap.set(cv2.CAP_PROP_BUFFERSIZE, cfg["buffer_size"])
    cap.set(cv2.CAP_PROP_FPS, cfg["fps"])
    if cfg["exposure"] is not None:
        # many webcams halve their frame rate in dim light to expose longer;
        # a fixed exposure keeps 30 FPS (0.25 = manual mode in DirectShow)
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
        cap.set(cv2.CAP_PROP_EXPOSURE, cfg["exposure"])
    return cap


@contextmanager
def fine_timer() -> Iterator[None]:
    """Ask Windows for 1 ms timer steps while the program runs.

    By default Windows wakes a waiting thread only every ~15 ms, so a wait
    of "until the next redraw" often overshoots and frames come unevenly.
    """
    winmm = ctypes.windll.winmm if sys.platform == "win32" else None
    if winmm:
        winmm.timeBeginPeriod(1)
    try:
        yield
    finally:
        if winmm:
            winmm.timeEndPeriod(1)


def main() -> None:
    args = parse_args()
    cfg = load_config()
    bench: Optional[BenchmarkRecorder] = None
    if args.benchmark is not None:
        b = cfg["benchmark"]
        if args.benchmark > 0:
            b["seconds"] = args.benchmark
        bench = BenchmarkRecorder(b["jitter_window_s"], b["min_hands_share"], b["still_range"])
        cfg["controller"]["output"] = "none"   # measure the tracking, send nothing
    if args.output and bench is None:
        cfg["controller"]["output"] = args.output
    cap = open_camera(cfg["camera"])
    if not cap.isOpened():
        print(f"[!] Could not open camera {cfg['camera']['index']}. Try another "
              "camera.index in config.yaml or close apps that use the camera.")
        return

    controller: Controller
    display: Display
    if cfg["controller"]["output"] == "game":
        from game.app import RacingGame  # imported here: pygame is only needed in this mode
        game = RacingGame(cfg["game"])
        controller, display = game, game  # the game is both the output and the window
    else:
        controller = create_controller(cfg["controller"])
        display = CvWindow(cfg["overlay"]["window_name"])
    try:
        with fine_timer():
            run_loop(cap, controller, display, cfg, args.calibrate, bench)
    except KeyboardInterrupt:
        pass  # Ctrl+C: exit cleanly, the finally block does the rest
    finally:
        # every exit path (q, Ctrl+C, exception) leaves the controller neutral
        controller.close()
        display.close()
        cap.release()
    if bench is not None:
        report_benchmark(bench, PROJECT_DIR / cfg["benchmark"]["log_dir"])


def report_benchmark(bench: BenchmarkRecorder, log_dir: Path) -> None:
    """Print the summary table and save it with the raw samples in `log_dir`."""
    if len(bench.samples) < 2:
        print("[!] The benchmark recorded no frames (was the window closed early?).")
        return
    table = format_summary(bench.summary())
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bench.write_csv(log_dir / f"benchmark-{stamp}.csv")
    (log_dir / f"benchmark-{stamp}.md").write_text(table + "\n", encoding="utf-8")
    print("\n" + table + "\n")
    print(f"[i] Saved logs/benchmark-{stamp}.csv (one row per frame) and logs/benchmark-{stamp}.md")


def new_session(cfg: Dict[str, Any]) -> CalibrationSession:
    return CalibrationSession(cfg["hold_seconds"], cfg["include_range"], cfg["min_span_deg"],
                              cfg["max_spread_deg"], cfg["max_jump_deg"], cfg["motion_frames"])


def finish_session(session: CalibrationSession, steering: SteeringProcessor, path: Path) -> None:
    """Apply and save the result; a cancelled session keeps the old calibration."""
    cal = session.result()
    if cal is None:
        print("[i] Calibration cancelled, keeping the previous one.")
        return
    steering.apply_calibration(cal)
    save_calibration(steering.current_calibration(), path)  # keeps the chosen sensitivity
    spans = ("default range" if cal.left_span_deg is None else
             f"left {cal.left_span_deg:.1f} deg, right {cal.right_span_deg:.1f} deg")
    print(f"[i] Calibrated: neutral {cal.neutral_deg:+.1f} deg, {spans}. Saved to {path.name}")
    print_spans(steering)


def print_spans(steering: SteeringProcessor) -> None:
    """Say when the two sides were evened out, so the user knows why."""
    if steering.left_span_deg is None or steering.right_span_deg is None:
        return
    left, right = steering.spans_in_use
    if (left, right) != (steering.left_span_deg, steering.right_span_deg):
        print(f"[i] The two sides were very different, using left {left:.1f} deg, right "
              f"{right:.1f} deg. Keep both hands in the image while turning, then press k.")


def run_loop(cap: cv2.VideoCapture, controller: Controller, display: Display,
             cfg: Dict[str, Any], force_calibration: bool = False,
             bench: Optional[BenchmarkRecorder] = None) -> None:
    """Take tracked frames from the camera thread -> steer -> send -> draw, until quit.

    The display is refreshed at its own rate (`display.refresh_interval`):
    the game redraws smoothly at 60 FPS even when hand tracking is slower,
    and new steering values are used as soon as they arrive.

    With `bench`, every frame after a short warm-up is recorded for
    `benchmark.seconds`, then the loop ends by itself.
    """
    cam_cfg, ui_cfg, cal_cfg = cfg["camera"], cfg["overlay"], cfg["calibration"]
    sens_cfg = cfg["sensitivity"]
    steering = SteeringProcessor(**cfg["steering"])
    max_extended = cfg["gestures"]["max_extended_fingers_for_fist"]
    auto_throttle = cfg["controller"]["auto_throttle"]
    timer = FrameTimer(ui_cfg["fps_smoothing"])
    sending = controller.available and controller.starts_enabled

    # reuse the last calibration if there is one; otherwise guide the user
    cal_path = PROJECT_DIR / cal_cfg["file"]
    saved = load_calibration(cal_path)
    if saved is not None:
        steering.apply_calibration(saved)
        print(f"[i] Loaded calibration from {cal_path.name} (press k to redo it).")
        print_spans(steering)
    session: Optional[CalibrationSession] = None
    if bench is None and (force_calibration or saved is None):
        session = new_session(cal_cfg)
    if bench is not None and saved is None:
        print("[!] No calibration saved yet: the benchmark uses the default range.")
    bench_cfg = cfg["benchmark"]
    bench_start: Optional[float] = None  # capture time of the first frame

    # what is on screen until the first camera frame arrives
    shown = np.zeros((cam_cfg["height"], cam_cfg["width"], 3), np.uint8)
    draw_message(shown, "Starting camera...")
    hands: Optional[TwoHands] = None
    # a hand that slips out of view for a moment (common when turning hard)
    # keeps the last inputs for `hold` seconds instead of snapping to neutral
    hold = cfg["controller"]["lost_hands_hold"]
    last_inputs, last_seen, last_warning = (0.0, 0.0, 0.0), -math.inf, -math.inf
    low_fps_since: Optional[float] = None  # when the camera frame rate dropped
    last_show = time.perf_counter()

    with HandTracker(**cfg["tracking"]) as tracker:
        worker = CameraWorker(cap, tracker, cam_cfg["mirror"], cam_cfg["max_read_failures"])
        worker.start()
        try:
            while True:
                # wait for a new camera result, but never past the next redraw
                interval = display.refresh_interval
                refresh = ui_cfg["camera_wait"] if interval is None else interval
                wait = max(0.0, refresh - (time.perf_counter() - last_show))
                tracked = worker.get(wait)
                if worker.failed:
                    print("[!] The camera stopped sending frames.")
                    break
                if tracked is not None:
                    frame, hands = tracked.frame, tracked.hands
                    t0 = timer.start(tracked.t_capture)
                    steer, throttle, brake = 0.0, 0.0, 0.0  # neutral unless driving
                    if hands is not None:
                        draw_hands(frame, hands)

                    if session is not None:
                        # calibrating: measure the raw angle, never drive the car
                        angle = (steering_angle_deg(hands.left_palm, hands.right_palm)
                                 if hands is not None else None)
                        session.update(angle, t0)
                    elif hands is not None:
                        steer = steering.update(hands.left_palm, hands.right_palm, t0)
                        braking = (is_fist(hands.left, max_extended)
                                   or is_fist(hands.right, max_extended))
                        brake = 1.0 if braking else 0.0
                        throttle = 0.0 if braking else auto_throttle
                        last_inputs, last_seen = (steer, throttle, brake), t0
                    elif t0 - last_seen < hold:
                        steer, throttle, brake = last_inputs  # brief dropout: carry on

                    if sending:
                        controller.send(steer, throttle, brake)
                    timer.stop()
                    bench_note = None
                    if bench is not None:
                        bench_start = t0 if bench_start is None else bench_start
                        elapsed = t0 - bench_start - bench_cfg["warmup_seconds"]
                        if elapsed < 0:
                            bench_note = f"Benchmark: hold both hands still, starting in {-elapsed:.0f} s"
                        elif elapsed < bench_cfg["seconds"]:
                            seen = hands is not None
                            bench.add(t0, timer.latency_ms, seen,
                                      steering.last_unfiltered if seen else 0.0,
                                      steering.last_filtered if seen else 0.0, steer)
                            bench_note = f"Benchmark: keep your hands still ({bench_cfg['seconds'] - elapsed:.0f} s left)"
                        else:
                            break

                    if not controller.available:
                        status = controller.name
                    else:
                        status = f"{controller.name} {'ON' if sending else 'OFF'}"
                    if session is not None:
                        draw_calibration(frame, session.index + 1, len(session.steps),
                                         session.step.instruction, session.progress,
                                         session.message, ui_cfg)
                        if hands is None:
                            draw_message(frame, "Show both hands", y=ui_cfg["panel_height"] + 30)
                    else:
                        draw_hud(frame, steer, throttle, brake, timer.fps, timer.latency_ms,
                                 status, steering.max_angle_deg, ui_cfg)
                        # a webcam that drops to ~15 FPS in dim light doubles the delay
                        if timer.fps < ui_cfg["low_fps_warning"]:
                            low_fps_since = t0 if low_fps_since is None else low_fps_since
                        else:
                            low_fps_since = None
                        slow_camera = (low_fps_since is not None
                                       and t0 - low_fps_since > ui_cfg["low_fps_seconds"])
                        if bench_note:
                            draw_message(frame, bench_note)
                        elif hands is None:
                            draw_message(frame, "Show both hands")
                        elif slow_camera:
                            msg = "Camera is slow: add light (see camera.exposure)"
                            draw_message(frame, msg)
                            if t0 - last_warning > ui_cfg["warning_interval"]:
                                display.notify(msg)
                                last_warning = t0
                        elif max(hands.left_palm[1], hands.right_palm[1]) > \
                                ui_cfg["low_hands_warning"] * frame.shape[0]:
                            # a palm this low means the hand is about to leave the
                            # frame on a hard turn: ask for a better camera angle
                            draw_message(frame, "Hands too low: move back or tilt the camera up")
                            if t0 - last_warning > ui_cfg["warning_interval"]:
                                display.notify("Hands too low: move back or tilt the camera up")
                                last_warning = t0
                    shown = frame
                    if interval is not None and time.perf_counter() - last_show < refresh:
                        # a camera frame arrived between redraws: keep its values, but
                        # redraw on the display's own clock so frames are evenly spaced
                        continue

                last_show = time.perf_counter()
                key = display.show(shown, large=session is not None)
                if key in (QUIT_KEY, ord("q")):
                    break
                if key == ord("g") and controller.available:
                    sending = not sending
                    if not sending:
                        controller.neutral()  # don't leave the last input stuck in the game
                if session is not None:
                    if key == KEY_SPACE:
                        session.skip()
                    if session.done:
                        finish_session(session, steering, cal_path)
                        session = None
                elif key == ord("k"):
                    session = new_session(cal_cfg)
                elif key in (ord("["), ord("]")):
                    step = sens_cfg["step"] if key == ord("]") else -sens_cfg["step"]
                    steering.gain = round(min(max(steering.gain + step, sens_cfg["min"]),
                                              sens_cfg["max"]), 2)
                    save_calibration(steering.current_calibration(), cal_path)
                    display.notify(f"Steering sensitivity {steering.gain:.1f}")
                elif key == ord("c") and hands is not None and steering.calibrate():
                    save_calibration(steering.current_calibration(), cal_path)  # keeps the range
        finally:
            worker.stop()  # before the tracker closes: the thread may still be using it


if __name__ == "__main__":
    main()
