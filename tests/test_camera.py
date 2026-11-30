"""Camera code handling and joystick limits (no robot needed)."""

import math

import pytest

from server.camera import CameraError, joystick, password_candidates, remember_pattern_base


def test_pattern_tries_both_numberings_then_remembers(tmp_path):
    first = password_candidates({"pattern": [0, 1, 2, 5]}, tmp_path)
    assert first == [("1236", 1), ("0125", 0)]
    remember_pattern_base(tmp_path, 1)
    assert password_candidates({"pattern": [0, 1, 2, 5]}, tmp_path) == [("1236", 1)]


@pytest.mark.parametrize("pattern", [[0, 1, 2], [0, 0, 1, 2], [0, 1, 2, 9], "0123", [0, 1, "2", 3]])
def test_bad_patterns(tmp_path, pattern):
    with pytest.raises(CameraError):
        password_candidates({"pattern": pattern}, tmp_path)


def test_pin(tmp_path):
    assert password_candidates({"pin": "4821"}, tmp_path) == [("4821", None)]
    for bad in ["12a4", "", "1" * 40, 1234]:
        with pytest.raises(CameraError):
            password_candidates({"pin": bad}, tmp_path)


def test_joystick_limits():
    assert joystick({"v": 1, "w": 0}) == (0.25, 0.0)
    assert joystick({"v": -1, "w": 0}) == (-0.12, 0.0)
    assert joystick({"v": 9, "w": -9}) == (0.25, -1.0)  # clamped
    assert joystick({"v": 0.5, "w": 0.5}) == (0.125, 0.5)


@pytest.mark.parametrize("msg", [{"v": math.nan}, {"v": math.inf}, {"v": "fast"}, {"w": [1]}])
def test_joystick_rejects_garbage(msg):
    with pytest.raises(CameraError):
        joystick(msg)
