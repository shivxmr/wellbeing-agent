# Wellbeing Agent

Empathetic chat + a tiny actionable plan, grounded in curated wellbeing content.

- **Backend**: FastAPI + LangGraph workflow
- **LLM**: Google Gemini (free tier)
- **Logging**: Supabase Postgres (free tier) + local JSON log file
- **UI**: Next.js (beautiful single-page chat)

## Run (Docker, recommended)

```bash
# 1) Configure env vars
cp .env.example .env.local

# 2) Start everything (UI + API)
docker compose up --build
```

Then open:
- UI: `http://127.0.0.1:3000`
- API docs: `http://127.0.0.1:8000/docs`

> Before the first run: create the Supabase table by applying `db/migrations/001_create_wellbeing_agent.sql` (details below).

---

## What you can do

- Chat with the agent in the web UI (or via the API).
- Get **1–2 small, achievable actions** for the day ahead (time-bounded, low-risk).
- Provide preferences:
  - `time_budget_min` (minutes available)
  - `focus_tags` (e.g., `sleep`, `stress`)
  - `constraints` (e.g., `no intense exercise`)
- See “right panel” details in the UI:
  - latest plan (grounded to content ids)
  - reflection signals (sentiment + themes)
  - content refs used for grounding
- Safety: crisis/self-harm detection triggers an immediate safe response and disables planning.

---

## Screenshots

### Web UI

![Wellbeing Agent UI (chat + plan)](screenshots/ui-screenshot-1.png)

![Wellbeing Agent UI (preferences + details panel)](screenshots/ui-screenshot-2.png)

### Supabase logging table

![Supabase event log table](screenshots/supabase-db.png)

---

## Architecture

### High-level components

```mermaid
flowchart LR
  subgraph Browser["User Browser"]
    UI["Next.js UI (Chat page)"]
  end

  subgraph Web["Next.js Server"]
    Proxy["/api/respond (proxy route)"]
  end

  subgraph API["FastAPI Service"]
    WF["LangGraph workflow\nsafety → reflect → retrieve → plan → reply → validate"]
    Content["wellbeing_content.json\n(10 curated items)"]
    LogFile["wellbeing-agent.log\n(JSONL)"]
  end

  DB["Supabase Postgres\npublic.&quot;wellbeing-agent&quot; (event log)"]
  LLM["Gemini API"]

  UI --> Proxy
  Proxy -->|HTTP| WF
  WF --> Content
  WF --> DB
  WF --> LogFile
  WF -->|best-effort calls| LLM
```

### Request flow

```mermaid
sequenceDiagram
  participant UI as Next.js UI
  participant API as FastAPI
  participant DB as Supabase
  participant LLM as Gemini

  UI->>API: POST /v1/wellbeing/respond\n(messages, preferences)
  API->>DB: run_started + message_in events
  API->>API: safety_check (latest user msg)

  alt Crisis detected
    API->>DB: step_finished (crisis) + message_out + run_finished
    API-->>UI: crisis reply (plan=null)
  else Normal
    API->>LLM: reflect (themes) [optional]
    API->>API: retrieve_content (deterministic)
    API->>LLM: plan (JSON) [optional]
    API->>LLM: reply (text) [optional]
    API->>API: validate/guardrails
    API->>DB: step_finished + message_out + run_finished
    API-->>UI: reply + plan + reflection + content_refs
  end
```

### Workflow graph

```mermaid
stateDiagram-v2
  [*] --> safety_check
  safety_check --> crisis: crisis
  safety_check --> reflect: ok
  crisis --> [*]
  reflect --> retrieve_content
  retrieve_content --> plan
  plan --> reply
  reply --> validate
  validate --> [*]
```

---

## Curated wellbeing content (`wellbeing_content.json`)

The agent grounds its plans in `wellbeing_content.json`. Each entry looks like:

```json
{
  "id": "unique-id",
  "title": "Short title",
  "summary": "1–2 sentence summary",
  "tags": ["sleep", "stress"],
  "body": "The actual steps/ritual text"
}
```

Notes:
- The repo currently includes **10 curated items**.
- Add more items freely — retrieval loads the file at startup and automatically uses new entries.

---

## Supabase setup (single safe table)

This app only writes to a single table:

- `public."wellbeing-agent"`

It is an **append-only event log** (runs, steps, messages) so you can reconstruct what happened for any session/run.

### 1) Create a Supabase project
- Create a new project in Supabase (free tier is fine).
- Copy:
  - Project URL → `SUPABASE_URL`
  - Service role key → `SUPABASE_SERVICE_KEY` (server-side only; never expose in the browser)

