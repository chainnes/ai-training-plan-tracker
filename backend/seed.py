"""Realistic sample training plans so the app is interactive on first launch."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from backend.adaptive import readiness_score, week_bounds
from backend.database import fetch_one, utc_now

WEEK_TEMPLATES: list[list[dict[str, Any]]] = [
    [
        {"title": "Easy aerobic run", "workout_type": "run", "intensity": "easy", "duration_min": 40, "distance_km": 6.5, "elevation_m": 40, "description": "Conversational pace on mixed paths. Keep cadence light and finish feeling you could continue."},
        {"title": "Lower-body strength", "workout_type": "strength", "intensity": "moderate", "duration_min": 45, "distance_km": None, "elevation_m": None, "description": "Squats, reverse lunges, step-ups, calf raises, and side planks. 3 controlled sets."},
        {"title": "Rolling trail run", "workout_type": "trail", "intensity": "moderate", "duration_min": 50, "distance_km": 7.5, "elevation_m": 180, "description": "Steady trail effort with relaxed hiking on the steepest pitches."},
        {"title": "Mobility and tissue quality", "workout_type": "mobility", "intensity": "recovery", "duration_min": 25, "distance_km": None, "elevation_m": None, "description": "Hips, ankles, thoracic rotation, and easy nasal breathing."},
        {"title": "Cruise tempo", "workout_type": "run", "intensity": "hard", "duration_min": 45, "distance_km": 8.0, "elevation_m": 50, "description": "15 min easy, 20 min comfortably hard, 10 min easy."},
        {"title": "Long mountain hike", "workout_type": "hike", "intensity": "moderate", "duration_min": 120, "distance_km": 12.0, "elevation_m": 550, "description": "Time on feet with a light pack. Practice fueling every 40 minutes."},
        {"title": "Rest day", "workout_type": "rest", "intensity": "rest", "duration_min": 0, "distance_km": None, "elevation_m": None, "description": "Optional easy walk and sleep extension."},
    ],
    [
        {"title": "Easy aerobic run", "workout_type": "run", "intensity": "easy", "duration_min": 45, "distance_km": 7.0, "elevation_m": 50, "description": "Keep heart rate easy. Add 4 x 20-second strides at the end."},
        {"title": "Strength and core", "workout_type": "strength", "intensity": "moderate", "duration_min": 45, "distance_km": None, "elevation_m": None, "description": "Split squats, Romanian deadlifts, single-leg calf raises, dead bugs, and farmer carries."},
        {"title": "Hill repeats", "workout_type": "trail", "intensity": "hard", "duration_min": 50, "distance_km": 7.0, "elevation_m": 260, "description": "Warm up, then 6 x 90-second uphill efforts with jog-down recoveries."},
        {"title": "Recovery spin or walk", "workout_type": "mobility", "intensity": "recovery", "duration_min": 30, "distance_km": 3.0, "elevation_m": 20, "description": "Very easy movement to promote blood flow."},
        {"title": "Steady trail run", "workout_type": "trail", "intensity": "moderate", "duration_min": 55, "distance_km": 8.5, "elevation_m": 220, "description": "Even effort on rolling singletrack. Hike anything that spikes breathing."},
        {"title": "Long ridge hike", "workout_type": "hike", "intensity": "hard", "duration_min": 150, "distance_km": 14.0, "elevation_m": 700, "description": "Sustained climbing. Practice poles, layers, and downhill control."},
        {"title": "Rest day", "workout_type": "rest", "intensity": "rest", "duration_min": 0, "distance_km": None, "elevation_m": None, "description": "Full rest. Prepare kit for next week's long day."},
    ],
    [
        {"title": "Easy aerobic run", "workout_type": "run", "intensity": "easy", "duration_min": 45, "distance_km": 7.5, "elevation_m": 60, "description": "Relaxed aerobic volume. Keep the last 10 minutes truly easy."},
        {"title": "Trail strength circuit", "workout_type": "strength", "intensity": "moderate", "duration_min": 50, "distance_km": None, "elevation_m": None, "description": "Step-up intervals, walking lunges, tibialis raises, and suitcase carries."},
        {"title": "Hill tempo trail", "workout_type": "trail", "intensity": "hard", "duration_min": 55, "distance_km": 8.0, "elevation_m": 280, "description": "20 min easy, 20 min strong climbing, 15 min easy descent."},
        {"title": "Mobility reset", "workout_type": "mobility", "intensity": "recovery", "duration_min": 25, "distance_km": None, "elevation_m": None, "description": "Downshift after midweek quality. Focus on calves and hip flexors."},
        {"title": "Cruise intervals", "workout_type": "run", "intensity": "hard", "duration_min": 50, "distance_km": 9.0, "elevation_m": 40, "description": "3 x 8 min at threshold with 3 min jog recoveries."},
        {"title": "Long mountain hike", "workout_type": "hike", "intensity": "hard", "duration_min": 165, "distance_km": 16.0, "elevation_m": 820, "description": "Peak volume hike. Eat early, drink to thirst, and keep descents tidy."},
        {"title": "Rest day", "workout_type": "rest", "intensity": "rest", "duration_min": 0, "distance_km": None, "elevation_m": None, "description": "Rest and a short mobility snack if you feel stiff."},
    ],
    [
        {"title": "Recovery jog", "workout_type": "run", "intensity": "recovery", "duration_min": 30, "distance_km": 4.5, "elevation_m": 20, "description": "Deload week. Keep this genuinely easy."},
        {"title": "Light strength", "workout_type": "strength", "intensity": "easy", "duration_min": 35, "distance_km": None, "elevation_m": None, "description": "Two easy sets of the main lifts. Leave reps in reserve."},
        {"title": "Easy trail run", "workout_type": "trail", "intensity": "easy", "duration_min": 40, "distance_km": 6.0, "elevation_m": 140, "description": "Soft surfaces, no surges."},
        {"title": "Mobility and breath", "workout_type": "mobility", "intensity": "recovery", "duration_min": 25, "distance_km": None, "elevation_m": None, "description": "Restore range of motion after the build."},
        {"title": "Short pickups", "workout_type": "run", "intensity": "moderate", "duration_min": 35, "distance_km": 6.0, "elevation_m": 30, "description": "Easy running with 6 x 30-second relaxed pickups."},
        {"title": "Moderate hike", "workout_type": "hike", "intensity": "moderate", "duration_min": 90, "distance_km": 10.0, "elevation_m": 400, "description": "Shorter mountain day to absorb the previous block."},
        {"title": "Rest day", "workout_type": "rest", "intensity": "rest", "duration_min": 0, "distance_km": None, "elevation_m": None, "description": "Rest before the next build."},
    ],
]


TEN_K_WEEK = [
    {"title": "Easy run", "workout_type": "run", "intensity": "easy", "duration_min": 35, "distance_km": 6.0, "elevation_m": 20, "description": "Foundational aerobic running."},
    {"title": "Full-body strength", "workout_type": "strength", "intensity": "moderate", "duration_min": 40, "distance_km": None, "elevation_m": None, "description": "Simple full-body circuit, 3 rounds."},
    {"title": "Easy run with strides", "workout_type": "run", "intensity": "easy", "duration_min": 40, "distance_km": 6.5, "elevation_m": 20, "description": "Easy running plus 6 relaxed strides."},
    {"title": "Rest day", "workout_type": "rest", "intensity": "rest", "duration_min": 0, "distance_km": None, "elevation_m": None, "description": "Rest or a gentle walk."},
    {"title": "Intro tempo", "workout_type": "run", "intensity": "moderate", "duration_min": 40, "distance_km": 7.0, "elevation_m": 15, "description": "10 min easy, 15 min steady, 15 min easy."},
    {"title": "Long easy run", "workout_type": "run", "intensity": "easy", "duration_min": 60, "distance_km": 10.0, "elevation_m": 40, "description": "Build durability at conversational effort."},
    {"title": "Rest day", "workout_type": "rest", "intensity": "rest", "duration_min": 0, "distance_km": None, "elevation_m": None, "description": "Rest."},
]


def _monday_on_or_before(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _insert_plan(
    conn: sqlite3.Connection,
    *,
    name: str,
    sport: str,
    goal: str,
    description: str,
    start_date: date,
    weeks: int,
    status: str,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO plans (name, sport, goal, description, start_date, weeks, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (name, sport, goal, description, start_date.isoformat(), weeks, status, utc_now()),
    )
    return int(cursor.lastrowid)


def _insert_workout(conn: sqlite3.Connection, plan_id: int, scheduled: date, week_number: int, spec: dict[str, Any], status: str) -> int:
    cursor = conn.execute(
        """
        INSERT INTO workouts (
            plan_id, scheduled_date, week_number, title, workout_type, intensity, duration_min,
            distance_km, elevation_m, description, status, original_title, original_intensity,
            original_duration_min, original_distance_km, adapted, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (
            plan_id,
            scheduled.isoformat(),
            week_number,
            spec["title"],
            spec["workout_type"],
            spec["intensity"],
            spec["duration_min"],
            spec["distance_km"],
            spec["elevation_m"],
            spec["description"],
            status,
            spec["title"],
            spec["intensity"],
            spec["duration_min"],
            spec["distance_km"],
            utc_now(),
        ),
    )
    return int(cursor.lastrowid)


