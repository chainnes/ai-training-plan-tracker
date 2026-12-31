# AI Training Plan Tracker

Trail Desk is a full-stack MVP for tracking running, hiking, and fitness training plans. It keeps an adaptive weekly schedule, workout completion logs, readiness and fatigue check-ins, and an AI coach that can use a local LLM or API key. When no model is configured, a deterministic rule-based coach keeps the app fully usable offline with zero spend.

The sample data is synthetic. It includes an active mountain-prep block, a later 10K base plan, completion logs, missed-session history, and recent check-ins so the app is interactive on first launch.

## Features

- Adaptive weekly schedule for running, trail, hiking, strength, mobility, and rest
- Workout completion logs with duration, distance, elevation, RPE, and notes
- Daily readiness check-ins for sleep, soreness, fatigue, energy, and mood
- Automatic plan changes after missed sessions or high soreness
- Coach chat with OpenAI-compatible LLM support and an offline fallback
- Mobile-first HTML/CSS/vanilla JS UI with light and dark mode
- SQLite for local use and a Supabase/Postgres schema ready to apply

## Architecture

```
frontend/          Static Cloudflare Pages bundle (HTML, CSS, vanilla JS)
backend/           FastAPI API, adaptive engine, coach, seed data
  adaptive.py      Rule-based weekly adjustments
  coach.py         LLM client + deterministic fallback
  seed.py          Synthetic sample plans and logs
  database.py      SQLite schema and helpers
supabase/schema.sql  Postgres schema with RLS for a future hosted backend
tests/             Automated API and engine tests
```

Local runtime:

1. FastAPI serves the JSON API under `/api` and the static frontend.
2. SQLite stores plans, workouts, logs, check-ins, adaptations, and coach messages.
3. On startup the API seeds sample data if the database is empty, then reviews overdue sessions and readiness.
4. The coach calls `{LLM_BASE_URL}/chat/completions` when an API key or local base URL is set. If that call fails, the rule-based coach answers instead.

Adaptation rules:

- Overdue scheduled sessions are marked missed.
- One missed key session eases the next hard day and can place a shortened make-up on a nearby rest day.
- Two or more missed sessions in the current week convert remaining work to a deload.
- High soreness, high fatigue, or low readiness swaps the next quality session for recovery.
- Moderate soreness shortens and eases the next session.

## Setup

Python 3.12+ is required.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

Optional environment variables:

| Variable | Purpose |
| --- | --- |
| `DATABASE_PATH` | SQLite file path. Defaults to `data/tracker.db`. |
| `LLM_API_KEY` or `OPENAI_API_KEY` | API key for an OpenAI-compatible coach. |
| `LLM_BASE_URL` | Defaults to `https://api.openai.com/v1`. Use `http://127.0.0.1:11434/v1` for a local Ollama server. |
| `LLM_MODEL` | Defaults to `gpt-4o-mini`. |

You can also save the base URL, model, and API key from the Settings screen. The key is stored in local SQLite and is never returned in full by the API.

## Tests

```bash
source .venv/bin/activate
pytest
```

The suite covers health, sample data, workout logging, check-in adaptation, missed-session handling, the offline coach, plan activation, and static frontend serving.

## Cloudflare Pages

The `frontend/` directory is a static bundle.

1. Create a Pages project from this repository.
2. Set the build command to `exit 0`.
3. Set the build output directory to `frontend`.
4. If the API is hosted separately, set `window.TRAINING_API_BASE` in `frontend/config.js` to that API origin, for example `https://training-api.example.com`.

The FastAPI backend still needs a Python host. Pages serves the UI; it does not run SQLite or the coach.

## Supabase schema

`supabase/schema.sql` is the hosted Postgres version of the local model. It uses `timestamptz`, identity primary keys, foreign-key indexes, `user_id` ownership, Row Level Security, and explicit grants for the `authenticated` role.

Apply it in the Supabase SQL editor after Auth is enabled. The local MVP does not require a Supabase project.

## API overview

- `GET /api/health`
- `GET /api/dashboard`
- `GET /api/plans` and `POST /api/plans/{id}/activate`
- `GET /api/workouts` and `POST /api/workouts/{id}/complete|miss|skip`
- `GET /api/logs`
- `GET|POST /api/checkins`
- `POST /api/adapt`
- `GET|POST /api/coach/messages` and `/api/coach/chat`
- `GET|PUT /api/settings`
- `POST /api/reset`

## English-only sample content

All UI copy, seed plans, coach replies, and documentation in this repository are in English.

---

## Portfolio summary

**AI Training Plan Tracker** is listed on [charlenecordero.com/portfolio](https://charlenecordero.com/portfolio) under **Full-Stack Web Apps**.

An adaptive multi-sport weekly training planner that adjusts the week from recent sessions, recovery, and the next goal.

- **Portfolio status:** Concept
- **Live demo:** None published yet
- **Portfolio tags:** Web app, Training plans, Adaptive scheduling
- **Note:** The portfolio lists this project as a concept. Any code in this repository is an early prototype or related groundwork, not a finished product.

## Tech stack

- Web app
- Training plans
- Adaptive scheduling

## Usage

1. Run the backend and open the frontend.
2. Log sessions and recovery.
3. Review the adjusted weekly plan.

## Project structure

Top-level files and folders:

```
.github/
.gitignore
README.md
backend/
data/
frontend/
pytest.ini
requirements.txt
supabase/
tests/
```

## License

No license file is included yet. Until one is added, all rights are reserved by the author. Ask before reusing the code or content.

## Author

Charlene Cordero — [charlenecordero.com](https://charlenecordero.com) · [Portfolio](https://charlenecordero.com/portfolio) · GitHub [@chainnes](https://github.com/chainnes)
