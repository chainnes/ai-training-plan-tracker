from datetime import date

from backend.adaptive import lower_intensity, readiness_score, week_bounds


def test_readiness_score_rewards_sleep_and_penalizes_soreness() -> None:
    high = readiness_score(8.0, 5, 1, 1, 9)
    low = readiness_score(5.0, 2, 8, 8, 3)
    assert high > low
    assert 0 <= low <= 100
    assert 0 <= high <= 100


def test_lower_intensity_steps_down_the_ladder() -> None:
    assert lower_intensity("hard") == "moderate"
    assert lower_intensity("easy") == "recovery"
    assert lower_intensity("recovery") == "recovery"
    assert lower_intensity("rest") == "rest"


def test_week_bounds_start_on_monday() -> None:
    start, end = week_bounds(date(2026, 12, 23))
    assert start.isoformat() == "2026-12-21"
    assert end.isoformat() == "2026-12-27"
    assert start.weekday() == 0
