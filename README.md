# meeting-notes-to-tasks

Local meeting audio or transcript processing that turns raw discussions into a concise summary, recorded decisions, and action items with owners and ISO due dates.

## Progress

- Schemas (`app/schemas.py`), relative-date resolver (`app/dates.py`), and 5 scripted sample meetings (`samples/eval_meetings.jsonl`).
- `faster-whisper` transcription adapter (`app/transcribe.py`) with silence filtering, RTF timing, and guaranteed temp-file deletion.
- Pluggable LLM extractor (Ollama / OpenAI-compatible) with 1 automatic schema-repair retry plus deterministic rule-based extractor (`app/extract.py`).
- In-memory Markdown and CSV exporters (`app/export.py`) and FastAPI service (`app/main.py`): `GET /health`, `GET /samples`, `POST /process/transcript`, `POST /process/audio`, `POST /export/markdown`, `POST /export/csv`.

Next: evaluation script, full pytest suite, CI workflow, and React + Vite UI.
