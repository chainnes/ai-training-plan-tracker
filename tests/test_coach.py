from backend.coach import rule_based_reply


def test_rule_based_reply_covers_today_and_soreness() -> None:
    context = {
        "plan": {"name": "Alpine Ridge Mountain Prep"},
        "today_workout": {
            "title": "Hill tempo trail",
            "workout_type": "trail",
            "intensity": "hard",
            "duration_min": 55,
            "distance_km": 8.0,
            "elevation_m": 280,
            "status": "scheduled",
            "adapted": 0,
            "description": "Climb with control.",
        },
        "checkin": {
            "checkin_date": "2026-12-22",
            "readiness_score": 48,
            "soreness": 6,
            "fatigue": 6,
            "sleep_hours": 6.1,
        },
        "missed_this_week": [{"title": "Trail strength circuit", "scheduled_date": "2026-12-22"}],
        "week": [],
    }
    today_reply = rule_based_reply("What should I do today?", context)
    sore_reply = rule_based_reply("I am sore and tired", context)
    missed_reply = rule_based_reply("I missed a session this week.", context)
    assert "Hill tempo trail" in today_reply
    assert "Missed this week" not in today_reply
    assert "soreness" in sore_reply.lower() or "sore" in sore_reply.lower()
    assert "Missed this week" in missed_reply
    assert "Alpine Ridge Mountain Prep" in today_reply
