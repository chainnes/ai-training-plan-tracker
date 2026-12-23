"""FastAPI application for the AI Training Plan Tracker."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.adaptive import adapt_schedule, mark_overdue_missed, readiness_score, week_bounds
from backend.coach import build_context, chat, coach_mode, llm_config
from backend import config
from backend.config import FRONTEND_DIR
from backend.database import connect, fetch_all, fetch_one, init_db, set_setting, utc_now
from backend.seed import reset_and_seed, seed_if_empty

@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    Path(config.DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = get_conn()
    try:
        adapt_schedule(conn, date.today())
    finally:
        conn.close()
    yield


app = FastAPI(title="AI Training Plan Tracker", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class WorkoutCompleteIn(BaseModel):
    actual_duration_min: int | None = Field(default=None, ge=0, le=600)
    actual_distance_km: float | None = Field(default=None, ge=0, le=200)
    actual_elevation_m: int | None = Field(default=None, ge=0, le=10000)
    rpe: int | None = Field(default=None, ge=1, le=10)
    notes: str = ""


class CheckinIn(BaseModel):
    sleep_hours: float = Field(ge=0, le=16)
    sleep_quality: int = Field(ge=1, le=5)
    soreness: int = Field(ge=0, le=10)
    fatigue: int = Field(ge=0, le=10)
    energy: int = Field(ge=0, le=10)
    mood: int = Field(ge=1, le=10)
    notes: str = ""
    checkin_date: str | None = None


class CoachChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class SettingsIn(BaseModel):
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str | None = None
    clear_api_key: bool = False


def resolve_today(today: str | None) -> date:
    if today:
        try:
            return date.fromisoformat(today)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="today must be YYYY-MM-DD") from exc
    return date.today()


def get_conn():
    conn = connect(config.DATABASE_PATH)
    init_db(conn)
    seed_if_empty(conn)
    return conn


def active_plan(conn) -> dict[str, Any] | None:
    return fetch_one(conn, "SELECT * FROM plans WHERE status = 'active' ORDER BY id LIMIT 1")


def workout_or_404(conn, workout_id: int) -> dict[str, Any]:
    workout = fetch_one(conn, "SELECT * FROM workouts WHERE id = ?", (workout_id,))
    if not workout:
        raise HTTPException(status_code=404, detail="Workout not found")
    return workout


def serialize_workout(row: dict[str, Any], log: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = dict(row)
    payload["adapted"] = bool(row.get("adapted"))
    payload["log"] = log
    return payload


def dashboard_payload(conn, today: date) -> dict[str, Any]:
    plan = active_plan(conn)
    start, end = week_bounds(today)
    week: list[dict[str, Any]] = []
    today_workout = None
    if plan:
        rows = fetch_all(
            conn,
            """
            SELECT * FROM workouts
            WHERE plan_id = ? AND scheduled_date >= ? AND scheduled_date <= ?
            ORDER BY scheduled_date, id
            """,
            (plan["id"], start.isoformat(), end.isoformat()),
        )
        logs = {
            item["workout_id"]: item
            for item in fetch_all(
                conn,
                """
                SELECT workout_logs.* FROM workout_logs
                JOIN workouts ON workouts.id = workout_logs.workout_id
                WHERE workouts.plan_id = ?
                """,
                (plan["id"],),
            )
        }
        week = [serialize_workout(row, logs.get(row["id"])) for row in rows]
        today_workout = next((item for item in week if item["scheduled_date"] == today.isoformat()), None)

    checkin = fetch_one(conn, "SELECT * FROM checkins ORDER BY checkin_date DESC LIMIT 1")
    adaptations = fetch_all(conn, "SELECT * FROM adaptations ORDER BY id DESC LIMIT 8")
    completed = [item for item in week if item["status"] == "completed" and item["workout_type"] != "rest"]
    missed = [item for item in week if item["status"] == "missed"]
    remaining = [item for item in week if item["status"] == "scheduled" and item["workout_type"] != "rest"]
    planned_minutes = sum(item["duration_min"] or 0 for item in week)
    completed_minutes = sum((item.get("log") or {}).get("actual_duration_min") or item["duration_min"] or 0 for item in completed)
    config = llm_config(conn)
    return {
        "today": today.isoformat(),
        "plan": plan,
        "today_workout": today_workout,
        "week": week,
        "week_start": start.isoformat(),
        "week_end": end.isoformat(),
        "latest_checkin": checkin,
        "today_checkin": fetch_one(conn, "SELECT * FROM checkins WHERE checkin_date = ?", (today.isoformat(),)),
        "recent_adaptations": adaptations,
        "week_stats": {
            "completed": len(completed),
            "missed": len(missed),
            "remaining": len(remaining),
            "planned_minutes": planned_minutes,
            "completed_minutes": completed_minutes,
        },
        "coach_mode": coach_mode(conn),
        "llm_configured": bool(config["api_key"] or coach_mode(conn) == "llm"),
    }


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "ai-training-plan-tracker"}


@app.get("/api/dashboard")
def dashboard(today: str | None = Query(default=None)) -> dict[str, Any]:
    current = resolve_today(today)
    conn = get_conn()
    try:
        mark_overdue_missed(conn, current)
        conn.commit()
        return dashboard_payload(conn, current)
    finally:
        conn.close()


@app.get("/api/plans")
def list_plans() -> dict[str, Any]:
    conn = get_conn()
    try:
        plans = fetch_all(conn, "SELECT * FROM plans ORDER BY id")
        for plan in plans:
            counts = fetch_one(
                conn,
                """
                SELECT
                  COUNT(*) AS total,
                  SUM(CASE WHEN status = 'completed' AND workout_type != 'rest' THEN 1 ELSE 0 END) AS completed
                FROM workouts WHERE plan_id = ?
                """,
                (plan["id"],),
            )
            plan["workout_count"] = counts["total"] if counts else 0
            plan["completed_count"] = counts["completed"] if counts else 0
        return {"plans": plans}
    finally:
        conn.close()


@app.get("/api/plans/{plan_id}")
def get_plan(plan_id: int) -> dict[str, Any]:
    conn = get_conn()
    try:
        plan = fetch_one(conn, "SELECT * FROM plans WHERE id = ?", (plan_id,))
        if not plan:
            raise HTTPException(status_code=404, detail="Plan not found")
        workouts = fetch_all(
            conn,
            "SELECT * FROM workouts WHERE plan_id = ? ORDER BY scheduled_date, id",
            (plan_id,),
        )
        return {"plan": plan, "workouts": [serialize_workout(row) for row in workouts]}
    finally:
        conn.close()


@app.post("/api/plans/{plan_id}/activate")
def activate_plan(plan_id: int, today: str | None = Query(default=None)) -> dict[str, Any]:
    conn = get_conn()
    try:
        plan = fetch_one(conn, "SELECT * FROM plans WHERE id = ?", (plan_id,))
        if not plan:
            raise HTTPException(status_code=404, detail="Plan not found")
        conn.execute("UPDATE plans SET status = 'planned' WHERE status = 'active'")
        conn.execute("UPDATE plans SET status = 'active' WHERE id = ?", (plan_id,))
        conn.commit()
        current = resolve_today(today)
        return dashboard_payload(conn, current)
    finally:
        conn.close()


@app.get("/api/workouts")
def list_workouts(
    start: str | None = None,
    end: str | None = None,
    plan_id: int | None = None,
) -> dict[str, Any]:
    conn = get_conn()
    try:
        sql = "SELECT * FROM workouts WHERE 1=1"
        params: list[Any] = []
        if plan_id is not None:
            sql += " AND plan_id = ?"
            params.append(plan_id)
        elif active_plan(conn):
            sql += " AND plan_id = ?"
            params.append(active_plan(conn)["id"])
        if start:
            sql += " AND scheduled_date >= ?"
            params.append(start)
        if end:
            sql += " AND scheduled_date <= ?"
            params.append(end)
        sql += " ORDER BY scheduled_date, id"
        rows = fetch_all(conn, sql, tuple(params))
        return {"workouts": [serialize_workout(row) for row in rows]}
    finally:
        conn.close()


@app.get("/api/workouts/{workout_id}")
def get_workout(workout_id: int) -> dict[str, Any]:
    conn = get_conn()
    try:
        workout = workout_or_404(conn, workout_id)
        log = fetch_one(conn, "SELECT * FROM workout_logs WHERE workout_id = ?", (workout_id,))
        return serialize_workout(workout, log)
    finally:
        conn.close()


@app.post("/api/workouts/{workout_id}/complete")
def complete_workout(workout_id: int, payload: WorkoutCompleteIn, today: str | None = Query(default=None)) -> dict[str, Any]:
    conn = get_conn()
    try:
        workout = workout_or_404(conn, workout_id)
        if workout["workout_type"] == "rest":
            raise HTTPException(status_code=400, detail="Rest days do not need a completion log")
        conn.execute("UPDATE workouts SET status = 'completed' WHERE id = ?", (workout_id,))
        conn.execute("DELETE FROM workout_logs WHERE workout_id = ?", (workout_id,))
        conn.execute(
            """
            INSERT INTO workout_logs (
                workout_id, completed_at, actual_duration_min, actual_distance_km, actual_elevation_m, rpe, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                workout_id,
                utc_now(),
                payload.actual_duration_min if payload.actual_duration_min is not None else workout["duration_min"],
                payload.actual_distance_km if payload.actual_distance_km is not None else workout["distance_km"],
                payload.actual_elevation_m if payload.actual_elevation_m is not None else workout["elevation_m"],
                payload.rpe,
                payload.notes.strip(),
            ),
        )
        conn.commit()
        current = resolve_today(today)
        log = fetch_one(conn, "SELECT * FROM workout_logs WHERE workout_id = ?", (workout_id,))
        updated = workout_or_404(conn, workout_id)
        return {"workout": serialize_workout(updated, log), "dashboard": dashboard_payload(conn, current)}
    finally:
        conn.close()


