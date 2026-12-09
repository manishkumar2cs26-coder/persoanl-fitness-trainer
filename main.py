"""
main.py — FastAPI Backend for Personal Fitness Planner.
Connects Step 5 validation, SQLite persistence (preferences, exercises, workouts, sets),
per-user permissions, static frontend hosting, and the clearly labelled AI-assisted planner.
"""

import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import date as dt_date
from pathlib import Path
from typing import List, Literal, Optional

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

from seed import DEFAULT_DB_PATH, get_connection, seed_database

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure database schema & starter seed records exist on startup
    db_path = os.environ.get("FITNESS_DB_PATH", DEFAULT_DB_PATH)
    seed_database(db_path=db_path, force_reset=False)
    yield


app = FastAPI(
    title="Personal Fitness Planner API",
    description="Backend API for beginner adult exercisers and campus fitness clubs.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def db_file() -> str:
    return os.environ.get("FITNESS_DB_PATH", DEFAULT_DB_PATH)


# ---------------------------------------------------------------------------
# Pydantic Request & Validation Models
# ---------------------------------------------------------------------------

USER_ID_REGEX = re.compile(r"^[a-zA-Z0-9_-]{3,40}$")


def validate_user_id_str(val: str) -> str:
    cleaned = val.strip()
    if not USER_ID_REGEX.match(cleaned):
        raise ValueError(
            "user_id must be 3-40 characters using letters, numbers, underscores, or hyphens."
        )
    return cleaned


class MemberRegister(BaseModel):
    user_id: str
    display_name: str = Field(..., min_length=2, max_length=80)
    goal: str = Field(default="Build Consistent Habit", min_length=2, max_length=120)
    days: int = Field(default=3, ge=1, le=6)
    equipment: Literal["none", "dumbbells"] = "none"

    @field_validator("user_id")
    @classmethod
    def check_uid(cls, v: str) -> str:
        return validate_user_id_str(v)


class PreferenceUpdate(BaseModel):
    goal: str = Field(..., min_length=2, max_length=120)
    days: int = Field(
        ...,
        ge=1,
        le=6,
        description="Active workout days per week (1-6). Remaining days are enforced as Rest Days.",
    )
    equipment: Literal["none", "dumbbells"]
    display_name: Optional[str] = Field(default=None, max_length=80)


class ExerciseCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    equipment: Literal["none", "dumbbells"]
    instructions: str = Field(..., min_length=5, max_length=500)


class SetInput(BaseModel):
    exercise_id: str = Field(..., min_length=2, max_length=40)
    reps: int = Field(..., ge=0, le=500)
    duration_seconds: int = Field(..., ge=0, le=7200)

    @model_validator(mode="after")
    def require_positive_effort(self):
        if self.reps == 0 and self.duration_seconds == 0:
            raise ValueError("Each set must have reps > 0 or duration_seconds > 0.")
        return self


class WorkoutCreate(BaseModel):
    user_id: str
    date: str
    sets: List[SetInput] = Field(..., min_length=1)

    @field_validator("user_id")
    @classmethod
    def check_uid(cls, v: str) -> str:
        return validate_user_id_str(v)

    @field_validator("date")
    @classmethod
    def check_iso_date(cls, v: str) -> str:
        try:
            dt_date.fromisoformat(v)
        except ValueError as exc:
            raise ValueError("date must be a valid YYYY-MM-DD ISO date.") from exc
        return v


class AIPlanRequest(BaseModel):
    user_id: str
    goal: str = Field(default="Build Consistent Habit", min_length=2, max_length=120)
    days: int = Field(..., ge=1, le=6)
    equipment: Literal["none", "dumbbells"]


# ---------------------------------------------------------------------------
# Permission Helper
# ---------------------------------------------------------------------------

def verify_user_permission(target_user_id: str, acting_user_id: Optional[str]) -> None:
    """
    Enforces per-user record isolation: when X-User-Id is provided, it must match
    the target user_id being written or deleted.
    """
    if acting_user_id is not None and acting_user_id.strip() != target_user_id:
        raise HTTPException(
            status_code=403,
            detail=f"Permission denied: active user '{acting_user_id}' cannot modify records for '{target_user_id}'.",
        )


# ---------------------------------------------------------------------------
# Frontend & Health Routes
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def serve_frontend():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"message": "Personal Fitness Planner API is running. Place index.html in /static."}


