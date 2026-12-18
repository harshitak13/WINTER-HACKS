import pytest

from kb.geometry import (
    angle_diff, bearing, dist, feature_center, landmark_text, nearest_feature,
    point_segment_distance, segment_hits_circle, segment_hits_rect, tables_see,
)

VENUE = {
    "size": {"w": 60, "h": 40},
    "features": [
        {"id": "S1", "type": "stage", "x": 25, "y": 2, "w": 10, "h": 4},
        {"id": "P1", "type": "pillar", "x": 30, "y": 30, "r": 0.5},
        {"id": "H2", "type": "heater", "x": 10, "y": 12, "kind": "electric"},
        {"id": "OS1", "type": "open_side", "from": [60, 0], "to": [60, 40]},
    ],
}


def t(id_, x, y):
    return {"id": id_, "x": x, "y": y}


def test_dist():
    assert dist(0, 0, 3, 4) == 5


@pytest.mark.parametrize("bx,by,expected", [
    (0, -10, 0),     # north = up = -y
    (10, 0, 90),     # east
    (0, 10, 180),    # south
    (-10, 0, 270),   # west
    (10, -10, 45),
])
def test_bearing_compass(bx, by, expected):
    assert bearing(0, 0, bx, by) == pytest.approx(expected)


def test_angle_diff():
    assert angle_diff(350, 10) == 20
    assert angle_diff(0, 180) == 180
    assert angle_diff(90, 90) == 0


def test_segment_hits_rect():
    rect = (25, 2, 10, 4)
    assert segment_hits_rect((20, 4), (40, 4), rect)          # straight through
    assert not segment_hits_rect((20, 10), (40, 10), rect)    # passes below
    assert segment_hits_rect((26, 3), (27, 3), rect)          # fully inside
    assert not segment_hits_rect((0, 0), (5, 5), rect)


def test_segment_hits_circle():
    assert segment_hits_circle((20, 30), (40, 30), 30, 30, 0.5)
    assert not segment_hits_circle((20, 32), (40, 32), 30, 30, 0.5)


def test_point_segment_distance():
    assert point_segment_distance(5, 5, 0, 0, 10, 0) == 5
    assert point_segment_distance(-3, 4, 0, 0, 10, 0) == 5


def test_tables_see_blocked_by_stage():
    assert not tables_see(t("T01", 20, 4), t("T02", 40, 4), VENUE)


def test_tables_see_blocked_by_pillar():
    assert not tables_see(t("T01", 22, 30), t("T02", 38, 30), VENUE)


def test_tables_see_too_far():
    assert not tables_see(t("T01", 5, 20), t("T02", 55, 20), VENUE)


def test_tables_see_clear():
    assert tables_see(t("T01", 10, 20), t("T02", 20, 20), VENUE)


def test_feature_center_and_nearest():
    assert feature_center(VENUE["features"][0]) == (30, 4)
    assert feature_center(VENUE["features"][3]) == (60, 20)
    f, d = nearest_feature(57, 20, VENUE, ["open_side"])
    assert f["id"] == "OS1" and d == pytest.approx(3)


def test_landmark_text():
    text = landmark_text(t("T05", 11, 14), VENUE)
    assert text == "near Heater H2, left of the stage"
    assert "right of the stage" in landmark_text(t("T09", 50, 20), VENUE)
