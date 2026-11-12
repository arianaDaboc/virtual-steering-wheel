"""The game window itself, run without a screen (SDL dummy video driver)."""
import os
from pathlib import Path

import numpy as np
import pytest
import yaml

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
pygame = pytest.importorskip("pygame")

from game.app import RacingGame  # noqa: E402
from game.themes import THEMES, gradient  # noqa: E402

CFG = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text())["game"]
FRAME = np.zeros((480, 640, 3), np.uint8)


@pytest.fixture
def game():
    g = RacingGame(CFG)
    yield g
    g.close()


def press(key):
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, unicode=""))


def test_gradient_hits_its_stops():
    stops = THEMES["sunset"].sky
    assert gradient(stops, 0.0) == stops[0][1]
    assert gradient(stops, 1.0) == stops[-1][1]


def test_opens_in_the_menu_and_enter_starts_the_race(game):
    game.show(FRAME)
    assert game.state == "menu"
    press(pygame.K_RIGHT)
    press(pygame.K_RETURN)
    game.show(FRAME)
    assert game.state == "race" and game.track_name == "hard"


def test_escape_goes_back_to_the_menu_and_quits_from_there(game):
    game.start_race("easy")
    press(pygame.K_ESCAPE)
    assert game.show(FRAME) != -2 and game.state == "menu"
    press(pygame.K_ESCAPE)
    assert game.show(FRAME) == -2  # QUIT_KEY


def test_every_theme_draws(game):
    game.start_race("medium")
    for _ in THEMES:
        press(pygame.K_t)
        game.send(0.3, 0.6, 0.0)
        game.show(FRAME)
    assert game.theme_names[game.theme_index] == CFG["theme"]  # went all the way round


def test_best_lap_is_kept_per_track(game):
    game.start_race("easy")
    game.timer.best = 75.0
    game.open_menu()
    assert game.best == {"easy": 75.0, "medium": None, "hard": None}


def test_stalling_vsync_is_switched_off_while_running(game):
    game.vsync, game.refresh_interval = True, 0.0     # pretend the window opened with vsync
    for _ in range(200):
        game.governor.update(0.005, 0.033)             # 30 FPS with only 5 ms of work
    game.show(FRAME)
    assert not game.vsync and game.refresh_interval == pytest.approx(1 / CFG["fps"])
    game.show(FRAME)                                   # and it keeps drawing in the new window


def test_a_palm_keeps_its_shape_when_it_moves_on_screen(game):
    """A palm's lean used to depend on its screen position, so palms wobbled while driving."""
    r = game.renderer
    r._plants.clear()
    for x in (500.0, 501.0, 502.0, 640.0):   # the same palm, seen at different screen positions
        r._draw_plant(game.screen, "palm", x, 400.0, 6.0, 0, offset=12.3)
    assert len(r._plants) == 1               # one image: same size, same lean every time
