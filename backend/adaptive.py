"""Deterministic weekly schedule adaptation based on missed sessions and readiness."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from backend.database import fetch_all, fetch_one, utc_now

INTENSITY_LADDER = ["rest", "recovery", "easy", "moderate", "hard", "peak"]
HARD_INTENSITIES = {"hard", "peak"}
QUALITY_TYPES = {"run", "trail", "hike"}


def parse_iso(value: str) -> date:
    return date.fromisoformat(value)


def readiness_score(
    sleep_hours: float,
    sleep_quality: int,
    soreness: int,
    fatigue: int,
    energy: int,
) -> int:
    sleep_part = min(max(sleep_hours, 0) / 8.0, 1.0) * 30
    quality_part = (min(max(sleep_quality, 1), 5) / 5.0) * 15
    energy_part = (min(max(energy, 0), 10) / 10.0) * 20
    soreness_part = ((10 - min(max(soreness, 0), 10)) / 10.0) * 20
    fatigue_part = ((10 - min(max(fatigue, 0), 10)) / 10.0) * 15
    return int(round(sleep_part + quality_part + energy_part + soreness_part + fatigue_part))


def lower_intensity(current: str) -> str:
    if current not in INTENSITY_LADDER:
        return "easy"
    if current in {"rest", "recovery"}:
        return current
    index = INTENSITY_LADDER.index(current)
    return INTENSITY_LADDER[max(1, index - 1)]


def week_bounds(today: date) -> tuple[date, date]:
    start = today - timedelta(days=today.weekday())
    return start, start + timedelta(days=6)


def _active_plan(conn: sqlite3.Connection) -> dict[str, Any] | None:
    return fetch_one(conn, "SELECT * FROM plans WHERE status = 'active' ORDER BY id LIMIT 1")


def _record_adaptation(
    conn: sqlite3.Connection,
    workout_id: int | None,
    trigger: str,
    summary: str,
) -> dict[str, Any]:
    created = utc_now()
    cursor = conn.execute(
        "INSERT INTO adaptations (workout_id, created_at, trigger, summary) VALUES (?, ?, ?, ?)",
        (workout_id, created, trigger, summary),
    )
    return {
        "id": cursor.lastrowid,
        "workout_id": workout_id,
        "created_at": created,
        "trigger": trigger,
        "summary": summary,
    }


def _snapshot_originals(workout: dict[str, Any]) -> dict[str, Any]:
    return {
        "original_title": workout.get("original_title") or workout["title"],
        "original_intensity": workout.get("original_intensity") or workout["intensity"],
        "original_duration_min": workout.get("original_duration_min")
        if workout.get("original_duration_min") is not None
        else workout["duration_min"],
        "original_distance_km": workout.get("original_distance_km")
        if workout.get("original_distance_km") is not None
        else workout["distance_km"],
    }


def apply_workout_change(
    conn: sqlite3.Connection,
    workout: dict[str, Any],
    *,
    title: str | None = None,
    intensity: str | None = None,
    duration_min: int | None = None,
    distance_km: float | None = None,
    description: str | None = None,
    reason: str,
    trigger: str,
) -> dict[str, Any]:
    originals = _snapshot_originals(workout)
    new_title = title if title is not None else workout["title"]
    new_intensity = intensity if intensity is not None else workout["intensity"]
    new_duration = duration_min if duration_min is not None else workout["duration_min"]
    new_distance = distance_km if distance_km is not None else workout["distance_km"]
    new_description = description if description is not None else workout["description"]
    conn.execute(
        """
        UPDATE workouts
        SET title = ?, intensity = ?, duration_min = ?, distance_km = ?, description = ?,
            original_title = ?, original_intensity = ?, original_duration_min = ?,
            original_distance_km = ?, adapted = 1, adaptation_reason = ?
        WHERE id = ?
        """,
        (
            new_title,
            new_intensity,
            new_duration,
            new_distance,
            new_description,
            originals["original_title"],
            originals["original_intensity"],
            originals["original_duration_min"],
            originals["original_distance_km"],
            reason,
            workout["id"],
        ),
    )
    summary = (
        f"{workout['scheduled_date']}: {new_title} "
        f"({new_intensity}, {new_duration} min). {reason}"
    )
    return _record_adaptation(conn, workout["id"], trigger, summary)


def mark_overdue_missed(conn: sqlite3.Connection, today: date) -> list[dict[str, Any]]:
    plan = _active_plan(conn)
    if not plan:
        return []
    overdue = fetch_all(
        conn,
        """
        SELECT * FROM workouts
        WHERE plan_id = ? AND status = 'scheduled' AND scheduled_date < ?
          AND workout_type != 'rest'
        ORDER BY scheduled_date
        """,
        (plan["id"], today.isoformat()),
    )
    events: list[dict[str, Any]] = []
    for workout in overdue:
        conn.execute("UPDATE workouts SET status = 'missed' WHERE id = ?", (workout["id"],))
        events.append(
            _record_adaptation(
                conn,
                workout["id"],
                "missed_session",
                f"Marked '{workout['title']}' on {workout['scheduled_date']} as missed.",
            )
        )
    return events


def _upcoming_workouts(conn: sqlite3.Connection, plan_id: int, today: date, days: int = 7) -> list[dict[str, Any]]:
    end = today + timedelta(days=days)
    return fetch_all(
        conn,
        """
        SELECT * FROM workouts
        WHERE plan_id = ? AND scheduled_date >= ? AND scheduled_date <= ?
          AND status = 'scheduled'
        ORDER BY scheduled_date, id
        """,
        (plan_id, today.isoformat(), end.isoformat()),
    )


def _week_missed(conn: sqlite3.Connection, plan_id: int, today: date) -> list[dict[str, Any]]:
    start, end = week_bounds(today)
    return fetch_all(
        conn,
        """
        SELECT * FROM workouts
        WHERE plan_id = ? AND status = 'missed'
          AND scheduled_date >= ? AND scheduled_date <= ?
        ORDER BY scheduled_date
        """,
        (plan_id, start.isoformat(), end.isoformat()),
    )


def _latest_checkin(conn: sqlite3.Connection) -> dict[str, Any] | None:
    return fetch_one(conn, "SELECT * FROM checkins ORDER BY checkin_date DESC LIMIT 1")


def _deload_remaining_week(
    conn: sqlite3.Connection,
    upcoming: list[dict[str, Any]],
    trigger: str,
    reason: str,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for workout in upcoming:
        if workout["workout_type"] == "rest" or workout["intensity"] in {"rest", "recovery"}:
            continue
        duration = max(20, int(round(workout["duration_min"] * 0.7)))
        distance = None
        if workout["distance_km"] is not None:
            distance = round(float(workout["distance_km"]) * 0.7, 1)
        events.append(
            apply_workout_change(
                conn,
                workout,
                title=f"Deload: {workout['original_title'] or workout['title']}",
                intensity="easy" if workout["intensity"] != "recovery" else "recovery",
                duration_min=duration,
                distance_km=distance,
                description=f"Reduced for recovery. Original plan: {workout['description']}",
                reason=reason,
                trigger=trigger,
            )
        )
    return events


def _protect_next_hard_session(
    conn: sqlite3.Connection,
    upcoming: list[dict[str, Any]],
    trigger: str,
    reason: str,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    target = next(
        (
            workout
            for workout in upcoming
            if workout["workout_type"] != "rest" and workout["intensity"] in HARD_INTENSITIES | {"moderate"}
        ),
        None,
    )
    if not target:
        return events
    duration = max(20, int(round(target["duration_min"] * 0.6)))
    distance = None
    if target["distance_km"] is not None:
        distance = round(float(target["distance_km"]) * 0.6, 1)
    events.append(
        apply_workout_change(
            conn,
            target,
            title="Recovery session (coach adjusted)",
            intensity="recovery",
            duration_min=duration,
            distance_km=distance,
            description=(
                "Easy movement, mobility, and nasal breathing. "
                f"Replaces: {target['original_title'] or target['title']}."
            ),
            reason=reason,
            trigger=trigger,
        )
    )
    return events


def _ease_next_session(
    conn: sqlite3.Connection,
    upcoming: list[dict[str, Any]],
    trigger: str,
    reason: str,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    target = next(
        (
            workout
            for workout in upcoming
            if workout["workout_type"] != "rest" and workout["intensity"] not in {"rest", "recovery"}
        ),
        None,
    )
    if not target:
        return events
    new_intensity = lower_intensity(target["intensity"])
    duration = max(20, int(round(target["duration_min"] * 0.85)))
    distance = None
    if target["distance_km"] is not None:
        distance = round(float(target["distance_km"]) * 0.85, 1)
    events.append(
        apply_workout_change(
            conn,
            target,
            title=f"Eased: {target['original_title'] or target['title']}",
            intensity=new_intensity,
            duration_min=duration,
            distance_km=distance,
            reason=reason,
            trigger=trigger,
        )
    )
    return events


def _avoid_stacking_after_miss(
    conn: sqlite3.Connection,
    missed: list[dict[str, Any]],
    upcoming: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not missed or not upcoming:
        return []
    last_missed = missed[-1]
    next_session = next((workout for workout in upcoming if workout["workout_type"] != "rest"), None)
    if not next_session:
        return []
    events: list[dict[str, Any]] = []
    missed_was_key = last_missed["intensity"] in HARD_INTENSITIES or last_missed["workout_type"] in {"trail", "hike"}
    next_is_hard = next_session["intensity"] in HARD_INTENSITIES | {"moderate"}
    if missed_was_key and next_is_hard:
        events.extend(
            _ease_next_session(
                conn,
                upcoming,
                "missed_session",
                "A key session was missed, so the next workout was eased to avoid stacking fatigue.",
            )
        )
    rest_slot = next(
        (
            workout
            for workout in upcoming
            if workout["workout_type"] == "rest"
            and parse_iso(workout["scheduled_date"]) <= parse_iso(last_missed["scheduled_date"]) + timedelta(days=3)
        ),
        None,
    )
    if rest_slot and last_missed["workout_type"] != "strength":
        conn.execute(
            """
            UPDATE workouts
            SET title = ?, workout_type = ?, intensity = ?, duration_min = ?, distance_km = ?,
                elevation_m = ?, description = ?, status = 'scheduled', adapted = 1,
                original_title = COALESCE(original_title, title),
                original_intensity = COALESCE(original_intensity, intensity),
                original_duration_min = COALESCE(original_duration_min, duration_min),
                original_distance_km = COALESCE(original_distance_km, distance_km),
                adaptation_reason = ?
            WHERE id = ?
            """,
            (
                f"Make-up: {last_missed['title']}",
                last_missed["workout_type"],
                "easy" if last_missed["intensity"] in HARD_INTENSITIES else last_missed["intensity"],
                max(20, int(round(last_missed["duration_min"] * 0.8))),
                None
                if last_missed["distance_km"] is None
                else round(float(last_missed["distance_km"]) * 0.8, 1),
                last_missed["elevation_m"],
                f"Shortened make-up for the missed session on {last_missed['scheduled_date']}.",
                "Rescheduled a missed session onto a rest day at reduced volume.",
                rest_slot["id"],
            ),
        )
        events.append(
            _record_adaptation(
                conn,
                rest_slot["id"],
                "missed_session",
                (
                    f"Moved a shortened version of '{last_missed['title']}' onto "
                    f"{rest_slot['scheduled_date']} instead of stacking it onto the next hard day."
                ),
            )
        )
    return events


def _eligible(upcoming: list[dict[str, Any]], upgrade: bool) -> list[dict[str, Any]]:
    if upgrade:
        return [
            workout
            for workout in upcoming
            if workout["workout_type"] != "rest" and workout["intensity"] not in {"rest", "recovery"}
        ]
    return [workout for workout in upcoming if not workout["adapted"]]


def adapt_schedule(
    conn: sqlite3.Connection,
    today: date | None = None,
    upgrade: bool = False,
) -> list[dict[str, Any]]:
    """Apply rule-based adjustments and return the adaptation events created."""
    today = today or date.today()
    events = mark_overdue_missed(conn, today)
    plan = _active_plan(conn)
    if not plan:
        return events

    upcoming = _upcoming_workouts(conn, plan["id"], today)
    missed = _week_missed(conn, plan["id"], today)
    checkin = _latest_checkin(conn)

    if len(missed) >= 2:
        events.extend(
            _deload_remaining_week(
                conn,
                _eligible(upcoming, upgrade),
                "missed_session",
                "Two or more sessions were missed this week, so the remaining days were converted to a deload.",
            )
        )
    elif missed:
        events.extend(_avoid_stacking_after_miss(conn, missed, [w for w in upcoming if not w["adapted"]]))

    upcoming = _upcoming_workouts(conn, plan["id"], today)
    if checkin:
        soreness = int(checkin["soreness"])
        fatigue = int(checkin["fatigue"])
        score = int(checkin["readiness_score"])
        checkin_is_recent = parse_iso(checkin["checkin_date"]) >= today - timedelta(days=1)
        if checkin_is_recent and (soreness >= 7 or fatigue >= 8 or score < 40):
            events.extend(
                _protect_next_hard_session(
                    conn,
                    _eligible(upcoming, upgrade=True) if upgrade else [w for w in upcoming if not w["adapted"]],
                    "readiness",
                    (
                        f"Readiness is {score}/100 with soreness {soreness}/10 and fatigue {fatigue}/10, "
                        "so the next quality session was swapped for recovery."
                    ),
                )
            )
        elif checkin_is_recent and (soreness >= 5 or fatigue >= 6 or score < 55):
            events.extend(
                _ease_next_session(
                    conn,
                    _eligible(upcoming, upgrade),
                    "readiness",
                    (
                        f"Readiness is {score}/100 with soreness {soreness}/10, "
                        "so the next session was shortened and eased."
                    ),
                )
            )

    conn.commit()
    return events