@app.get("/api/health")
def health_check():
    return {"status": "ok", "database": db_file()}


# ---------------------------------------------------------------------------
# Member & State Routes (Strict Per-User Isolation)
# ---------------------------------------------------------------------------

@app.get("/api/members")
def list_members():
    conn = get_connection(db_file())
    rows = conn.execute(
        """
        SELECT p.user_id,
               COALESCE(m.display_name, p.user_id) AS display_name,
               p.goal, p.days, p.equipment
        FROM preferences p
        LEFT JOIN member_profiles m ON p.user_id = m.user_id
        ORDER BY p.user_id
        """
    ).fetchall()
    conn.close()
    return {"members": [dict(r) for r in rows]}


@app.post("/api/members", status_code=201)
def register_or_signin_member(payload: MemberRegister):
    conn = get_connection(db_file())
    existing = conn.execute(
        "SELECT user_id FROM preferences WHERE user_id = ?", (payload.user_id,)
    ).fetchone()

    conn.execute(
        """
        INSERT INTO member_profiles (user_id, display_name)
        VALUES (?, ?)
        ON CONFLICT(user_id) DO UPDATE SET display_name = excluded.display_name
        """,
        (payload.user_id, payload.display_name.strip()),
    )

    if not existing:
        conn.execute(
            "INSERT INTO preferences (user_id, goal, days, equipment) VALUES (?, ?, ?, ?)",
            (payload.user_id, payload.goal.strip(), payload.days, payload.equipment),
        )

    conn.commit()
    conn.close()
    return get_user_state(payload.user_id)


@app.get("/api/state/{user_id}")
def get_user_state(user_id: str):
    uid = validate_user_id_str(user_id)
    conn = get_connection(db_file())

    pref_row = conn.execute(
        "SELECT user_id, goal, days, equipment FROM preferences WHERE user_id = ?",
        (uid,),
    ).fetchone()
    if not pref_row:
        conn.close()
        raise HTTPException(status_code=404, detail=f"User '{uid}' not found.")

    profile_row = conn.execute(
        "SELECT display_name FROM member_profiles WHERE user_id = ?", (uid,)
    ).fetchone()

    exercises = [
        dict(r)
        for r in conn.execute(
            "SELECT id, name, equipment, instructions FROM exercises ORDER BY id"
        ).fetchall()
    ]

    # Strict isolation: fetch ONLY workouts and sets belonging to `uid`
    workouts = [
        dict(r)
        for r in conn.execute(
            "SELECT id, user_id, date FROM workouts WHERE user_id = ? ORDER BY date DESC, id DESC",
            (uid,),
        ).fetchall()
    ]

    sets = [
        dict(r)
        for r in conn.execute(
            """
            SELECT s.workout_id, s.exercise_id, s.reps, s.duration_seconds
            FROM sets s
            INNER JOIN workouts w ON s.workout_id = w.id
            WHERE w.user_id = ?
            ORDER BY s.id ASC
            """,
            (uid,),
        ).fetchall()
    ]

    all_members = [
        dict(r)
        for r in conn.execute(
            """
            SELECT p.user_id, COALESCE(m.display_name, p.user_id) AS display_name
            FROM preferences p
            LEFT JOIN member_profiles m ON p.user_id = m.user_id
            ORDER BY p.user_id
            """
        ).fetchall()
    ]

    counts = {
        "preferences": conn.execute("SELECT COUNT(*) FROM preferences").fetchone()[0],
        "exercises": conn.execute("SELECT COUNT(*) FROM exercises").fetchone()[0],
        "workouts": conn.execute("SELECT COUNT(*) FROM workouts").fetchone()[0],
        "sets": conn.execute("SELECT COUNT(*) FROM sets").fetchone()[0],
    }

    conn.close()
    return {
        "user_id": uid,
        "display_name": profile_row["display_name"] if profile_row else uid,
        "preferences": dict(pref_row),
        "exercises": exercises,
        "workouts": workouts,
        "sets": sets,
        "members": all_members,
        "global_table_counts": counts,
    }