@app.post("/api/workouts/{workout_id}/miss")
def miss_workout(workout_id: int, today: str | None = Query(default=None)) -> dict[str, Any]:
    conn = get_conn()
    try:
        workout = workout_or_404(conn, workout_id)
        conn.execute("UPDATE workouts SET status = 'missed' WHERE id = ?", (workout_id,))
        conn.commit()
        current = resolve_today(today)
        adaptations = adapt_schedule(conn, current, upgrade=True)
        return {
            "workout": serialize_workout(workout_or_404(conn, workout_id)),
            "adaptations": adaptations,
            "dashboard": dashboard_payload(conn, current),
        }
    finally:
        conn.close()


@app.post("/api/workouts/{workout_id}/skip")
def skip_workout(workout_id: int, today: str | None = Query(default=None)) -> dict[str, Any]:
    conn = get_conn()
    try:
        workout_or_404(conn, workout_id)
        conn.execute("UPDATE workouts SET status = 'skipped' WHERE id = ?", (workout_id,))
        conn.commit()
        current = resolve_today(today)
        adaptations = adapt_schedule(conn, current, upgrade=True)
        return {
            "workout": serialize_workout(workout_or_404(conn, workout_id)),
            "adaptations": adaptations,
            "dashboard": dashboard_payload(conn, current),
        }
    finally:
        conn.close()


