"""
seed.py — Database schema initialization and starter seed data for Personal Fitness Planner.
Implements the exact 4 relational tables required by the specification:
  1. preferences(user_id, goal, days, equipment)
  2. exercises(id, name, equipment, instructions)
  3. workouts(id, user_id, date)
  4. sets(workout_id, exercise_id, reps, duration_seconds)
Plus lightweight member_profiles(user_id, display_name) for the Sign-In / Add Member switcher.
"""

import os
import sqlite3

DEFAULT_DB_PATH = os.environ.get("FITNESS_DB_PATH", "fitness.db")


def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS member_profiles (
            user_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS preferences (
            user_id TEXT PRIMARY KEY,
            goal TEXT NOT NULL,
            days INTEGER NOT NULL CHECK(days >= 1 AND days <= 6),
            equipment TEXT NOT NULL CHECK(equipment IN ('none', 'dumbbells'))
        );

        CREATE TABLE IF NOT EXISTS exercises (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            equipment TEXT NOT NULL CHECK(equipment IN ('none', 'dumbbells')),
            instructions TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS workouts (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            date TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workout_id TEXT NOT NULL,
            exercise_id TEXT NOT NULL,
            reps INTEGER NOT NULL CHECK(reps >= 0),
            duration_seconds INTEGER NOT NULL CHECK(duration_seconds >= 0),
            FOREIGN KEY (workout_id) REFERENCES workouts(id) ON DELETE CASCADE,
            FOREIGN KEY (exercise_id) REFERENCES exercises(id) ON DELETE RESTRICT
        );
        """
    )
    conn.commit()


def seed_database(db_path: str = DEFAULT_DB_PATH, force_reset: bool = True) -> dict:
    conn = get_connection(db_path)
    init_schema(conn)

    if not force_reset:
        existing = conn.execute("SELECT COUNT(*) AS cnt FROM exercises").fetchone()["cnt"]
        if existing > 0:
            conn.close()
            return {"status": "already_seeded"}

    # Clear tables in foreign-key safe order
    conn.executescript(
        """
        DELETE FROM sets;
        DELETE FROM workouts;
        DELETE FROM exercises;
        DELETE FROM preferences;
        DELETE FROM member_profiles;
        """
    )

    # 1. Seed Member Profiles & Preferences (Beginner Adult + Campus Fitness Club)
    members = [
        ("usr_beginner_01", "Alex Rivera (Beginner Adult)"),
        ("usr_campus_club_01", "Maya Lin (Campus Fitness Club)"),
    ]
    conn.executemany(
        "INSERT INTO member_profiles (user_id, display_name) VALUES (?, ?)",
        members,
    )

    preferences = [
        ("usr_beginner_01", "Build a consistent 3-day habit with rest days", 3, "none"),
        ("usr_campus_club_01", "Campus club strength & stamina routine", 4, "dumbbells"),
    ]
    conn.executemany(
        "INSERT INTO preferences (user_id, goal, days, equipment) VALUES (?, ?, ?, ?)",
        preferences,
    )

    # 2. Seed Exercises (6 No-Equipment + 3 Dumbbell movements)
    exercises = [
        (
            "ex_01",
            "Bodyweight Squats",
            "none",
            "Stand with feet shoulder-width apart, brace your core, sit hips back until thighs are parallel, and press through heels to stand.",
        ),
        (
            "ex_02",
            "Incline Push-Ups",
            "none",
            "Place hands shoulder-width apart on a sturdy bench or wall, keep body in a straight line, lower chest with control, and press back up.",
        ),
        (
            "ex_03",
            "Glute Bridges",
            "none",
            "Lie on your back with knees bent and feet flat, squeeze glutes to lift hips until shoulders-to-knees form a straight line, pause, and lower.",
        ),
        (
            "ex_04",
            "Forearm Plank",
            "none",
            "Rest on forearms and toes with elbows under shoulders, engage abs and glutes without letting hips sag, and breathe steadily.",
        ),
        (
            "ex_05",
            "Bird-Dog Core Hold",
            "none",
            "Start on hands and knees, extend opposite arm and leg slowly while keeping hips level, hold 2 seconds, and switch sides.",
        ),
        (
            "ex_06",
            "Brisk Campus Loop Walk",
            "none",
            "Walk at a steady, conversational pace swinging arms naturally to build aerobic base without joint strain.",
        ),
        (
            "ex_07",
            "Dumbbell Goblet Squat",
            "dumbbells",
            "Hold one dumbbell vertically against your chest with both hands, keep chest tall, squat between knees, and drive up.",
        ),
        (
            "ex_08",
            "Dumbbell Overhead Press",
            "dumbbells",
            "Hold dumbbells at shoulder height with palms facing forward, brace core, press overhead until arms are straight, and lower slowly.",
        ),
        (
            "ex_09",
            "Dumbbell Bent-Over Row",
            "dumbbells",
            "Hinge forward at the hips with a flat back, pull dumbbells toward your lower ribs squeezing shoulder blades, then lower with control.",
        ),
    ]
    conn.executemany(
        "INSERT INTO exercises (id, name, equipment, instructions) VALUES (?, ?, ?, ?)",
        exercises,
    )

    # 3. Seed Sample Workouts & Sets for both users
    workouts = [
        ("wk_001", "usr_beginner_01", "2026-12-07"),
        ("wk_002", "usr_beginner_01", "2026-12-09"),
        ("wk_003", "usr_campus_club_01", "2026-12-08"),
    ]
    conn.executemany(
        "INSERT INTO workouts (id, user_id, date) VALUES (?, ?, ?)",
        workouts,
    )

    sets = [
        ("wk_001", "ex_01", 12, 45),
        ("wk_001", "ex_02", 10, 40),
        ("wk_001", "ex_04", 1, 30),
        ("wk_002", "ex_03", 15, 45),
        ("wk_002", "ex_05", 10, 50),
        ("wk_002", "ex_06", 1, 900),
        ("wk_003", "ex_07", 12, 50),
        ("wk_003", "ex_08", 10, 45),
        ("wk_003", "ex_09", 12, 45),
    ]
    conn.executemany(
        "INSERT INTO sets (workout_id, exercise_id, reps, duration_seconds) VALUES (?, ?, ?, ?)",
        sets,
    )

    conn.commit()
    conn.close()
    return {
        "status": "seeded",
        "preferences": len(preferences),
        "exercises": len(exercises),
        "workouts": len(workouts),
        "sets": len(sets),
    }


if __name__ == "__main__":
    result = seed_database(force_reset=True)
    print(f"Database '{DEFAULT_DB_PATH}' successfully seeded:", result)
