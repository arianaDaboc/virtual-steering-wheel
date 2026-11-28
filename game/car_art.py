"""Pictures of the player's car, seen from the chase camera at any angle.

The car is a small 3D model made of boxes (body, cabin, wheels). For each
angle it is turned, projected with the same camera as the road and its
visible faces are filled, so a turned car shows its real side in the right
perspective. The pictures are made once at startup; the game only copies
them.
"""
import math
from typing import List, Sequence, Tuple

import pygame

Color = Tuple[int, int, int]
Point3 = Tuple[float, float, float]   # x right, y up, z forward; the rear bumper is at z = 0
BODY: Color = (204, 30, 38)
GLASS: Color = (26, 34, 50)
TYRE: Color = (20, 20, 22)
TRIM: Color = (36, 36, 42)
TAIL: Color = (140, 0, 0)
TAIL_ON: Color = (255, 60, 46)
PLATE: Color = (236, 226, 120)
LENGTH, HALF_WIDTH = 4.3, 0.9         # m
SS = 2                                # drawn at twice the size, then scaled down: smooth edges

# faces of a box whose corners are listed bottom (rear-left, rear-right,
# front-right, front-left) then top in the same order; each face is wound
# so that it reads counter-clockwise from outside
FACES = {"rear": (0, 1, 5, 4), "front": (2, 3, 7, 6), "left": (3, 0, 4, 7),
         "right": (1, 2, 6, 5), "top": (4, 5, 6, 7)}
# how bright each face is: light comes from above and behind
LIGHT = {"rear": 1.0, "front": 0.6, "left": 0.62, "right": 0.62, "top": 1.16}


def box(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
        top_inset: Tuple[float, float, float] = (0.0, 0.0, 0.0)) -> List[Point3]:
    """Eight corners of a box; `top_inset` (side, rear, front) makes the top smaller."""
    side, rear, front = top_inset
    return [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1),
            (x0 + side, y1, z0 + rear), (x1 - side, y1, z0 + rear),
            (x1 - side, y1, z1 - front), (x0 + side, y1, z1 - front)]


def shade(color: Color, k: float) -> Color:
    return (min(255, int(color[0] * k)), min(255, int(color[1] * k)), min(255, int(color[2] * k)))