def _log_completion(conn: sqlite3.Connection, workout_id: int, spec: dict[str, Any], completed_on: date, rpe: int, notes: str) -> None:
    conn.execute(
        """
        INSERT INTO workout_logs (
            workout_id, completed_at, actual_duration_min, actual_distance_km, actual_elevation_m, rpe, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            workout_id,
            f"{completed_on.isoformat()}T18:10:00+00:00",
            spec["duration_min"],
            spec["distance_km"],
            spec["elevation_m"],
            rpe,
            notes,
        ),
    )


def _insert_checkin(
    conn: sqlite3.Connection,
    day: date,
    sleep_hours: float,
    sleep_quality: int,
    soreness: int,
    fatigue: int,
    energy: int,
    mood: int,
    notes: str,
) -> None:
    score = readiness_score(sleep_hours, sleep_quality, soreness, fatigue, energy)
    conn.execute(
        """
        INSERT INTO checkins (
            checkin_date, sleep_hours, sleep_quality, soreness, fatigue, energy, mood, notes, readiness_score, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (day.isoformat(), sleep_hours, sleep_quality, soreness, fatigue, energy, mood, notes, score, utc_now()),
    )


def seed_if_empty(conn: sqlite3.Connection, today: date | None = None) -> bool:
    existing = fetch_one(conn, "SELECT id FROM plans LIMIT 1")
    if existing:
        return False
    seed(conn, today=today)
    return True


def reset_and_seed(conn: sqlite3.Connection, today: date | None = None) -> None:
    conn.executescript(
        """
        DELETE FROM coach_messages;
        DELETE FROM adaptations;
        DELETE FROM workout_logs;
        DELETE FROM checkins;
        DELETE FROM workouts;
        DELETE FROM plans;
        DELETE FROM settings;
        """
    )
    seed(conn, today=today)


def seed(conn: sqlite3.Connection, today: date | None = None) -> None:
    today = today or date.today()
    current_monday = _monday_on_or_before(today)
    plan_start = current_monday - timedelta(weeks=2)
    alpine_id = _insert_plan(
        conn,
        name="Alpine Ridge Mountain Prep",
        sport="trail",
        goal="Prepare for a 50K mountain race with durable climbing legs and confident descents.",
        description="Eight-week mixed plan combining trail running, mountain hiking, and strength. Sample data is synthetic.",
        start_date=plan_start,
        weeks=8,
        status="active",
    )
    ten_k_start = current_monday + timedelta(weeks=6)
    ten_k_id = _insert_plan(
        conn,
        name="Spring 10K Base",
        sport="run",
        goal="Build a consistent aerobic base for a spring 10K.",
        description="Six-week running and strength block that can be activated after mountain prep.",
        start_date=ten_k_start,
        weeks=6,
        status="planned",
    )

    missed_strength_date = None
    for offset in range(1, 8):
        candidate = today - timedelta(days=offset)
        weekday = candidate.weekday()
        if weekday == 1:
            missed_strength_date = candidate
            break
    if missed_strength_date is None:
        missed_strength_date = today - timedelta(days=1)

    for week_index in range(8):
        template = WEEK_TEMPLATES[week_index % 4]
        week_start = plan_start + timedelta(weeks=week_index)
        for day_offset, spec in enumerate(template):
            scheduled = week_start + timedelta(days=day_offset)
            status = "scheduled"
            if scheduled < today and spec["workout_type"] != "rest":
                status = "completed"
            if scheduled == missed_strength_date and scheduled < today:
                status = "missed"
            if spec["workout_type"] == "rest" and scheduled < today:
                status = "completed"
            workout_id = _insert_workout(conn, alpine_id, scheduled, week_index + 1, spec, status)
            if status == "completed" and spec["workout_type"] != "rest":
                rpe = 4 if spec["intensity"] in {"easy", "recovery"} else 6 if spec["intensity"] == "moderate" else 7
                _log_completion(
                    conn,
                    workout_id,
                    spec,
                    scheduled,
                    rpe,
                    "Felt controlled and finished with steady form.",
                )

    for week_index in range(6):
        week_start = ten_k_start + timedelta(weeks=week_index)
        for day_offset, spec in enumerate(TEN_K_WEEK):
            scheduled = week_start + timedelta(days=day_offset)
            _insert_workout(conn, ten_k_id, scheduled, week_index + 1, spec, "scheduled")

    _insert_checkin(conn, today - timedelta(days=3), 7.4, 4, 3, 3, 7, 7, "Solid sleep after the long hike.")
    _insert_checkin(conn, today - timedelta(days=2), 6.8, 3, 4, 4, 6, 6, "Legs a bit heavy from hills.")
    _insert_checkin(
        conn,
        today - timedelta(days=1),
        6.1,
        3,
        6,
        6,
        5,
        5,
        "Calves and quads are sore after skipping strength and sitting most of the day.",
    )

    conn.execute(
        """
        INSERT INTO adaptations (workout_id, created_at, trigger, summary)
        VALUES (?, ?, ?, ?)
        """,
        (
            None,
            utc_now(),
            "missed_session",
            f"Sample history: strength on {missed_strength_date.isoformat()} was missed. The coach will avoid stacking that work onto the next hard day.",
        ),
    )
    conn.execute(
        """
        INSERT INTO coach_messages (role, content, source, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (
            "assistant",
            "Welcome to your training desk. I can review today's session, explain the weekly plan, and adapt upcoming workouts if you are sore or missed a day. I work offline with training rules, and I can also use a local model or API key.",
            "rules",
            utc_now(),
        ),
    )
    conn.commit()


def current_week_range(today: date | None = None) -> tuple[str, str]:
    start, end = week_bounds(today or date.today())
    return start.isoformat(), end.isoformat()