### 2) Apply the migration

Open Supabase Dashboard → SQL Editor → New query → paste the contents of:
- `db/migrations/001_create_wellbeing_agent.sql`

Run it once. This creates the `public."wellbeing-agent"` table and enables RLS.

### 3) Verify the table exists

In Supabase SQL editor:

```sql
select
  event_type,
  step_name,
  status,
  created_at
from public."wellbeing-agent"
order by created_at desc
limit 50;
```

### Table shape (diagram)

```mermaid
erDiagram
  WELLBEING_AGENT {
    uuid id PK
    timestamptz created_at
    uuid session_id
    uuid run_id
    text request_id
    text event_type
    text step_name
    text status
    jsonb payload
  }
```

Actual table name: `public."wellbeing-agent"`.

---

## Configuration

Copy `.env.example` → `.env.local` and fill the required values.

Required:
- `SUPABASE_URL`
- `SUPABASE_SERVICE_KEY`
- `GEMINI_API_KEY`

Common optional knobs:
- `GEMINI_MODEL` (default: `models/gemini-2.0-flash`)
- `LLM_TIMEOUT_S`, `LLM_MAX_RETRIES`
- `WELLBEING_SUPABASE_TABLE` (default: `wellbeing-agent`)
- `LOG_FILE` (default: `wellbeing-agent.log`)
- `MAX_REQUEST_BYTES` (default: `200000`)
- `WELLBEING_CONTENT_PATH` (default: `wellbeing_content.json`)

---

## Local development (no Docker)

### Backend (FastAPI)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

uvicorn app.main:app --reload --port 8000
```

- API docs: `http://127.0.0.1:8000/docs`
- Logs: `wellbeing-agent.log` (JSON lines)

### Frontend (Next.js)

```bash
cd frontend
npm install
BACKEND_URL=http://127.0.0.1:8000 npm run dev
```

Open:
- `http://127.0.0.1:3000`

---

## API usage

### `GET /healthz`

```bash
curl -s http://127.0.0.1:8000/healthz
```

### `POST /v1/wellbeing/respond`

```bash
curl -s http://127.0.0.1:8000/v1/wellbeing/respond \
  -H 'Content-Type: application/json' \
  -d '{
    "messages": [{"role":"user","content":"I have been stressed and sleeping badly."}],
    "preferences": {"time_budget_min": 10, "focus_tags": ["sleep","stress"], "constraints": ["no intense exercise"]}
  }' | jq
```

Response includes:
- `reply` (empathetic text)
- `plan.actions` (1–2 actions)
- `reflection` (sentiment + themes)
- `content_refs` (which content ids were used)
- `session_id`, `run_id`

---

## Observability

### Local log file

By default, app logs go to:
- `wellbeing-agent.log` (gitignored)

Override with:
- `LOG_FILE=/path/to/file.log`

### Supabase event log

Each request writes structured events:
- session started/continued
- messages in/out
- per-step start/finish (including degraded status if Gemini is rate-limited)

---

## Safety behavior

The API checks the **latest user message** for crisis/self-harm phrases. If triggered:
- returns a safe resource-oriented message
- sets `plan = null`
- marks `safety.is_crisis = true`

This is intentionally conservative and designed to avoid generating unsafe instructions.

---

## Testing

```bash
source .venv/bin/activate
pytest -q
```

The suite covers:
- API contract shape
- deterministic retrieval behavior
- crisis safety behavior
- constraint handling (e.g., “no exercise”)

---

## Troubleshooting

### `Workflow not initialized (missing GEMINI_API_KEY?)`
- Set `GEMINI_API_KEY` in `.env.local` and restart.

### Supabase inserts failing / no events in the DB
- Confirm `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` are correct.
- Confirm you applied `db/migrations/001_create_wellbeing_agent.sql`.
- Confirm the table name matches `WELLBEING_SUPABASE_TABLE` (default: `wellbeing-agent`).

### Gemini rate limit / quota errors
- The app will degrade safely (still returns a response + plan grounded in content).
- Check Supabase events (`status=degraded`) and `wellbeing-agent.log` for details.

---

## Production notes (if you deploy this)

- Restrict CORS (`allow_origins`) in `app/main.py`.
- Keep `SUPABASE_SERVICE_KEY` server-side only.
- Consider adding auth (API key/JWT) to the backend endpoint if exposed publicly.
- Consider log rotation for `wellbeing-agent.log` if running long-term.
