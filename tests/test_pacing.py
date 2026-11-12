from pathlib import Path

import yaml

from game.pacing import FrameGovernor

CFG = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text())["game"]["performance"]


def feed(gov, work_ms, frame_ms, seconds):
    """Report the same frame for a while; True if the vsync alarm went off."""
    alarm = False
    for _ in range(int(seconds * 1000 / frame_ms)):
        gov.update(work_ms / 1000, frame_ms / 1000)
        alarm |= gov.vsync_stalled()
    return alarm


def test_fast_computer_keeps_all_the_scenery():
    gov = FrameGovernor(CFG)
    assert not feed(gov, 4.0, 16.7, 20)
    assert gov.scenery_segments == CFG["scenery_levels"][0]


def test_slow_drawing_drops_far_scenery_step_by_step():
    gov = FrameGovernor(CFG)
    feed(gov, 14.0, 20.0, CFG["patience"] + 1.5)
    assert gov.scenery_segments == CFG["scenery_levels"][1]
    feed(gov, 14.0, 20.0, 60)
    assert gov.scenery_segments == CFG["scenery_levels"][-1]  # and stops at the last level


def test_one_slow_frame_changes_nothing():
    gov = FrameGovernor(CFG)
    feed(gov, 4.0, 16.7, 5)
    gov.update(0.080, 0.090)  # a hiccup, for example the window being moved
    feed(gov, 4.0, 16.7, 5)
    assert gov.scenery_segments == CFG["scenery_levels"][0]


def test_scenery_comes_back_only_with_time_to_spare():
    gov = FrameGovernor(CFG)
    feed(gov, 14.0, 20.0, CFG["patience"] + 1.5)
    feed(gov, 8.0, 16.7, 30)   # fits the budget, but not comfortably: stay
    assert gov.scenery_segments == CFG["scenery_levels"][1]
    feed(gov, 3.0, 16.7, 3 * CFG["patience"] + 2)
    assert gov.scenery_segments == CFG["scenery_levels"][0]


def test_long_frames_with_little_work_mean_vsync_is_stalling():
    gov = FrameGovernor(CFG)
    assert feed(gov, 5.0, 33.3, CFG["patience"] + 2)       # 30 FPS but only 5 ms of work


def test_long_frames_from_real_work_are_not_blamed_on_vsync():
    gov = FrameGovernor(CFG)
    assert not feed(gov, 30.0, 33.3, 10)
