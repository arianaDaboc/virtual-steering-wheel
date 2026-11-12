"""Everything drawn on top of the 3D view: steering wheel, speedometer,
pedal bars, lap panel and the start menu.

Static art (the wheel, the gauge face, the track outlines) is drawn once,
at twice the size and scaled down so the edges are smooth. Each frame only
rotates the wheel and draws the needle, bars and text.
"""
import math
from typing import Any, Dict, Optional, Sequence, Tuple

import pygame

from game.menu import Menu
from game.themes import Color, Theme, lerp_color
from game.track import LapTimer, Track, fmt_time

WHITE: Color = (240, 240, 240)
GREY: Color = (170, 170, 170)
GREEN: Color = (80, 220, 110)
RED: Color = (235, 70, 60)
YELLOW: Color = (250, 210, 60)
LEVEL_COLORS: Dict[str, Color] = {"easy": GREEN, "medium": YELLOW, "hard": RED}
SS = 2  # supersampling factor for the static art


def _smooth(surf: pygame.Surface) -> pygame.Surface:
    w, h = surf.get_size()
    return pygame.transform.smoothscale(surf, (w // SS, h // SS))


def track_outline(track: Track, size: Tuple[int, int], color: Color) -> pygame.Surface:
    """The circuit seen from above, fitted into `size`, with the start marked."""
    w, h = size[0] * SS, size[1] * SS
    xs, ys = zip(*track.points)
    scale = min((w - 16) / (max(xs) - min(xs)), (h - 16) / (max(ys) - min(ys)))
    ox = (w - (max(xs) - min(xs)) * scale) / 2
    oy = (h - (max(ys) - min(ys)) * scale) / 2
    pts = [(ox + (x - min(xs)) * scale, oy + (y - min(ys)) * scale) for x, y in track.points]
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.lines(surf, color, True, pts, 3 * SS)
    pygame.draw.circle(surf, WHITE, pts[0], 4 * SS)
    return _smooth(surf)


class Hud:
    def __init__(self, cfg: Dict[str, Any], size: Tuple[int, int], theme: Theme) -> None:
        self.cfg = cfg
        self.w, self.h = size
        self.fonts = {k: pygame.font.SysFont(name, s, bold=b) for k, name, s, b in (
            ("small", "consolas", 18, False), ("mid", "consolas", 24, True),
            ("big", "consolas", 40, True), ("huge", "consolas", 64, True),
            ("gauge", "consolas", 28, True), ("label", "segoeui,arial", 30, True),
            ("title", "segoeui,arial", 54, True))}
        # images that come back every frame are kept instead of being redrawn
        self._texts: Dict[Tuple[str, str, Color], Tuple[pygame.Surface, pygame.Surface]] = {}
        self._panels: Dict[Tuple[Any, ...], pygame.Surface] = {}
        self._outlines: Dict[str, pygame.Surface] = {}
        self._shade = self._make_shade()
        self.set_theme(theme)

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.wheel = self._make_wheel(self.cfg["wheel_radius"], theme.hud_accent)
        self._wheel_turned: Dict[int, pygame.Surface] = {}  # rotated copies, by whole degrees
        self.gauge = self._make_gauge(self.cfg["gauge_radius"])

    # ---------------- one-time art ----------------
    @staticmethod
    def _make_wheel(radius: int, accent: Color) -> pygame.Surface:
        """Three-spoke sport steering wheel, straight ahead, with a marker at the top."""
        r = radius * SS
        size = 2 * r + 8 * SS
        c = size // 2
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        rim = int(r * 0.2)
        pygame.draw.circle(surf, (0, 0, 0, 90), (c + 3 * SS, c + 5 * SS), r, rim)   # shadow
        pygame.draw.circle(surf, (30, 30, 34), (c, c), r, rim)                       # rim
        for mid in (math.pi, 0.0):  # thicker, lighter grips where the hands go
            pygame.draw.arc(surf, (52, 52, 58), (c - r, c - r, 2 * r, 2 * r), mid - 0.45, mid + 0.45, rim)
        for ang in (180, 0, 270):  # left, right and bottom spokes (math angles, y up)
            a = math.radians(ang)
            ux, uy = math.cos(a), -math.sin(a)
            px, py = -uy, ux
            hw_in, hw_out, end = 0.16 * r, 0.10 * r, r * 0.84
            pts = [(c + px * hw_in, c + py * hw_in), (c + ux * end + px * hw_out, c + uy * end + py * hw_out),
                   (c + ux * end - px * hw_out, c + uy * end - py * hw_out), (c - px * hw_in, c - py * hw_in)]
            pygame.draw.polygon(surf, (70, 70, 78), pts)
            pygame.draw.polygon(surf, (120, 120, 130), pts, 2 * SS)
        pygame.draw.circle(surf, (70, 70, 80), (c, c), r, 3 * SS)                    # outer highlight
        pygame.draw.circle(surf, (18, 18, 20), (c, c), r - rim, 2 * SS)              # inner edge
        top = (c - int(0.07 * r), c - r, int(0.14 * r), rim)
        pygame.draw.rect(surf, accent, top, border_radius=2 * SS)                    # 12 o'clock marker
        pygame.draw.circle(surf, (44, 44, 50), (c, c), int(r * 0.30))               # hub
        pygame.draw.circle(surf, (110, 110, 120), (c, c), int(r * 0.30), 2 * SS)
        pygame.draw.circle(surf, accent, (c, c), int(r * 0.09))
        pygame.draw.circle(surf, (20, 20, 22), (c, c), int(r * 0.09), SS)
        return _smooth(surf)

    def _make_gauge(self, radius: int) -> pygame.Surface:
        """Speedometer face: 0..hud_max over a 270 degree arc, red at the top end."""
        r = radius * SS
        size = 2 * r + 4 * SS
        c = size // 2
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        pygame.draw.circle(surf, (10, 10, 16, 190), (c, c), r)
        pygame.draw.circle(surf, (110, 110, 120), (c, c), r, 2 * SS)
        top = self.cfg_max_kmh
        font = pygame.font.SysFont("consolas", 13 * SS, bold=True)
        for v in range(0, top + 1, 10):
            a = self._gauge_angle(v)
            major = v % 40 == 0
            r0 = r * (0.78 if major else 0.85)
            col = RED if v >= top * 0.8 else (WHITE if major else GREY)
            pygame.draw.line(surf, col, (c + r0 * math.cos(a), c - r0 * math.sin(a)),
                             (c + r * 0.93 * math.cos(a), c - r * 0.93 * math.sin(a)), (3 if major else 2) * SS)
            if major:
                img = font.render(str(v), True, col)
                lx, ly = c + r * 0.64 * math.cos(a), c - r * 0.64 * math.sin(a)
                surf.blit(img, img.get_rect(center=(lx, ly)))
        return _smooth(surf)

    @property
    def cfg_max_kmh(self) -> int:
        return int(self.cfg["max_kmh"])

    def _gauge_angle(self, kmh: float) -> float:
        """Math angle (radians, y up) of a speed on the dial: 225 deg at 0, -45 deg at the top."""
        u = max(0.0, min(1.0, kmh / self.cfg_max_kmh))
        return math.radians(225 - 270 * u)

    def _make_shade(self) -> pygame.Surface:
        """Dark veil over the 3D view behind the menu, so the text stays readable."""
        surf = pygame.Surface((self.w, self.h))
        surf.fill((8, 6, 18))
        surf.set_alpha(150)  # one alpha for the whole image: cheap to draw
        return surf

    # ---------------- helpers ----------------
    def text(self, screen: pygame.Surface, text: str, pos: Tuple[float, float], font: str = "small",
             color: Color = WHITE, anchor: str = "topleft") -> None:
        key = (text, font, color)
        pair = self._texts.get(key)
        if pair is None:
            if len(self._texts) > 400:  # the lap clock makes a new text every frame
                self._texts.clear()
            pair = self._texts[key] = (self.fonts[font].render(text, True, color),
                                       self.fonts[font].render(text, True, (0, 0, 0)))
        img, shadow = pair
        rect = img.get_rect(**{anchor: (int(pos[0]), int(pos[1]))})
        screen.blit(shadow, rect.move(2, 2))
        screen.blit(img, rect)

    def panel(self, screen: pygame.Surface, rect: Tuple[int, int, int, int], alpha: int = 130,
              border: Optional[Color] = None) -> None:
        key = (rect[2], rect[3], alpha, border)
        surf = self._panels.get(key)
        if surf is None:
            surf = pygame.Surface(rect[2:], pygame.SRCALPHA)
            pygame.draw.rect(surf, (8, 8, 14, alpha), surf.get_rect(), border_radius=12)
            if border:
                pygame.draw.rect(surf, border, surf.get_rect(), 3, border_radius=12)
            self._panels[key] = surf
        screen.blit(surf, rect[:2])

    # ---------------- driving HUD ----------------
    def wheel_center(self) -> Tuple[int, int]:
        r = self.cfg["wheel_radius"]
        return self.w // 2, self.h - r - 14

    def draw_controls(self, screen: pygame.Surface, steer: float, throttle: float, brake: float) -> None:
        """Steering wheel at the bottom center, brake bar to its left, gas to its right."""
        cx, cy = self.wheel_center()
        deg = round(-steer * self.cfg["wheel_turn_deg"])
        img = self._wheel_turned.get(deg)
        if img is None:
            img = self._wheel_turned[deg] = pygame.transform.rotozoom(self.wheel, deg, 1.0)
        screen.blit(img, img.get_rect(center=(cx, cy)))
        r, ph = self.cfg["wheel_radius"], self.cfg["pedal_height"]
        bottom = self.h - 22
        for x, value, color, label in ((cx - r - 46, brake, RED, "BRK"), (cx + r + 26, throttle, GREEN, "GAS")):
            pygame.draw.rect(screen, (0, 0, 0), (x - 2, bottom - ph - 2, 24, ph + 4), border_radius=6)
            fill = int(ph * max(0.0, min(1.0, value)))
            if fill:
                pygame.draw.rect(screen, color, (x, bottom - fill, 20, fill), border_radius=4)
            pygame.draw.rect(screen, GREY, (x - 2, bottom - ph - 2, 24, ph + 4), 1, border_radius=6)
            self.text(screen, label, (x + 10, bottom - ph - 8), color=GREY, anchor="midbottom")

    def draw_gauge(self, screen: pygame.Surface, kmh: float) -> None:
        r = self.cfg["gauge_radius"]
        cx, cy = self.w - r - 22, self.h - r - 18
        screen.blit(self.gauge, self.gauge.get_rect(center=(cx, cy)))
        a = self._gauge_angle(kmh)
        tip = (cx + r * 0.86 * math.cos(a), cy - r * 0.86 * math.sin(a))
        side = (math.cos(a + math.pi / 2) * 4, -math.sin(a + math.pi / 2) * 4)
        tail = (cx - r * 0.15 * math.cos(a), cy + r * 0.15 * math.sin(a))
        pygame.draw.polygon(screen, self.theme.hud_accent, [(tail[0] + side[0], tail[1] + side[1]), tip,
                                                            (tail[0] - side[0], tail[1] - side[1])])
        pygame.draw.circle(screen, (30, 30, 34), (cx, cy), 9)
        pygame.draw.circle(screen, self.theme.hud_accent, (cx, cy), 9, 2)
        self.text(screen, f"{kmh:.0f}", (cx, cy + r * 0.48), "gauge", anchor="center")
        self.text(screen, "km/h", (cx, cy + r * 0.78), color=GREY, anchor="center")

    def draw_lap_panel(self, screen: pygame.Surface, label: str, timer: LapTimer, now: float,
                       fps: float) -> None:
        accent = self.theme.hud_accent
        self.panel(screen, (12, 12, 260, 160))
        self.text(screen, f"{label.upper()}  ·  LAP {timer.laps + 1}", (24, 20), "mid", accent)
        self.text(screen, fmt_time(timer.current(now)), (24, 50), "big")
        self.text(screen, f"LAST {fmt_time(timer.last)}", (24, 104), color=WHITE if timer.last_clean else RED)
        self.text(screen, f"BEST {fmt_time(timer.best)}", (24, 130), color=GREEN)
        self.text(screen, f"{fps:.0f} FPS", (262, 130), color=GREY, anchor="topright")

    # ---------------- start menu ----------------
    def draw_menu(self, screen: pygame.Surface, menu: Menu, tracks: Dict[str, Track],
                  labels: Dict[str, Tuple[str, str]], best: Dict[str, Optional[float]]) -> None:
        """Title, one card per track, the theme and how to choose."""
        accent = self.theme.hud_accent
        screen.blit(self._shade, (0, 0))
        self.text(screen, "VIRTUAL STEERING WHEEL", (self.w // 2, 28), "title", WHITE, "midtop")
        self.text(screen, "Choose a track", (self.w // 2, 100), "mid", accent, "midtop")
        card_w, card_h, gap = 300, 250, 36
        x0 = (self.w - (3 * card_w + 2 * gap)) // 2
        y0 = 150
        for i, name in enumerate(menu.options):
            chosen = i == menu.index
            x = x0 + i * (card_w + gap)
            y = y0 - (8 if chosen else 0)
            color = LEVEL_COLORS.get(name, WHITE)
            self.panel(screen, (x, y, card_w, card_h), 200 if chosen else 140,
                       accent if chosen else (80, 80, 92))
            label, blurb = labels[name]
            self.text(screen, label.upper(), (x + card_w // 2, y + 12), "label",
                      color if chosen else lerp_color(color, GREY, 0.5), "midtop")
            outline = self._outline(name, tracks[name], color, dim=not chosen)
            screen.blit(outline, outline.get_rect(midtop=(x + card_w // 2, y + 56)))
            self.text(screen, blurb, (x + card_w // 2, y + 178), color=GREY, anchor="midtop")
            info = f"{tracks[name].length / 1000:.1f} km   BEST {fmt_time(best.get(name))}"
            self.text(screen, info, (x + card_w // 2, y + 204), color=WHITE, anchor="midtop")
            if chosen and menu.progress > 0:  # fist held: the bar fills, then the race starts
                pygame.draw.rect(screen, accent, (x + 14, y + card_h - 14, int((card_w - 28) * menu.progress), 6),
                                 border_radius=3)
        self.text(screen, f"<   THEME: {self.theme.label.upper()}   >     (T)",
                  (self.w // 2, y0 + card_h + 20), "mid", WHITE, "midtop")
        self.text(screen, "Turn your hands to choose   ·   hold a fist to start",
                  (self.w // 2, y0 + card_h + 60), color=accent, anchor="midtop")
        self.text(screen, "Keyboard: Left/Right choose · Enter start · T theme · Esc quit",
                  (self.w // 2, y0 + card_h + 84), color=GREY, anchor="midtop")

    def _outline(self, name: str, track: Track, color: Color, dim: bool) -> pygame.Surface:
        key = f"{name} dim" if dim else name
        if key not in self._outlines:
            img = track_outline(track, (230, 116), color)
            if dim:
                img.set_alpha(120)
            self._outlines[key] = img
        return self._outlines[key]

    def draw_hints(self, screen: pygame.Surface, hints: Sequence[str], center_x: int) -> None:
        """One line of key help, centered between the lap panel and the camera preview."""
        self.text(screen, "  ".join(hints), (center_x, 8), color=GREY, anchor="midtop")
