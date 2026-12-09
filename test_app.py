"""
test_app.py — Six Completed Automated Verification Tests for Personal Fitness Planner.
Run via:
    pytest -v
or directly via:
    python test_app.py
"""

import os
import tempfile

# Point FastAPI to an isolated temporary SQLite file before importing app
TEMP_DB = os.path.join(tempfile.gettempdir(), "test_personal_fitness_planner.db")
os.environ["FITNESS_DB_PATH"] = TEMP_DB

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from seed import seed_database  # noqa: E402

client = TestClient(app)


def setup_function():
    seed_database(db_path=TEMP_DB, force_reset=True)


# ---------------------------------------------------------------------------
# Test 1: Seeded records exist across all 4 required relational tables
# ---------------------------------------------------------------------------
def test_1_seeded_four_relational_tables():
    setup_function()
    res = client.get("/api/state/usr_beginner_01")
    assert res.status_code == 200
    data = res.json()

    assert data["preferences"]["user_id"] == "usr_beginner_01"
    assert data["preferences"]["equipment"] == "none"
    assert len(data["exercises"]) == 9
    assert len(data["workouts"]) >= 2
    assert len(data["sets"]) >= 5
    assert data["global_table_counts"]["preferences"] == 2


# ---------------------------------------------------------------------------
# Test 2: Choosing "No Equipment" excludes all dumbbell movements
# ---------------------------------------------------------------------------
def test_2_no_equipment_excludes_dumbbells():
    setup_function()
    # Update user preference to 'none'
    pref_res = client.put(
        "/api/preferences/usr_campus_club_01",
        json={"goal": "Bodyweight Campus Routine", "days": 3, "equipment": "none"},
        headers={"X-User-Id": "usr_campus_club_01"},
    )
    assert pref_res.status_code == 200

    # Query exercises with equipment=none filter
    ex_res = client.get("/api/exercises?equipment=none")
    assert ex_res.status_code == 200
    exercises = ex_res.json()["exercises"]
    assert len(exercises) > 0
    assert all(ex["equipment"] == "none" for ex in exercises)
    assert not any("dumbbell" in ex["name"].lower() for ex in exercises)

    # Verify logging a dumbbell exercise is blocked when user preference is 'none'
    bad_log = client.post(
        "/api/workouts",
        json={
            "user_id": "usr_campus_club_01",
            "date": "2026-12-09",
            "sets": [{"exercise_id": "ex_07", "reps": 10, "duration_seconds": 40}],
        },
        headers={"X-User-Id": "usr_campus_club_01"},
    )
    assert bad_log.status_code == 400
    assert "dumbbells" in bad_log.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Test 3: Weekly schedule enforces explicit Rest Days (1-6 active days max)
# ---------------------------------------------------------------------------
def test_3_rest_days_enforced():
    setup_function()
    # Attempting 7 active days (0 rest days) must be rejected by validation
    invalid_days = client.put(
        "/api/preferences/usr_beginner_01",
        json={"goal": "Train every day", "days": 7, "equipment": "none"},
        headers={"X-User-Id": "usr_beginner_01"},
    )
    assert invalid_days.status_code == 422

    # Setting 3 active days enforces 4 rest days
    valid_days = client.put(
        "/api/preferences/usr_beginner_01",
        json={"goal": "Balanced habit", "days": 3, "equipment": "none"},
        headers={"X-User-Id": "usr_beginner_01"},
    )
    assert valid_days.status_code == 200
    assert valid_days.json()["rest_days"] == 4


# ---------------------------------------------------------------------------
# Test 4: Backend validation rejects negative/empty sets & saves valid workouts
# ---------------------------------------------------------------------------
def test_4_workout_and_set_validation():
    setup_function()
    # Negative reps must fail with HTTP 422
    bad_reps = client.post(
        "/api/workouts",
        json={
            "user_id": "usr_beginner_01",
            "date": "2026-12-09",
            "sets": [{"exercise_id": "ex_01", "reps": -5, "duration_seconds": 30}],
        },
        headers={"X-User-Id": "usr_beginner_01"},
    )
    assert bad_reps.status_code == 422

    # Valid workout must succeed and persist in workouts + sets
    good_log = client.post(
        "/api/workouts",
        json={
            "user_id": "usr_beginner_01",
            "date": "2026-12-09",
            "sets": [{"exercise_id": "ex_01", "reps": 12, "duration_seconds": 45}],
        },
        headers={"X-User-Id": "usr_beginner_01"},
    )
    assert good_log.status_code == 201
    created_id = good_log.json()["workout"]["id"]

    state = client.get("/api/state/usr_beginner_01").json()
    assert any(w["id"] == created_id for w in state["workouts"])


# ---------------------------------------------------------------------------
# Test 5: Per-user record isolation & permission enforcement across user_ids
# ---------------------------------------------------------------------------
def test_5_user_isolation_and_permissions():
    setup_function()
    # usr_beginner_01 state must NOT leak usr_campus_club_01's workout 'wk_003'
    beginner_state = client.get("/api/state/usr_beginner_01").json()
    beginner_workout_ids = [w["id"] for w in beginner_state["workouts"]]
    assert "wk_003" not in beginner_workout_ids

    # usr_beginner_01 cannot overwrite usr_campus_club_01's preferences
    forbidden_put = client.put(
        "/api/preferences/usr_campus_club_01",
        json={"goal": "Hacked goal", "days": 2, "equipment": "none"},
        headers={"X-User-Id": "usr_beginner_01"},
    )
    assert forbidden_put.status_code == 403

    # usr_beginner_01 cannot delete usr_campus_club_01's workout
    forbidden_del = client.delete(
        "/api/workouts/wk_003",
        headers={"X-User-Id": "usr_beginner_01"},
    )
    assert forbidden_del.status_code == 403


# ---------------------------------------------------------------------------
# Test 6: AI-assisted planner uses a clearly labelled mock & obeys equipment filter
# ---------------------------------------------------------------------------
def test_6_ai_assisted_planner_labelled_mock():
    setup_function()
    res = client.post(
        "/api/ai/suggest-plan",
        json={
            "user_id": "usr_beginner_01",
            "goal": "Beginner consistency",
            "days": 3,
            "equipment": "none",
        },
    )
    assert res.status_code == 200
    body = res.json()

    assert "LABELLED_MOCK" in body["ai_source_label"]
    assert body["active_days_count"] == 3
    assert body["rest_days_count"] == 4
    assert len(body["schedule"]) == 7

    for day_slot in body["schedule"]:
        if day_slot["type"] == "active":
            for item in day_slot["items"]:
                assert item["equipment"] == "none"


if __name__ == "__main__":
    tests = [
        test_1_seeded_four_relational_tables,
        test_2_no_equipment_excludes_dumbbells,
        test_3_rest_days_enforced,
        test_4_workout_and_set_validation,
        test_5_user_isolation_and_permissions,
        test_6_ai_assisted_planner_labelled_mock,
    ]
    print("Running 6 Verification Tests for Personal Fitness Planner...\n")
    for t in tests:
        t()
        print(f"  [PASS] {t.__name__}")
    print("\nAll 6 tests passed successfully!")
