from pathlib import Path

import pytest
import yaml

from game.menu import Menu

CFG = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text())["game"]["menu"]
TRACKS = ["easy", "medium", "hard"]


def feed(menu, steer, brake, seconds, dt=1 / 60):
    """Send the same inputs for a while; True if the race started."""
    started = False
    for _ in range(int(seconds / dt)):
        started |= menu.update(steer, brake, dt)
    return started


@pytest.fixture
def menu():
    return Menu(TRACKS, "medium", CFG)


def test_starts_on_the_default_track(menu):
    assert menu.selected == "medium"


def test_turn_moves_one_card_until_the_wheel_comes_back(menu):
    feed(menu, 0.0, 0.0, 0.1)          # hands at the center: armed
    feed(menu, 0.9, 0.0, 1.0)          # holding the turn moves only once
    assert menu.selected == "hard"
    feed(menu, 0.0, 0.0, 0.1)
    feed(menu, -0.9, 0.0, 0.2)
    assert menu.selected == "medium"


def test_selection_stops_at_the_ends(menu):
    for _ in range(4):
        feed(menu, 0.0, 0.0, 0.1)
        feed(menu, -0.9, 0.0, 0.1)
    assert menu.selected == "easy"


def test_wheel_already_turned_when_the_menu_opens_does_nothing(menu):
    feed(menu, 0.9, 0.0, 1.0)
    assert menu.selected == "medium"


def test_holding_a_fist_starts_the_race(menu):
    feed(menu, 0.0, 0.0, 0.1)
    assert not feed(menu, 0.0, 1.0, CFG["start_hold"] * 0.5)
    assert feed(menu, 0.0, 1.0, CFG["start_hold"] * 0.6)


def test_short_fist_does_not_start(menu):
    feed(menu, 0.0, 0.0, 0.1)
    feed(menu, 0.0, 1.0, CFG["start_hold"] * 0.5)
    feed(menu, 0.0, 0.0, 0.1)          # opened the hand: the bar empties
    assert not feed(menu, 0.0, 1.0, CFG["start_hold"] * 0.6)


def test_fist_still_closed_from_the_race_must_open_first(menu):
    assert not feed(menu, 0.0, 1.0, CFG["start_hold"] * 2)
    feed(menu, 0.0, 0.0, 0.1)
    assert feed(menu, 0.0, 1.0, CFG["start_hold"] * 1.1)
