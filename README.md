# meeting-notes-to-tasks

Local meeting audio or transcript processing that turns raw discussions into a concise summary, recorded decisions, and action items with owners and ISO due dates.

## Progress

- Strict Pydantic schemas (`app/schemas.py`) and relative-date resolver (`app/dates.py`).
- Five scripted sample meetings with ground-truth labels (`samples/eval_meetings.jsonl`).
- Real `faster-whisper` transcription adapter (`app/transcribe.py`) with silence filtering (`no_speech_prob`), real-time factor timing (`audio_seconds / elapsed_seconds`), and guaranteed temp-file deletion.
- Pluggable LLM extractor (`app/extract.py`, Ollama and OpenAI-compatible hooks) with strict schema validation, 1 automatic repair retry, and graceful fallback — plus a deterministic rule-based extractor grounded strictly in transcript lines.

Next: Markdown/CSV exporters and FastAPI endpoints.
