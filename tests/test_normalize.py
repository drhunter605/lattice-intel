from datetime import datetime, timedelta, timezone

from backend.normalize import (
    format_duration,
    freshness_seconds,
    haversine_km,
    humanize_age,
    in_bbox,
    nearest_place,
)

UTC = timezone.utc


def test_haversine_one_degree_of_latitude_is_about_111_km():
    distance = haversine_km(26.0, 56.0, 27.0, 56.0)
    assert 110.0 < distance < 112.0


def test_nearest_place_uses_direction_from_place_to_point():
    # About 5 km east of Khasab (26.18 N, 56.25 E).
    assert nearest_place(26.18, 56.30) == "5 km E of Khasab"
    # A point outside the gazetteer falls back to the AOI name.
    assert nearest_place(0.0, 0.0) == "Strait of Hormuz corridor"


def test_aoi_bbox_contract():
    assert in_bbox(26.5, 56.2) is True
    assert in_bbox(10.0, 56.2) is False
    assert in_bbox(None, 56.2) is False


def test_freshness_and_human_readable_time():
    now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
    age = freshness_seconds(now - timedelta(hours=1, minutes=5), now)
    assert age == 3900
    assert humanize_age(age) == "1h 05m old"
    assert humanize_age(30) == "just now"
    assert format_duration(5400) == "1 h 30 m"
    # Clock skew in the future clamps to zero instead of a negative freshness.
    assert freshness_seconds(now + timedelta(minutes=2), now) == 0