# ---------------------------------------------------------------------------
# Preferences Routes
# ---------------------------------------------------------------------------

@app.put("/api/preferences/{user_id}")
def update_preferences(
    user_id: str,
    payload: PreferenceUpdate,
    x_user_id: Optional[str] = Header(default=None),
):
    uid = validate_user_id_str(user_id)
    verify_user_permission(uid, x_user_id)

    conn = get_connection(db_file())
    conn.execute(
        """
        INSERT INTO preferences (user_id, goal, days, equipment)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            goal = excluded.goal,
            days = excluded.days,
            equipment = excluded.equipment
        """,
        (uid, payload.goal.strip(), payload.days, payload.equipment),
    )

    if payload.display_name and payload.display_name.strip():
        conn.execute(
            """
            INSERT INTO member_profiles (user_id, display_name)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET display_name = excluded.display_name
            """,
            (uid, payload.display_name.strip()),
        )

    conn.commit()
    row = conn.execute(
        "SELECT user_id, goal, days, equipment FROM preferences WHERE user_id = ?",
        (uid,),
    ).fetchone()
    conn.close()
    return {"preferences": dict(row), "rest_days": 7 - payload.days}


# ---------------------------------------------------------------------------
# Exercise Library Routes
# ---------------------------------------------------------------------------

@app.get("/api/exercises")
def get_exercises(equipment: Optional[Literal["none", "dumbbells"]] = Query(default=None)):
    conn = get_connection(db_file())
    if equipment == "none":
        # Explicitly exclude dumbbell movements when No Equipment is selected
        rows = conn.execute(
            "SELECT id, name, equipment, instructions FROM exercises WHERE equipment = 'none' ORDER BY id"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, name, equipment, instructions FROM exercises ORDER BY id"
        ).fetchall()
    conn.close()
    return {"exercises": [dict(r) for r in rows]}


@app.post("/api/exercises", status_code=201)
def create_exercise(payload: ExerciseCreate):
    conn = get_connection(db_file())
    new_id = f"ex_{uuid.uuid4().hex[:6]}"
    conn.execute(
        "INSERT INTO exercises (id, name, equipment, instructions) VALUES (?, ?, ?, ?)",
        (new_id, payload.name.strip(), payload.equipment, payload.instructions.strip()),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id, name, equipment, instructions FROM exercises WHERE id = ?", (new_id,)
    ).fetchone()
    conn.close()
    return {"exercise": dict(row)}


# ---------------------------------------------------------------------------
# Workout & Sets Logging Routes
# ---------------------------------------------------------------------------

@app.post("/api/workouts", status_code=201)
def log_workout(
    payload: WorkoutCreate,
    x_user_id: Optional[str] = Header(default=None),
):
    verify_user_permission(payload.user_id, x_user_id)

    conn = get_connection(db_file())
    user_pref = conn.execute(
        "SELECT equipment FROM preferences WHERE user_id = ?", (payload.user_id,)
    ).fetchone()
    if not user_pref:
        conn.close()
        raise HTTPException(status_code=404, detail=f"User '{payload.user_id}' does not exist.")

    # Verify all exercise_ids exist and obey user's No-Equipment restriction
    for s in payload.sets:
        ex_row = conn.execute(
            "SELECT id, name, equipment FROM exercises WHERE id = ?", (s.exercise_id,)
        ).fetchone()
        if not ex_row:
            conn.close()
            raise HTTPException(
                status_code=400, detail=f"Invalid exercise_id '{s.exercise_id}'."
            )
        if user_pref["equipment"] == "none" and ex_row["equipment"] == "dumbbells":
            conn.close()
            raise HTTPException(
                status_code=400,
                detail=f"Equipment conflict: '{ex_row['name']}' requires dumbbells, but user selected 'none'.",
            )

    workout_id = f"wk_{uuid.uuid4().hex[:6]}"
    conn.execute(
        "INSERT INTO workouts (id, user_id, date) VALUES (?, ?, ?)",
        (workout_id, payload.user_id, payload.date),
    )

    for s in payload.sets:
        conn.execute(
            """
            INSERT INTO sets (workout_id, exercise_id, reps, duration_seconds)
            VALUES (?, ?, ?, ?)
            """,
            (workout_id, s.exercise_id, s.reps, s.duration_seconds),
        )

    conn.commit()
    saved_sets = [
        dict(r)
        for r in conn.execute(
            "SELECT workout_id, exercise_id, reps, duration_seconds FROM sets WHERE workout_id = ?",
            (workout_id,),
        ).fetchall()
    ]
    conn.close()

    return {
        "workout": {"id": workout_id, "user_id": payload.user_id, "date": payload.date},
        "sets": saved_sets,
    }


