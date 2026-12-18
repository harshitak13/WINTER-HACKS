import pytest

from kb.models import age_band, hhmm_to_hour, leaving_to_hour, new_id, new_token

EVENT = {"dinnerEnd": "22:00", "venue": {"pheraMuhurat": "01:30"}}


@pytest.mark.parametrize("age,band", [
    (0, "0-12"), (12, "0-12"), (13, "13-17"), (17, "13-17"), (18, "18-25"), (25, "18-25"),
    (26, "26-35"), (35, "26-35"), (36, "36-50"), (50, "36-50"), (51, "51-65"), (65, "51-65"),
    (66, "66+"), (92, "66+"),
])
def test_age_band(age, band):
    assert age_band(age) == band


def test_hhmm_to_hour():
    assert hhmm_to_hour("19:30") == 19.5
    assert hhmm_to_hour("01:30") == 25.5
    assert hhmm_to_hour("00:00") == 24
    assert hhmm_to_hour("12:00") == 12
    assert hhmm_to_hour("23:45") == 23.75


def test_hhmm_to_hour_rejects_garbage():
    for bad in ("25:00", "abc", "7pm", "12:60"):
        with pytest.raises(ValueError):
            hhmm_to_hour(bad)


def test_leaving_to_hour_all_forms():
    assert leaving_to_hour("after_dinner", EVENT) == 22.0
    assert leaving_to_hour("after_pheras", EVENT) == 26.5
    assert leaving_to_hour("all_night", EVENT) == 26.0
    assert leaving_to_hour("23:30", EVENT) == 23.5
    assert leaving_to_hour("00:30", EVENT) == 24.5


def test_ids_and_tokens():
    assert len(new_id("e")) == 7 and new_id("e").startswith("e")
    assert len(new_id("o")) == 9
    assert len(new_id("s")) == 9
    assert len(new_id("v")) == 11
    tok = new_token()
    assert len(tok) == 22 and tok != new_token()