@app.get("/api/logs")
def list_logs() -> dict[str, Any]:
    conn = get_conn()
    try:
        logs = fetch_all(
            conn,
            """
            SELECT workout_logs.*, workouts.title, workouts.scheduled_date, workouts.workout_type, workouts.plan_id
            FROM workout_logs
            JOIN workouts ON workouts.id = workout_logs.workout_id
            ORDER BY workouts.scheduled_date DESC, workout_logs.id DESC
            """,
        )
        return {"logs": logs}
    finally:
        conn.close()


@app.get("/api/checkins")
def list_checkins() -> dict[str, Any]:
    conn = get_conn()
    try:
        return {"checkins": fetch_all(conn, "SELECT * FROM checkins ORDER BY checkin_date DESC")}
    finally:
        conn.close()


@app.post("/api/checkins")
def create_checkin(payload: CheckinIn, today: str | None = Query(default=None)) -> dict[str, Any]:
    current = resolve_today(today)
    checkin_date = payload.checkin_date or current.isoformat()
    try:
        date.fromisoformat(checkin_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="checkin_date must be YYYY-MM-DD") from exc
    score = readiness_score(
        payload.sleep_hours,
        payload.sleep_quality,
        payload.soreness,
        payload.fatigue,
        payload.energy,
    )
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO checkins (
                checkin_date, sleep_hours, sleep_quality, soreness, fatigue, energy, mood, notes, readiness_score, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(checkin_date) DO UPDATE SET
                sleep_hours = excluded.sleep_hours,
                sleep_quality = excluded.sleep_quality,
                soreness = excluded.soreness,
                fatigue = excluded.fatigue,
                energy = excluded.energy,
                mood = excluded.mood,
                notes = excluded.notes,
                readiness_score = excluded.readiness_score,
                created_at = excluded.created_at
            """,
            (
                checkin_date,
                payload.sleep_hours,
                payload.sleep_quality,
                payload.soreness,
                payload.fatigue,
                payload.energy,
                payload.mood,
                payload.notes.strip(),
                score,
                utc_now(),
            ),
        )
        conn.commit()
        adaptations = adapt_schedule(conn, current, upgrade=True)
        checkin = fetch_one(conn, "SELECT * FROM checkins WHERE checkin_date = ?", (checkin_date,))
        return {"checkin": checkin, "adaptations": adaptations, "dashboard": dashboard_payload(conn, current)}
    finally:
        conn.close()


@app.post("/api/adapt")
def run_adaptation(today: str | None = Query(default=None)) -> dict[str, Any]:
    current = resolve_today(today)
    conn = get_conn()
    try:
        adaptations = adapt_schedule(conn, current, upgrade=True)
        return {"adaptations": adaptations, "dashboard": dashboard_payload(conn, current)}
    finally:
        conn.close()


@app.get("/api/adaptations")
def list_adaptations() -> dict[str, Any]:
    conn = get_conn()
    try:
        return {"adaptations": fetch_all(conn, "SELECT * FROM adaptations ORDER BY id DESC")}
    finally:
        conn.close()


@app.get("/api/coach/messages")
def coach_messages() -> dict[str, Any]:
    conn = get_conn()
    try:
        return {
            "messages": fetch_all(conn, "SELECT * FROM coach_messages ORDER BY id ASC"),
            "mode": coach_mode(conn),
        }
    finally:
        conn.close()


@app.post("/api/coach/chat")
def coach_chat(payload: CoachChatIn, today: str | None = Query(default=None)) -> dict[str, Any]:
    conn = get_conn()
    try:
        result = chat(conn, payload.message, resolve_today(today))
        result["context"] = {
            "today_workout": build_context(conn, resolve_today(today)).get("today_workout"),
        }
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@app.get("/api/settings")
def read_settings() -> dict[str, Any]:
    conn = get_conn()
    try:
        config = llm_config(conn)
        key = config["api_key"]
        masked = ""
        if key:
            masked = f"{key[:3]}...{key[-2:]}" if len(key) > 6 else "********"
        return {
            "llm_base_url": config["base_url"],
            "llm_model": config["model"],
            "llm_api_key_set": bool(key),
            "llm_api_key_masked": masked,
            "coach_mode": coach_mode(conn),
        }
    finally:
        conn.close()


@app.put("/api/settings")
def update_settings(payload: SettingsIn) -> dict[str, Any]:
    conn = get_conn()
    try:
        if payload.clear_api_key:
            set_setting(conn, "llm_api_key", "")
        elif payload.llm_api_key is not None and payload.llm_api_key.strip():
            set_setting(conn, "llm_api_key", payload.llm_api_key.strip())
        if payload.llm_base_url is not None:
            set_setting(conn, "llm_base_url", payload.llm_base_url.strip())
        if payload.llm_model is not None:
            set_setting(conn, "llm_model", payload.llm_model.strip())
        conn.commit()
        return read_settings()
    finally:
        conn.close()


@app.post("/api/reset")
def reset_sample_data(today: str | None = Query(default=None)) -> dict[str, Any]:
    current = resolve_today(today)
    conn = get_conn()
    try:
        reset_and_seed(conn, today=current)
        adapt_schedule(conn, current)
        return dashboard_payload(conn, current)
    finally:
        conn.close()


if FRONTEND_DIR.exists():
    assets_dir = FRONTEND_DIR
    app.mount("/css", StaticFiles(directory=FRONTEND_DIR / "css"), name="css")
    app.mount("/js", StaticFiles(directory=FRONTEND_DIR / "js"), name="js")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")

    @app.get("/config.js")
    def config_js() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "config.js")