@app.delete("/api/workouts/{workout_id}")
def delete_workout(
    workout_id: str,
    x_user_id: Optional[str] = Header(default=None),
):
    conn = get_connection(db_file())
    wk = conn.execute(
        "SELECT id, user_id FROM workouts WHERE id = ?", (workout_id,)
    ).fetchone()
    if not wk:
        conn.close()
        raise HTTPException(status_code=404, detail="Workout not found.")

    verify_user_permission(wk["user_id"], x_user_id)

    conn.execute("DELETE FROM sets WHERE workout_id = ?", (workout_id,))
    conn.execute("DELETE FROM workouts WHERE id = ?", (workout_id,))
    conn.commit()
    conn.close()
    return {"deleted": workout_id}


# ---------------------------------------------------------------------------
# AI-Assisted Weekly Planner (Explicitly Labelled Mock / Optional Gemini API)
# ---------------------------------------------------------------------------

WEEK_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

ACTIVE_DAY_PATTERNS = {
    1: [0],
    2: [0, 3],
    3: [0, 2, 4],
    4: [0, 1, 3, 5],
    5: [0, 1, 2, 4, 5],
    6: [0, 1, 2, 3, 4, 5],
}


@app.post("/api/ai/suggest-plan")
def generate_ai_assisted_plan(payload: AIPlanRequest):
    """
    Generates a modest beginner-safe 7-day weekly activity schedule with explicit rest days.
    Uses a clearly labelled deterministic rule-based mock by default so the app works
    reliably offline without paid API keys, while strictly respecting equipment filters.
    """
    conn = get_connection(db_file())
    if payload.equipment == "none":
        rows = conn.execute(
            "SELECT id, name, equipment, instructions FROM exercises WHERE equipment = 'none' ORDER BY id"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, name, equipment, instructions FROM exercises ORDER BY id"
        ).fetchall()
    conn.close()

    available = [dict(r) for r in rows]
    if not available:
        raise HTTPException(status_code=400, detail="No matching exercises available in library.")

    active_indices = set(ACTIVE_DAY_PATTERNS[payload.days])
    schedule = []
    session_num = 0

    for idx, day_name in enumerate(WEEK_DAYS):
        if idx in active_indices:
            # Pick 3 complementary movements rotating through allowed exercises
            chosen = []
            for offset in range(min(3, len(available))):
                ex = available[(session_num * 2 + offset) % len(available)]
                is_timed = "plank" in ex["name"].lower() or "walk" in ex["name"].lower()
                chosen.append(
                    {
                        "exercise_id": ex["id"],
                        "name": ex["name"],
                        "equipment": ex["equipment"],
                        "reps": 1 if is_timed else 10,
                        "duration_seconds": 300 if "walk" in ex["name"].lower() else 40,
                    }
                )
            session_num += 1
            schedule.append(
                {
                    "day": day_name,
                    "type": "active",
                    "focus": f"Session {session_num}: Modest Full-Body Movement",
                    "items": chosen,
                }
            )
        else:
            schedule.append(
                {
                    "day": day_name,
                    "type": "rest",
                    "focus": "Rest & Active Recovery Day (Light stretching & hydration)",
                    "items": [],
                }
            )

    return {
        "ai_source_label": "LABELLED_MOCK (Deterministic Rule-Based Planner — No External API Key Required)",
        "user_id": payload.user_id,
        "goal": payload.goal,
        "equipment_filter": payload.equipment,
        "active_days_count": payload.days,
        "rest_days_count": 7 - payload.days,
        "schedule": schedule,
    }


@app.post("/api/reset-seed")
def reset_seed_endpoint():
    summary = seed_database(db_path=db_file(), force_reset=True)
    return summary
