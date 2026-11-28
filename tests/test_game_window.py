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


def road_x_at(renderer, cam_s, z=40.0):
    """Sideways position (m, camera space) of the road center `z` meters ahead."""
    cx, f = renderer.w / 2, renderer.focal
    for _, p1, p2, *_ in renderer._project(cam_s, 0.0, 1.4, 0.0):
        if p1[3] <= z < p2[3]:
            a, b = (p1[0] - cx) * p1[3] / f, (p2[0] - cx) * p2[3] / f
            return a + (b - a) * (z - p1[3]) / (p2[3] - p1[3])


def test_road_does_not_jump_when_the_camera_enters_a_new_segment(game):
    """In a corner the road used to snap sideways at every segment edge (about 7 times a second)."""
    track, r = game.track, game.renderer
    i = max(range(len(track.segments)), key=lambda k: abs(track.segments[k].curve))  # tightest corner
    edge = i * track.segment_length
    before, after = road_x_at(r, edge - 0.01), road_x_at(r, edge + 0.01)
    assert abs(after - before) < 0.02    # 2 cm for 2 cm of driving, not a 2 m snap


def test_steering_moves_the_car_on_screen_not_the_whole_road(game):
    game.start_race("easy")
    game.car.vx = 20.0
    drawn = []
    real = game.renderer._draw_car
    game.renderer._draw_car = lambda *a: (drawn.append(a[5]), real(*a))[1]   # a[5] = car center x
    for _ in range(40):
        game.send(0.6, 0.6, 0.0)
        game._t_last -= 1 / 60          # pretend a frame passed
        game.show(FRAME)
    assert drawn[-1] > drawn[0] + 20    # the car moved right on the screen
    assert abs(game.cam_psi) < abs(game.car.psi)   # the camera turned less than the car


def test_car_stays_on_screen_far_off_the_road(game):
    game.start_race("easy")
    game.car.d = 25.0
    for _ in range(120):
        game._t_last -= 1 / 60
        game.show(FRAME)
    assert abs(game.car.d - game.cam_side) <= CFG["view"]["camera_side_max"] + 1e-6


def test_car_pictures_exist_for_every_angle_and_sit_on_their_anchor(game):
    sprites = game.renderer.car_sprites
    assert len(sprites) == 2 * CFG["view"]["car_yaw_buckets"]      # each angle, brakes off and on
    for image, (ax, ay) in sprites.values():
        assert 0 < ax < image.get_width() and 0 < ay <= image.get_height()
    n = CFG["view"]["car_yaw_buckets"]
    straight, turned = sprites[(n // 2, False)][0], sprites[(n - 1, False)][0]
    assert turned.get_width() > straight.get_width()               # a turned car shows its side


def test_after_a_nudge_the_car_lines_up_with_the_road_again(game):
    """A short hand movement must not leave the car drifting sideways for ever."""
    game.start_race("easy")
    game.car.vx = 25.0
    t = 0.0
    for k in range(240):
        hands = 0.3 if k < 24 else 0.0      # 0.4 s of steering, then hands back to the center
        game.inputs, game.steer = (hands, 0.0, 0.0), hands
        game.update(1 / 60, t)
        t += 1 / 60
    assert abs(game.car.psi) < 0.02 and abs(game.car.vy) < 0.1


def test_the_car_on_screen_turns_with_the_hands():
    from game.render import car_view_yaw
    view = CFG["view"]
    assert car_view_yaw(0.0, 0.0, 0.0, view) == 0.0
    right, left = car_view_yaw(0.5, 0.0, 0.0, view), car_view_yaw(-0.5, 0.0, 0.0, view)
    assert right > 0.2 and left == pytest.approx(-right)       # same amount to both sides
    assert car_view_yaw(0.1, 0.0, 0.0, view) > 0.08             # a small movement is still visible
    assert car_view_yaw(1.0, 0.0, 0.0, view) > right            # more hands = more turn
    # a small wobble of the real car against the road must not turn it the wrong way
    assert car_view_yaw(0.3, -0.05, 0.0, view) > 0.15
    # but a spin is shown
    assert car_view_yaw(0.0, 1.2, 0.0, view) > 1.0


def test_in_a_long_corner_the_car_stays_turned_while_the_hands_are_turned(game):
    game.start_race("easy")
    game.car.vx = 22.0
    for _ in range(90):
        game.send(0.15, 0.0, 0.0)
        game._t_last -= 1 / 60
        game.show(FRAME)
    assert game.renderer.car_yaw > 0.15
    for _ in range(60):
        game.send(0.0, 0.0, 0.0)
        game._t_last -= 1 / 60
        game.show(FRAME)
    assert abs(game.renderer.car_yaw) < 0.1                     # hands straight: car straight


def test_corners_do_not_need_a_big_hand_rotation(game):
    """The steering boost: a moderate steering value already turns the car hard."""
    game.start_race("easy")
    game.car.vx = 22.0
    game.inputs, game.steer = (0.5, 0.0, 0.0), 0.5
    game.update(1 / 60, 0.0)
    assert game.applied[0] == pytest.approx(min(1.0, 0.5 * CFG["steer_boost"]))
    assert game.applied[0] > 0.9
