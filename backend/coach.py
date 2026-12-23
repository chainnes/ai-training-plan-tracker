"""AI coach with optional OpenAI-compatible LLM and a deterministic offline fallback."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from typing import Any

import httpx

from backend.adaptive import adapt_schedule, week_bounds
from backend.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
from backend.database import fetch_all, fetch_one, get_setting, utc_now

SYSTEM_PROMPT = """You are an encouraging trail and running coach inside a training plan tracker.
Give concise, practical advice in English. Use the athlete context provided.
Never invent completed workouts. If the athlete is sore or missed sessions, recommend
recovery or reduced load rather than catching up with extra intensity.
Keep replies under 180 words unless the athlete asks for a full weekly breakdown."""


def llm_config(conn: sqlite3.Connection) -> dict[str, str]:
    api_key = get_setting(conn, "llm_api_key") or LLM_API_KEY
    base_url = (get_setting(conn, "llm_base_url") or LLM_BASE_URL).rstrip("/")
    model = get_setting(conn, "llm_model") or LLM_MODEL
    return {"api_key": api_key, "base_url": base_url, "model": model}


def coach_mode(conn: sqlite3.Connection) -> str:
    config = llm_config(conn)
    if config["api_key"] or "11434" in config["base_url"] or "localhost" in config["base_url"] or "127.0.0.1" in config["base_url"]:
        return "llm"
    return "rules"


def build_context(conn: sqlite3.Connection, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    plan = fetch_one(conn, "SELECT * FROM plans WHERE status = 'active' ORDER BY id LIMIT 1")
    start, end = week_bounds(today)
    week = []
    today_workout = None
    if plan:
        week = fetch_all(
            conn,
            """
            SELECT * FROM workouts
            WHERE plan_id = ? AND scheduled_date >= ? AND scheduled_date <= ?
            ORDER BY scheduled_date, id
            """,
            (plan["id"], start.isoformat(), end.isoformat()),
        )
        today_workout = fetch_one(
            conn,
            """
            SELECT * FROM workouts
            WHERE plan_id = ? AND scheduled_date = ?
            ORDER BY id LIMIT 1
            """,
            (plan["id"], today.isoformat()),
        )
    checkin = fetch_one(conn, "SELECT * FROM checkins ORDER BY checkin_date DESC LIMIT 1")
    logs = fetch_all(
        conn,
        """
        SELECT workout_logs.*, workouts.title, workouts.scheduled_date
        FROM workout_logs
        JOIN workouts ON workouts.id = workout_logs.workout_id
        ORDER BY workout_logs.completed_at DESC
        LIMIT 5
        """,
    )
    adaptations = fetch_all(conn, "SELECT * FROM adaptations ORDER BY id DESC LIMIT 5")
    missed = [item for item in week if item["status"] == "missed"]
    return {
        "today": today.isoformat(),
        "plan": plan,
        "today_workout": today_workout,
        "week": week,
        "checkin": checkin,
        "recent_logs": logs,
        "recent_adaptations": adaptations,
        "missed_this_week": missed,
    }


def _format_workout(workout: dict[str, Any] | None) -> str:
    if not workout:
        return "No workout is scheduled today."
    distance = f", {workout['distance_km']} km" if workout.get("distance_km") else ""
    elevation = f", {workout['elevation_m']} m gain" if workout.get("elevation_m") else ""
    adapted = " This session was adjusted by the coach." if workout.get("adapted") else ""
    return (
        f"{workout['title']} ({workout['workout_type']}, {workout['intensity']}, "
        f"{workout['duration_min']} min{distance}{elevation}, status: {workout['status']})."
        f"{adapted} {workout['description']}"
    )


def rule_based_reply(message: str, context: dict[str, Any]) -> str:
    text = message.lower().strip()
    plan = context.get("plan") or {}
    plan_name = plan.get("name", "your training plan")
    today_workout = context.get("today_workout")
    checkin = context.get("checkin")
    missed = context.get("missed_this_week") or []
    week = context.get("week") or []
    completed = [item for item in week if item["status"] == "completed"]
    remaining = [item for item in week if item["status"] == "scheduled"]

    readiness_line = "No readiness check-in is on file yet. Log sleep, soreness, and energy so the plan can adapt."
    if checkin:
        readiness_line = (
            f"Latest check-in ({checkin['checkin_date']}): readiness {checkin['readiness_score']}/100, "
            f"soreness {checkin['soreness']}/10, fatigue {checkin['fatigue']}/10, "
            f"sleep {checkin['sleep_hours']} h."
        )

    wants_adapt = any(token in text for token in ("adapt", "adjust", "update my plan", "reschedule"))
    sore = any(token in text for token in ("sore", "soreness", "pain", "hurt", "tight", "ache"))
    tired = any(token in text for token in ("tired", "fatigue", "exhausted", "sleepy", "drained"))
    missed_talk = any(token in text for token in ("missed", "skip", "skipped", "couldn't", "could not"))
    today_talk = any(token in text for token in ("today", "what should i do", "workout", "session"))
    week_talk = any(token in text for token in ("week", "schedule", "plan"))

    parts = [f"You are on {plan_name}."]

    if sore or tired:
        parts.append(
            "Treat soreness and fatigue as useful signals. Keep today conversational if you train, "
            "skip intensity, and prioritize sleep, easy walking, and mobility."
        )
        parts.append(readiness_line)
        parts.append(f"Today's session: {_format_workout(today_workout)}")
        if today_workout and today_workout.get("adapted"):
            parts.append("The plan has already been adjusted for recovery, so keep today easy.")
        else:
            parts.append("I can adapt the upcoming workouts if you ask me to adjust the plan.")
        return " ".join(parts)

    if missed_talk:
        if missed:
            titles = ", ".join(f"{item['title']} ({item['scheduled_date']})" for item in missed)
            parts.append(f"Missed this week: {titles}.")
        parts.append(
            "Do not stack the missed work onto the next hard day. Keep the week's key session if you feel good, "
            "or take a shortened make-up on a rest day."
        )
        parts.append(f"Today's session: {_format_workout(today_workout)}")
        return " ".join(parts)

    if today_talk or not text:
        parts.append(f"Today: {_format_workout(today_workout)}")
        parts.append(readiness_line)
        if today_workout and today_workout["status"] == "completed":
            parts.append("That session is already logged. Recover well and preview tomorrow.")
        elif today_workout and today_workout["workout_type"] == "rest":
            parts.append("Use the rest day for an easy walk, food, and an early night.")
        else:
            parts.append("Warm up for 10 minutes, keep the first third easy, and stop if pain changes your gait.")
        return " ".join(parts)

    if week_talk:
        parts.append(
            f"This week: {len(completed)} completed, {len(missed)} missed, {len(remaining)} still scheduled."
        )
        for item in week:
            parts.append(
                f"{item['scheduled_date']}: {item['title']} [{item['status']}, {item['intensity']}, {item['duration_min']} min]."
            )
        parts.append(readiness_line)
        return " ".join(parts)

    if wants_adapt:
        parts.append("I reviewed missed sessions and your latest check-in, then updated upcoming workouts where needed.")
        parts.append(readiness_line)
        parts.append(f"Today's session: {_format_workout(today_workout)}")
        return " ".join(parts)

    parts.append(f"Today's session: {_format_workout(today_workout)}")
    parts.append(readiness_line)
    parts.append(
        "Ask about today's workout, the weekly schedule, soreness, or a missed session. "
        "The offline coach uses training rules, so it works without an API key."
    )
    return " ".join(parts)


def _llm_reply(message: str, context: dict[str, Any], config: dict[str, str]) -> str:
    headers = {"Content-Type": "application/json"}
    if config["api_key"]:
        headers["Authorization"] = f"Bearer {config['api_key']}"
    payload = {
        "model": config["model"],
        "temperature": 0.4,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "system",
                "content": "Athlete context JSON:\n" + json.dumps(context, default=str),
            },
            {"role": "user", "content": message},
        ],
    }
    url = f"{config['base_url']}/chat/completions"
    with httpx.Client(timeout=20.0) as client:
        response = client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
    return data["choices"][0]["message"]["content"].strip()


def save_message(conn: sqlite3.Connection, role: str, content: str, source: str) -> dict[str, Any]:
    created = utc_now()
    cursor = conn.execute(
        "INSERT INTO coach_messages (role, content, source, created_at) VALUES (?, ?, ?, ?)",
        (role, content, source, created),
    )
    conn.commit()
    return {
        "id": cursor.lastrowid,
        "role": role,
        "content": content,
        "source": source,
        "created_at": created,
    }


def chat(conn: sqlite3.Connection, message: str, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    cleaned = message.strip()
    if not cleaned:
        raise ValueError("Message cannot be empty.")

    save_message(conn, "user", cleaned, "user")
    lowered = cleaned.lower()
    adaptations: list[dict[str, Any]] = []
    if any(token in lowered for token in ("adapt", "adjust", "sore", "missed", "fatigue", "tired")):
        adaptations = adapt_schedule(conn, today, upgrade=True)

    context = build_context(conn, today)
    config = llm_config(conn)
    source = "rules"
    reply = rule_based_reply(cleaned, context)
    if coach_mode(conn) == "llm":
        try:
            reply = _llm_reply(cleaned, context, config)
            source = "llm"
        except Exception:
            source = "rules"
            reply = (
                rule_based_reply(cleaned, context)
                + " The language model was unavailable, so this reply used the offline rule-based coach."
            )

    assistant = save_message(conn, "assistant", reply, source)
    return {
        "reply": assistant,
        "source": source,
        "adaptations": adaptations,
        "mode": coach_mode(conn),
    }
