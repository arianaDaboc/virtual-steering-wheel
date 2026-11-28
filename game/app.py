"""The game window: start menu, physics, renderer and HUD, behind the Controller interface.

RacingGame is both a Controller (it receives the same steer/throttle/brake
values a real game gets from the virtual gamepad) and the Display (the
camera view is shown inside the game window).

It has two states. In the menu the hands choose a track (turn) and start
the race (hold a fist) while the camera drives slowly along the selected
track in the background. In the race the inputs drive the car.
"""
import os
import time
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from controller import Controller  # noqa: E402
from display import QUIT_KEY  # noqa: E402
from game.assist import apply_corner_assist, corner_speed_limit, straighten  # noqa: E402
from game.hud import RED, YELLOW, Hud  # noqa: E402
from game.menu import Menu  # noqa: E402
from game.pacing import FrameGovernor  # noqa: E402
from game.physics import CarParams, CarState, is_stuck, recover, step  # noqa: E402
from game.render import Renderer  # noqa: E402
from game.themes import THEMES  # noqa: E402
from game.track import LAYOUTS, LapTimer, Track, build_track  # noqa: E402

KEY_SPACE = 32


class RacingGame(Controller):
    """3D test track driven by the steering wheel."""

    name = "GAME"

    def __init__(self, cfg: Dict[str, Any]) -> None:
        pygame.init()
        self.cfg = cfg
        self.size = (cfg["width"], cfg["height"])
        self.screen, self.vsync = self._open_window(cfg["vsync"])
        pygame.display.set_caption(cfg["window_title"])
        # with vsync, flip() waits for the monitor, so the main loop must not
        # wait as well (0); without it, the loop paces the redraws itself
        self.refresh_interval = 0.0 if self.vsync else 1.0 / cfg["fps"]
        self.governor = FrameGovernor(cfg["performance"])
        self.fps = 0.0
        self._preview: Optional[Tuple[np.ndarray, bool, pygame.Surface]] = None  # (frame, large, image)

        self.tracks: Dict[str, Track] = {name: build_track(cfg, name) for name in LAYOUTS}
        self.labels = {name: (t["label"], t["blurb"]) for name, t in cfg["tracks"].items()}
        self.best: Dict[str, Optional[float]] = {name: None for name in LAYOUTS}
        self.theme_names = list(THEMES)
        self.theme_index = self.theme_names.index(cfg["theme"])
        theme = THEMES[cfg["theme"]]
        self.track_name = cfg["default_track"]
        self.track = self.tracks[self.track_name]
        self.params = CarParams.from_config(cfg["car"])
        self.renderer = Renderer(cfg["view"], self.track, self.size, theme)
        self.hud = Hud({**cfg["hud"], "max_kmh": cfg["hud_max_kmh"]}, self.size, theme)
        self.menu = Menu(list(LAYOUTS), self.track_name, cfg["menu"])

        self.state = "menu"
        self.inputs = (0.0, 0.0, 0.0)
        self.applied = (0.0, 0.0, 0.0)
        self.steer = 0.0
        self._t_last = time.perf_counter()
        self.reset()

    def _open_window(self, want_vsync: bool) -> Tuple[pygame.Surface, bool]:
        """Open the window, with vsync if the system supports it.

        vsync needs a hardware renderer (the SCALED flag). If it is refused,
        or flip() returns without waiting (some drivers ignore the request),
        the game falls back to its own timer.
        """
        if want_vsync:
            try:
                screen = pygame.display.set_mode(self.size, pygame.SCALED, vsync=1)
                t0 = time.perf_counter()
                for _ in range(4):
                    pygame.display.flip()
                if (time.perf_counter() - t0) / 4 > 0.004:  # really waited for the monitor
                    return screen, True
            except pygame.error:
                pass
        return pygame.display.set_mode(self.size), False

    def reset(self) -> None:
        """Back to the grid: car on the start line, lap times cleared."""
        self.car = CarState()
        self.cam_psi = self.cam_side = 0.0
        self.timer = LapTimer(len(self.track.segments))
        self.stuck_time = 0.0
        self.message: Optional[Tuple[str, float]] = None  # (text, expires at)

    def start_race(self, name: str) -> None:
        self.track_name, self.track = name, self.tracks[name]
        self.renderer.set_track(self.track)
        self.renderer.car_yaw = 0.0
        self.reset()
        self.state = "race"

    def open_menu(self) -> None:
        self._keep_best()
        self.state = "menu"
        self.menu.reset()
        self.car = CarState()  # the menu background drives along from the start line
        self.cam_psi = self.cam_side = 0.0

    def _keep_best(self) -> None:
        best = self.timer.best
        if best is not None and (self.best[self.track_name] is None or best < self.best[self.track_name]):
            self.best[self.track_name] = best

    def next_theme(self) -> None:
        self.theme_index = (self.theme_index + 1) % len(self.theme_names)
        theme = THEMES[self.theme_names[self.theme_index]]
        self.renderer.set_theme(theme)
        self.hud.set_theme(theme)
        if self.state == "race":
            self.message = (f"THEME: {theme.label.upper()}", time.perf_counter() + 1.5)

    # ---- Controller interface ----
    def send(self, steer: float, throttle: float, brake: float) -> None:
        self.inputs = (steer, throttle, brake)

    def notify(self, text: str) -> None:
        self.message = (text, time.perf_counter() + 2.0)

    def close(self) -> None:
        self.neutral()
        pygame.quit()  # safe to call more than once

    # ---- Display interface ----
    def show(self, frame: np.ndarray, large: bool = False) -> int:
        """Advance to now, draw everything, return the pressed key."""
        now = time.perf_counter()
        key = self._handle_events(large)
        # cap dt so a slow frame (or dragging the window) can't teleport the car
        frame_time = now - self._t_last
        dt = min(frame_time, self.cfg["max_dt"])
        if frame_time > 0:
            self.fps += 0.05 * (1.0 / frame_time - self.fps)  # smoothed for display
        self._t_last = now
        # the camera gives a new steering value 30 times a second; easing toward it
        # turns those steps into a smooth turn of the view and the wheel
        target = self.inputs[0]
        self.steer += (target - self.steer) * min(dt / self.cfg["input_smoothing"], 1.0)
        if self.state == "race":
            self.update(dt, now)
        else:
            self._update_menu(dt, large)
        self.renderer.draw(self.screen, self.car, self.cam_psi, self.cam_side,
                           self.applied[0] if self.state == "race" else 0.0, self.applied[2] > 0.1, dt)
        if large:
            self._draw_camera_large(frame)
        elif self.state == "race":
            self._draw_race_hud(frame, now)
        else:
            self._draw_menu(frame)
        self._keep_smooth(time.perf_counter() - now, frame_time)
        pygame.display.flip()
        return key

    def _keep_smooth(self, work_time: float, frame_time: float) -> None:
        """Adapt to the computer: less far scenery if drawing is slow, no vsync if it stalls."""
        gov = self.governor
        gov.update(work_time, frame_time)
        self.renderer.scenery_segments = gov.scenery_segments
        if self.vsync and gov.vsync_stalled():
            # waiting for the monitor costs more than it gives here: use our own timer
            self.vsync = False
            self.screen = pygame.display.set_mode(self.size)
            self.refresh_interval = 1.0 / self.cfg["fps"]

    def _update_menu(self, dt: float, calibrating: bool) -> None:
        """Slow drive along the selected track behind the menu; the hands choose."""
        name = self.menu.selected
        if name != self.track_name:
            self.track_name, self.track = name, self.tracks[name]
            self.renderer.set_track(self.track)
            self.car = CarState()
        self.car.s = (self.car.s + self.cfg["menu"]["attract_speed"] * dt) % self.track.length
        self.applied = (self.steer, 0.0, 0.0)
        if not calibrating and self.menu.update(self.steer, self.inputs[2], dt):
            self.start_race(name)

    def update(self, dt: float, now: float) -> None:
        """Physics, chase camera, lap timing and spin recovery for one frame."""
        car, cfg = self.car, self.cfg
        _, throttle, brake = self.inputs
        # this car needs more steering than a gamepad stick gives for the same
        # hand angle: without the boost a normal corner took about 28 degrees
        # of hand rotation, which felt like the car would not turn
        steer = max(-1.0, min(1.0, self.steer * cfg["steer_boost"]))
        hands = steer  # the wheel on screen shows the hands, not the assist
        if cfg["straighten"]["enabled"]:
            psi_rate = car.r - self.track.curvature(car.s) * car.vx
            steer = straighten(steer, car.psi, psi_rate, cfg["straighten"])
        assist = cfg["corner_assist"]
        if assist["enabled"]:
            limit = corner_speed_limit(self.track, car.s, assist)
            throttle, brake = apply_corner_assist(throttle, brake, car.vx, limit, assist)
        self.applied = (hands, throttle, brake)  # for the HUD; pedals include the corner assist
        step(car, self.params, self.track, steer, throttle, brake, dt)
        # the camera follows the road and copies only part of the car's turn
        # and sideways position, late. So when the hands steer, the car turns
        # and moves across the screen instead of the whole road swinging.
        view = cfg["view"]
        self.cam_psi += (view["camera_yaw_follow"] * car.psi - self.cam_psi) * min(
            dt / view["camera_yaw_lag"], 1.0)
        self.cam_side += (view["camera_side_follow"] * car.d - self.cam_side) * min(
            dt / view["camera_side_lag"], 1.0)
        reach = view["camera_side_max"]  # far off the road the car must still be on screen
        self.cam_side = max(car.d - reach, min(car.d + reach, self.cam_side))
        on_road = not car.on_grass
        self.timer.update(self.track.index(car.s), now, on_road, car.vx > 0.5)
        if car.hit_barrier:
            self.message = ("BARRIER!", now + 1.0)
        # spun out and stopped: count, then put the car back on the road
        self.stuck_time = self.stuck_time + dt if is_stuck(
            car, cfg["stuck_angle_deg"]) else 0.0
        if self.stuck_time > cfg["stuck_seconds"]:
            recover(car, self.track)
            self.cam_psi = 0.0  # cam_side slides over on its own
            self.stuck_time = 0.0
            self.message = ("RECOVERED", now + 1.5)

    def _handle_events(self, calibrating: bool) -> int:
        """Game keys are handled here; the others go back to the main loop."""
        key = -1
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return QUIT_KEY
            if ev.type != pygame.KEYDOWN:
                continue
            if ev.key == pygame.K_ESCAPE:
                if self.state == "menu" or calibrating:
                    return QUIT_KEY
                self.open_menu()  # in the race, Esc goes back to the menu
            elif ev.key == pygame.K_F11:
                pygame.display.toggle_fullscreen()
            elif ev.key == pygame.K_t:
                self.next_theme()
            elif self.state == "menu" and not calibrating and ev.key in (pygame.K_LEFT, pygame.K_RIGHT):
                self.menu.move(1 if ev.key == pygame.K_RIGHT else -1)
            elif self.state == "menu" and not calibrating and ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.start_race(self.menu.selected)
            elif self.state == "race" and ev.key == pygame.K_r:
                self._keep_best()
                self.reset()
            elif ev.key == pygame.K_SPACE:
                key = KEY_SPACE
            elif ev.unicode:
                key = ord(ev.unicode.lower())
        return key

    # ---- drawing ----
    def _camera_image(self, frame: np.ndarray, width: int, large: bool) -> pygame.Surface:
        """Camera frame as a pygame image, converted only when a new frame arrives.

        The game redraws ~60 times a second but the camera delivers ~30 or
        fewer frames, so converting every redraw would be wasted work.
        """
        if (self._preview is None or self._preview[0] is not frame or self._preview[1] != large
                or self._preview[2].get_width() != width):
            h, w = frame.shape[:2]
            size = (width, int(h * width / w))
            rgb = cv2.cvtColor(cv2.resize(frame, size), cv2.COLOR_BGR2RGB)
            self._preview = (frame, large, pygame.image.frombuffer(rgb.tobytes(), size, "RGB"))
        return self._preview[2]

    def _draw_camera_large(self, frame: np.ndarray) -> None:
        """Calibrating: the camera must be big enough to read its instructions."""
        w, h = self.size
        cam = self._camera_image(frame, int(w * 0.6), True)
        r = cam.get_rect(center=(w // 2, h // 2))
        pygame.draw.rect(self.screen, (0, 0, 0), r.inflate(8, 8))
        self.screen.blit(cam, r)

    def _draw_preview(self, frame: np.ndarray, bottom: bool = False) -> None:
        """Camera view in the top-right corner (bottom-right in the menu, below the cards)."""
        w, h = self.size
        width = int(self.cfg["preview_width"] * (0.8 if bottom else 1.0))
        cam = self._camera_image(frame, width, False)
        pos = (w - cam.get_width() - 12, h - cam.get_height() - 12 if bottom else 12)
        pygame.draw.rect(self.screen, self.hud.theme.hud_accent, cam.get_rect(topleft=pos).inflate(6, 6),
                         border_radius=4)
        self.screen.blit(cam, pos)

    def _draw_menu(self, frame: np.ndarray) -> None:
        self.hud.draw_menu(self.screen, self.menu, self.tracks, self.labels, self.best)
        self._draw_preview(frame, bottom=True)
        self.hud.draw_controls(self.screen, self.steer, 0.0, self.inputs[2])

    def _draw_race_hud(self, frame: np.ndarray, now: float) -> None:
        w, h = self.size
        hud = self.hud
        self._draw_preview(frame)
        label = self.labels[self.track_name][0]
        hud.draw_lap_panel(self.screen, label, self.timer, now, self.fps)
        size = self.cfg["view"]["minimap_size"]
        self.renderer.draw_minimap(self.screen, self.car, (12, h - size - 12))
        steer, throttle, brake = self.applied  # includes the corner assist
        hud.draw_controls(self.screen, steer, throttle, brake)
        hud.draw_gauge(self.screen, self.car.vx * 3.6)
        if self.car.on_grass:
            hud.text(self.screen, "OFF TRACK", (w // 2, 90), "big", RED, "center")
        if self.message and now < self.message[1]:
            hud.text(self.screen, self.message[0], (w // 2, 140), "big", YELLOW, "center")
        preview_left = w - self.cfg["preview_width"] - 18
        hud.draw_hints(self.screen, ("[ ] sensitivity", "T theme", "R restart", "Esc menu", "F11"),
                       (272 + preview_left) // 2)