class CarPainter:
    """Draws the car for one camera (focal length px, distance and height m)."""

    def __init__(self, focal: float, back: float, cam_height: float) -> None:
        self.f, self.back, self.cam_h = focal * SS, back, cam_height

    def _project(self, p: Point3, yaw: float) -> Tuple[float, float]:
        """Screen position (px, relative to the horizon straight ahead) of a car point."""
        x, y, z = p
        zc = LENGTH / 2  # the car turns around its middle
        c, s = math.cos(yaw), math.sin(yaw)
        xr = x * c + (z - zc) * s
        zr = -x * s + (z - zc) * c + zc
        depth = self.back + zr
        return xr * self.f / depth, -(y - self.cam_h) * self.f / depth

    def paint(self, yaw: float, braking: bool) -> Tuple[pygame.Surface, Tuple[int, int]]:
        """Picture of the car turned `yaw` radians (+ = nose to the right).

        Returns the image and the pixel in it that belongs on the road
        under the middle of the rear bumper of a straight car.
        """
        quads: List[Tuple[Color, List[Tuple[float, float]]]] = []

        def solid(corners: Sequence[Point3], color: Color, windows: Sequence[str] = ()) -> None:
            """Fill the faces of a box that look toward the camera; `windows` get a glass pane."""
            pts = [self._project(p, yaw) for p in corners]
            for name, idx in FACES.items():
                poly = [pts[i] for i in idx]
                area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1]))
                if area >= 0:
                    continue  # this face looks away
                quads.append((shade(color, LIGHT[name]), poly))
                if name in windows:  # a pane a little smaller than the face: the rest is the frame
                    face = [corners[i] for i in idx]
                    mid = [sum(p[k] for p in face) / 4 for k in range(3)]
                    pane = [tuple(mid[k] + (p[k] - mid[k]) * 0.84 for k in range(3)) for p in face]
                    quads.append((GLASS, [self._project(p, yaw) for p in pane]))  # type: ignore[arg-type]

        def on_rear(x0: float, x1: float, y0: float, y1: float, color: Color) -> None:
            """A flat detail on the rear face (lights, plate): seen only from behind."""
            poly = [self._project(p, yaw) for p in ((x0, y0, -0.01), (x1, y0, -0.01), (x1, y1, -0.01), (x0, y1, -0.01))]
            if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1])) < 0:
                quads.append((color, poly))

        w = HALF_WIDTH
        wheels_z = (0.9, 3.3)                        # axle positions
        for zc in wheels_z:                          # tyres first: the body is drawn over their tops
            for x0 in (-w, w - 0.26):
                solid(box(x0, x0 + 0.26, 0.0, 0.64, zc - 0.32, zc + 0.32), TYRE)
        solid(box(-w, w, 0.28, 0.42, 0.0, LENGTH), TRIM)                           # dark sill and bumper
        solid(box(-w, w, 0.42, 0.86, 0.0, LENGTH, (0.04, 0.0, 0.25)), BODY)        # body
        solid(box(-w + 0.08, w - 0.08, 0.86, 1.26, 0.45, 2.85, (0.14, 0.45, 0.75)), BODY,
              windows=("rear", "front", "left", "right"))                         # cabin with windows
        solid(box(-w + 0.02, w - 0.02, 0.86, 0.93, -0.04, 0.30), shade(BODY, 0.8))  # small rear spoiler
        on_rear(-w + 0.06, -w + 0.52, 0.60, 0.76, TAIL_ON if braking else TAIL)    # tail lights
        on_rear(w - 0.52, w - 0.06, 0.60, 0.76, TAIL_ON if braking else TAIL)
        on_rear(-0.26, 0.26, 0.46, 0.60, PLATE)
        on_rear(-w + 0.02, w - 0.02, 0.78, 0.82, shade(BODY, 0.7))                 # crease under the boot lid

        # a car that turns right shows its right flank to a camera behind it; its wheels are round
        side = w + 0.01 if yaw > 0 else -w - 0.01
        if abs(yaw) > 0.03:
            for zc in wheels_z:
                for radius, color in ((0.33, TYRE), (0.17, (120, 120, 128)), (0.06, TRIM)):
                    quads.append((color, [self._project(
                        (side, 0.32 + radius * math.sin(t * math.pi / 9), zc + radius * math.cos(t * math.pi / 9)),
                        yaw) for t in range(18)]))

        xs = [x for _, poly in quads for x, _ in poly]
        ys = [y for _, poly in quads for _, y in poly]
        ground = self.cam_h * self.f / self.back      # y of the road under the rear bumper
        pad = 16 * SS
        left, top = min(xs) - pad, min(ys) - pad
        width, height = int(max(xs) - left + pad), int(max(max(ys), ground) - top + pad)
        surf = pygame.Surface((width, height), pygame.SRCALPHA)
        shadow = [self._project(p, yaw) for p in box(-w - 0.1, w + 0.1, 0.0, 0.0, -0.15, LENGTH + 0.1)[:4]]
        pygame.draw.polygon(surf, (0, 0, 0, 80), [(x - left, y - top) for x, y in shadow])
        if braking:  # soft glow around the lit lamps
            for x0 in (-w + 0.29, w - 0.29):
                gx, gy = self._project((x0, 0.68, -0.01), yaw)
                glow = pygame.Surface((70 * SS, 44 * SS), pygame.SRCALPHA)
                pygame.draw.ellipse(glow, (255, 70, 50, 60), glow.get_rect())
                surf.blit(glow, glow.get_rect(center=(gx - left, gy - top)))
        for color, poly in quads:
            pygame.draw.polygon(surf, color, [(x - left, y - top) for x, y in poly])
        small = pygame.transform.smoothscale(surf, (width // SS, height // SS))
        return small, (int(-left / SS), int((ground - top) / SS))
