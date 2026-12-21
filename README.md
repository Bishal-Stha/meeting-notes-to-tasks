# meeting-notes-to-tasks

Turn meeting transcripts or local audio recordings into a short summary, recorded decisions, and action items with owners and ISO due dates (`YYYY-MM-DD`).

Exports download cleanly as Markdown (ready for Notion or GitHub issues) or CSV, generated strictly in memory.

## Privacy

- Processing runs locally on your machine unless you explicitly configure an external OpenAI-compatible endpoint.
- Uploaded audio files are written to a temporary file for transcription and deleted immediately in a `try/finally` block, whether transcription succeeds or fails.
- No audio files, private meeting transcripts, or exported notes are stored or committed. All five built-in samples in `samples/eval_meetings.jsonl` are scripted examples.

## How it works

1. **Input:** Paste/upload a transcript (`POST /process/transcript`) or upload audio (`POST /process/audio`).
2. **Transcription (`app/transcribe.py`):** Uses `faster-whisper` with `no_speech_prob` silence filtering, segment timestamps, and real-time factor timing (`audio_seconds / elapsed_seconds`).
3. **Date resolution (`app/dates.py`):** Resolves concrete phrases (`today`, `EOD`, `tomorrow`, `this Friday`, `next Monday`, `by Friday`, `Dec 22`, `2026-12-16`) against the meeting date. Vague phrases like `"next week"` stay `null` and produce a warning instead of inventing a date.
4. **Extraction (`app/extract.py`):**
   - **Deterministic (default):** Rule-based extractor grounded strictly in transcript lines (`owner="unassigned"` when no owner is named, empty list when no tasks were committed, request + confirmation deduplication).
   - **Pluggable LLM (Ollama / OpenAI-compatible):** Validates JSON output against strict Pydantic models (`app/schemas.py`), runs **1 automatic repair retry** on validation error, and falls back gracefully with a warning if extraction still fails.
5. **Review & export:** Edit tasks, owners, or due dates in the React UI and export Markdown or CSV (`app/export.py`).

## Evaluation (5 scripted sample meetings)

Run with `python eval/run_eval.py` (outputs saved to `eval/results.json` and `eval/results.txt`).

| Meeting | Gold Tasks | Predicted | Matched | Owner Acc | Date Acc | Decisions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `sprint-planning` | 3 | 3 | 3 | 3/3 | 3/3 | 2/2 |
| `messy-product-sync` | 3 | 3 | 3 | 3/3 | 3/3 | 1/1 |
| `club-event-planning` | 3 | 3 | 3 | 3/3 | 3/3 | 2/2 |
| `no-action-items-check` | 0 | 0 | 0 | n/a | n/a | n/a |
| `bug-triage` | 3 | 3 | 3 | 3/3 | 3/3 | 2/2 |

Overall (deterministic extractor):

- Action-item precision: **100.0%** (12/12)
- Action-item recall: **100.0%** (12/12)
- Owner accuracy: **100.0%**
- Date accuracy: **100.0%**
- Decision recall: **100.0%**
- Hallucinated tasks on no-action-items meeting: **0**

> **Honest scope note:** Whisper (`faster-whisper`) is wired and ready, but model weights were **not** downloaded onto `/` (limited root disk space). The evaluation above ran offline on the 5 scripted sample transcripts using the deterministic extractor. Unscripted real-world speech will be noisier; point `EXTRACTION_PROVIDER` at a local Ollama model or OpenAI-compatible API when you want LLM-based extraction, and configure `WHISPER_MODEL_DIR` (or `WHISPER_ALLOW_DOWNLOAD=true`) for live audio transcription.

## Quickstart

### 1. Backend API

```bash
python -m pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Endpoints:

- `GET /health` — readiness status
- `GET /samples` — 5 scripted sample meetings
- `POST /process/transcript` — parse transcript and extract structured notes
- `POST /process/audio` — transcribe audio with `faster-whisper`, extract notes, delete temp file
- `POST /export/markdown` — downloadable Markdown summary and task table
- `POST /export/csv` — downloadable CSV of action items

### 2. Tests and eval

```bash
pytest -v --cov=app --cov-report=term-missing
python eval/run_eval.py
```

Latest local test run: **32 passed** in `0.72s` (**91%** coverage across `app/`).

### 3. Frontend UI

```bash
cd frontend
pnpm install
pnpm run dev
```

Vite proxies `/api` requests to `http://127.0.0.1:8000`. Production build:

```bash
cd frontend && pnpm run build
```

## Deployment

- **Live Frontend (Vercel):** https://meeting-notes-to-tasks-ui.vercel.app
- **Browser Demo Mode:** When deployed without `VITE_API_URL` (or if the backend is unreachable), the frontend automatically runs in **Demo Mode (Browser Extractor)** via `frontend/src/demoBackend.js`, providing all 5 sample meetings, deterministic transcript-to-task extraction with relative date resolution, an editable task table, and client-side Markdown/CSV downloads.
- **Frontend (`frontend/` on Vercel):**
  - Root directory: `frontend`
  - Build command: `pnpm run build` (output: `dist`)
  - Environment variable: set `VITE_API_URL` to your deployed backend URL (e.g. `https://meeting-notes-to-tasks-api.onrender.com`). Without `VITE_API_URL`, it defaults to `/api` for local Vite dev proxy and falls back to Browser Demo Mode on non-localhost hosts.
  - `frontend/vercel.json` provides SPA rewrite fallback to `/index.html`.
- **Backend (`render.yaml` on Render / `railway.toml` on Railway):**
  - Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
  - Health check path: `/health`
  - Set `ALLOWED_ORIGINS` to your Vercel frontend origin (e.g. `https://meeting-notes-to-tasks-ui.vercel.app`).
  - Optional LLM env vars: `EXTRACTION_PROVIDER` (`deterministic` default, `ollama`, or `openai`), `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OPENAI_API_KEY`, `OPENAI_MODEL`.

## Repo layout

```text
app/            FastAPI routes, schemas, dates, Whisper adapter, extractor, exporters
eval/           Evaluation harness and saved JSON/text results
frontend/       React + Vite UI (samples, editable task table, Markdown/CSV downloads)
samples/        5 scripted sample meetings with ground-truth labels
tests/          Unit and API tests (dates, extraction, repair retry, Whisper adapter, exports)
.github/        CI workflow (pytest, eval, frontend build, sole-README check)
```
