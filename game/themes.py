"""Color themes for the 3D view: sky, sun, ground and roadside scenery.

A theme is only data. The renderer reads it when it builds its one-time art
(sky, sun, mountains) and when it colors the road, so switching themes
means rebuilding that art once, not changing any drawing code.
"""
from dataclasses import dataclass
from typing import Dict, Sequence, Tuple

Color = Tuple[int, int, int]


@dataclass(frozen=True)
class Theme:
    label: str
    sky: Sequence[Tuple[float, Color]]   # gradient stops, 0 = top of the sky, 1 = horizon
    sun_top: Color                       # the sun is a vertical gradient...
    sun_bottom: Color
    sun_glow: Color                      # ...with a soft halo around it
    sun_radius: float                    # fraction of the window height
    sun_height: float                    # sun center above the horizon, fraction of the window height
    sun_stripes: bool                    # horizontal cuts through the lower half (retro look)
    fog: Color                           # far things fade to this
    mountains: Tuple[Color, Color]       # far layer, near layer
    grass: Tuple[Color, Color]           # alternating stripes
    road: Tuple[Color, Color]
    rumble: Tuple[Color, Color]
    line: Color
    scenery: Sequence[str]               # sprite kinds placed beside the road (pine, tree, bush, palm)
    foliage: Color                       # leaves / needles
    trunk: Color
    hud_accent: Color                    # highlight color of the HUD and the menu


THEMES: Dict[str, Theme] = {
    "sunset": Theme(
        label="Sunset",
        sky=((0.0, (34, 18, 66)), (0.45, (120, 40, 110)), (0.8, (232, 96, 96)), (1.0, (255, 170, 96))),
        sun_top=(255, 226, 120), sun_bottom=(255, 92, 120), sun_glow=(255, 140, 110),
        sun_radius=0.13, sun_height=0.05, sun_stripes=True,
        fog=(236, 128, 112),
        mountains=((132, 56, 120), (70, 30, 78)),
        grass=((66, 72, 52), (58, 64, 47)),
        road=((64, 60, 76), (58, 54, 70)),
        rumble=((228, 56, 80), (242, 230, 220)),
        line=(250, 232, 210),
        scenery=("palm", "palm", "palm", "bush"),
        foliage=(40, 60, 46), trunk=(70, 46, 40),
        hud_accent=(255, 120, 90),
    ),
    "day": Theme(
        label="Day",
        sky=((0.0, (58, 110, 180)), (1.0, (178, 208, 230))),
        sun_top=(255, 252, 230), sun_bottom=(255, 240, 200), sun_glow=(255, 250, 220),
        sun_radius=0.04, sun_height=0.22, sun_stripes=False,
        fog=(190, 210, 222),
        mountains=((108, 128, 156), (84, 112, 92)),
        grass=((72, 128, 56), (64, 116, 50)),
        road=((96, 96, 102), (90, 90, 96)),
        rumble=((200, 40, 40), (235, 235, 235)),
        line=(235, 235, 235),
        scenery=("pine", "pine", "tree", "bush"),
        foliage=(48, 108, 58), trunk=(84, 60, 38),
        hud_accent=(250, 210, 60),
    ),
}


def lerp_color(a: Color, b: Color, t: float) -> Color:
    """Mix two colors: t = 0 gives `a`, t = 1 gives `b`."""
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


def gradient(stops: Sequence[Tuple[float, Color]], t: float) -> Color:
    """Color at position t (0..1) of a multi-stop gradient."""
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            return lerp_color(c0, c1, (t - t0) / max(t1 - t0, 1e-9))
    return stops[-1][1]
