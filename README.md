# meeting-notes-to-tasks

Local meeting audio or transcript processing that turns raw discussions into a concise summary, recorded decisions, and action items with owners and ISO due dates.

## Progress

- Backend complete: schemas, relative-date resolver, `faster-whisper` adapter, pluggable LLM / deterministic extractor with repair retry, Markdown/CSV exporters, and FastAPI service.
- Added evaluation script (`eval/run_eval.py`), pytest suite (`tests/`), and GitHub Actions CI (`.github/workflows/ci.yml`).

Next: React + Vite frontend (`frontend/`) and final README polish with measured eval metrics.
