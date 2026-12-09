# Personal Fitness Planner

**Personal Fitness Planner** is a full-stack web application built for **Beginner Adult Exercisers** and **Campus Fitness Clubs** to create a modest, editable weekly activity schedule from user preferences and record workout completion with explicit rest days.

---

## 1. Setup & Seed Instructions

### Prerequisites
- Python **3.10+** installed on Windows, macOS, or Linux.

### Step-by-Step Installation & Startup
1. Open a terminal inside the `personal-fitness-planner/` project folder:
   ```bash
   cd personal-fitness-planner
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Initialize and seed the SQLite database (`fitness.db`) with starter users, exercises, and sample workouts:
   ```bash
   python seed.py
   ```
4. Start the FastAPI server (which serves both the web frontend and REST API):
   ```bash
   fastapi dev main.py
   ```
   *(Alternatively: `uvicorn main:app --reload`)*
5. Open your browser to:
   - **Web Application:** `http://127.0.0.1:8000`
   - **Interactive API Docs (Swagger UI):** `http://127.0.0.1:8000/docs`

---

## 2. Database Schema, Preferences Storage & Permissions

### Relational Tables (`fitness.db`)
The backend stores records across the four required relational tables:
1. `preferences(user_id, goal, days, equipment)` — Stores each user's training goal, active workout days per week (`1–6`, enforcing `1–6` rest days), and equipment availability (`none` or `dumbbells`).
2. `exercises(id, name, equipment, instructions)` — Stores beginner-safe exercises tagged by required equipment (`none` or `dumbbells`).
3. `workouts(id, user_id, date)` — Stores completed workout session headers owned by a specific `user_id`.
4. `sets(workout_id, exercise_id, reps, duration_seconds)` — Stores individual exercise set completions linked via foreign keys to `workouts(id)` and `exercises(id)`.

*(An auxiliary `member_profiles(user_id, display_name)` table stores friendly display names for the Sign-In / Add Member switcher without altering the four core schema tables.)*

### Preferences Storage & Permissions Model
- **Server-Side Persistence:** User preferences are stored in SQLite (`preferences` table keyed by `user_id`) and validated through Pydantic (`PreferenceUpdate`) before any database write occurs.
- **Equipment Enforcement:** When a user selects `equipment = "none"`, the Exercise Library (`GET /api/exercises?equipment=none`), My Plan schedule builder, and Workout Logger (`POST /api/workouts`) automatically exclude all `dumbbells` movements and reject dumbbell logging attempts with `HTTP 400`.
- **Per-User Record Isolation & Ownership Checks:**
  - Read endpoints (`GET /api/state/{user_id}`) filter `preferences`, `workouts`, and `sets` strictly by `user_id` so beginner members and campus club members only view their own schedules and logs.
  - Mutation endpoints (`PUT /api/preferences/{user_id}`, `POST /api/workouts`, `DELETE /api/workouts/{workout_id}`) verify the acting `X-User-Id` request header against the target record's `user_id` and return `HTTP 403 Forbidden` if one member attempts to modify or delete another member's data.

---

## 3. AI-Assisted Feature Disclosure (Labelled Mock)

- **Implementation Status:** **Labelled Mock (`LABELLED_MOCK`)** — Deterministic Rule-Based Schedule Planner.
- **How It Works:** Clicking **"AI-Assisted Weekly Plan"** on the **My Plan** page invokes `POST /api/ai/suggest-plan`. Every response returns an explicit `ai_source_label` banner (`"LABELLED_MOCK (Deterministic Rule-Based Planner — No External API Key Required)"`) in the UI so users and evaluators can clearly distinguish deterministic rule-based recommendations from a live external LLM API. It selects beginner-appropriate exercises matching the user's `equipment` filter, spaces active sessions across the week, and inserts explicit **Rest & Active Recovery Days** for all remaining days.

---

## 4. Six Completed Verification Test Results

Run the automated test suite anytime using `python test_app.py` or `pytest -v`:

| Test # | Test Name | Verification Objective | Status |
| :--- | :--- | :--- | :--- |
| **Test 1** | `test_1_seeded_four_relational_tables` | Confirms `preferences`, `exercises`, `workouts`, and `sets` seed properly on startup. | **PASS** |
| **Test 2** | `test_2_no_equipment_excludes_dumbbells` | Confirms selecting `"none"` excludes all dumbbell exercises from listings and blocks dumbbell workout logs. | **PASS** |
| **Test 3** | `test_3_rest_days_enforced` | Confirms `days=3` schedules 4 explicit rest days and `days=7` (0 rest days) is rejected with `HTTP 422`. | **PASS** |
| **Test 4** | `test_4_workout_and_set_validation` | Confirms negative `reps` are rejected (`HTTP 422`) and valid completions save to `workouts` + `sets`. | **PASS** |
| **Test 5** | `test_5_user_isolation_and_permissions` | Confirms `usr_beginner_01` cannot view or modify `usr_campus_club_01` records (`HTTP 403`). | **PASS** |
| **Test 6** | `test_6_ai_assisted_planner_labelled_mock` | Confirms the AI planner displays its `LABELLED_MOCK` label and obeys equipment & rest-day rules. | **PASS** |

---

## 5. Viva Summary: How the App Achieves Its Core Outcome

> *"Build a modest editable activity schedule from user preferences and record completion, with rest days."*

1. **Modest Editable Schedule from Preferences:** Users save `goal`, `days` (`1–6`), and `equipment` (`none` or `dumbbells`) in `preferences`. The weekly planner generates a realistic 7-day schedule where users can edit exercises, swap active/rest days, or apply the labelled AI-assisted split.
2. **Explicit Rest Days:** Pydantic validation caps active workout days at `6` per week (`1 <= days <= 6`), guaranteeing at least `1` to `6` dedicated **Rest & Recovery Days** every week.
3. **Completion Recording:** Clicking **"Complete & Log Day"** on My Plan or submitting the **Workout Log** form validates `reps` and `duration_seconds`, writes relational records into `workouts` and `sets`, and immediately updates charts and consistency metrics on the **Progress** page.
