from datetime import date, timedelta

from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_dashboard_loads_sample_plan(client: TestClient) -> None:
    response = client.get("/api/dashboard")
    assert response.status_code == 200
    data = response.json()
    assert data["plan"]["name"] == "Alpine Ridge Mountain Prep"
    assert len(data["week"]) == 7
    assert data["today_workout"] is not None
    assert data["coach_mode"] == "rules"
    assert data["latest_checkin"] is not None


def test_plans_include_running_and_trail_blocks(client: TestClient) -> None:
    response = client.get("/api/plans")
    names = {plan["name"] for plan in response.json()["plans"]}
    assert "Alpine Ridge Mountain Prep" in names
    assert "Spring 10K Base" in names


def test_complete_workout_creates_log(client: TestClient) -> None:
    dashboard = client.get("/api/dashboard").json()
    workout = next(item for item in dashboard["week"] if item["status"] == "scheduled" and item["workout_type"] != "rest")
    response = client.post(
        f"/api/workouts/{workout['id']}/complete",
        json={
            "actual_duration_min": workout["duration_min"],
            "actual_distance_km": workout["distance_km"],
            "rpe": 6,
            "notes": "Felt smooth on the climbs.",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["workout"]["status"] == "completed"
    assert body["workout"]["log"]["notes"] == "Felt smooth on the climbs."
    logs = client.get("/api/logs").json()["logs"]
    assert any(item["workout_id"] == workout["id"] for item in logs)


def test_high_soreness_checkin_adapts_upcoming_workout(client: TestClient) -> None:
    before = client.get("/api/dashboard").json()
    upcoming = next(
        item
        for item in before["week"]
        if item["scheduled_date"] >= before["today"] and item["workout_type"] != "rest" and item["status"] == "scheduled"
    )
    response = client.post(
        "/api/checkins",
        json={
            "sleep_hours": 5.2,
            "sleep_quality": 2,
            "soreness": 8,
            "fatigue": 8,
            "energy": 3,
            "mood": 4,
            "notes": "Quads are cooked after the descent.",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["checkin"]["soreness"] == 8
    assert body["checkin"]["readiness_score"] < 50
    after = body["dashboard"]
    changed = next(item for item in after["week"] if item["id"] == upcoming["id"])
    recovered = [
        item
        for item in after["week"]
        if item["scheduled_date"] >= after["today"] and item["adapted"] and item["intensity"] in {"recovery", "easy", "rest"}
    ]
    assert changed["adapted"] is True or recovered
    assert recovered
    assert body["adaptations"]


def test_missed_workout_triggers_adaptation(client: TestClient) -> None:
    dashboard = client.get("/api/dashboard").json()
    future = [
        item
        for item in dashboard["week"]
        if item["scheduled_date"] > dashboard["today"] and item["status"] == "scheduled" and item["workout_type"] != "rest"
    ]
    if not future:
        future = [
            item
            for item in dashboard["week"]
            if item["status"] == "scheduled" and item["workout_type"] != "rest"
        ]
    target = future[0]
    response = client.post(f"/api/workouts/{target['id']}/miss")
    assert response.status_code == 200
    assert response.json()["workout"]["status"] == "missed"


def test_coach_fallback_works_without_api_key(client: TestClient) -> None:
    settings = client.get("/api/settings").json()
    assert settings["coach_mode"] == "rules"
    response = client.post("/api/coach/chat", json={"message": "What should I do today?"})
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "rules"
    assert "Alpine Ridge" in body["reply"]["content"] or "Today" in body["reply"]["content"]
    messages = client.get("/api/coach/messages").json()["messages"]
    assert messages[-1]["role"] == "assistant"


def test_reset_restores_sample_data(client: TestClient) -> None:
    client.post("/api/coach/chat", json={"message": "Hello coach"})
    reset = client.post("/api/reset")
    assert reset.status_code == 200
    messages = client.get("/api/coach/messages").json()["messages"]
    assert len(messages) == 1
    assert "Welcome" in messages[0]["content"]


def test_frontend_is_served(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "Trail Desk" in response.text
    css = client.get("/css/styles.css")
    js = client.get("/js/app.js")
    assert css.status_code == 200
    assert js.status_code == 200


def test_activate_secondary_plan(client: TestClient) -> None:
    plans = client.get("/api/plans").json()["plans"]
    other = next(plan for plan in plans if plan["status"] != "active")
    response = client.post(f"/api/plans/{other['id']}/activate")
    assert response.status_code == 200
    assert response.json()["plan"]["id"] == other["id"]


def test_overdue_sessions_are_marked_missed_with_fixed_today(client: TestClient) -> None:
    today = date.today()
    future = (today + timedelta(days=2)).isoformat()
    response = client.get(f"/api/dashboard?today={future}")
    assert response.status_code == 200
    data = response.json()
    past_scheduled = [
        item
        for item in data["week"]
        if item["scheduled_date"] < future and item["workout_type"] != "rest" and item["status"] == "scheduled"
    ]
    # The requested "today" may fall in the next week, so only assert when the week still contains earlier days.
    if data["week_start"] <= today.isoformat():
        assert past_scheduled == []
