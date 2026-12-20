# meeting-notes-to-tasks

Local meeting audio or transcript processing that turns raw discussions into a concise summary, recorded decisions, and action items with owners and ISO due dates.

## Progress

- Strict Pydantic schemas (`app/schemas.py`) for timestamped segments, action items, meeting notes, and API payloads.
- Relative-date resolver (`app/dates.py`) supporting ISO dates, month/day, `today`/`EOD`, `tomorrow`, `this <weekday>`, `next <weekday>`, and `by <weekday>` anchored to the meeting date while leaving vague phrases like `"next week"` as `null`.
- Five scripted sample meetings with ground-truth labels in `samples/eval_meetings.jsonl` (clean sprint planning, messy product sync, club event planning, a no-action-items status check, and urgent bug triage).

Next: `faster-whisper` transcription adapter and pluggable/deterministic extraction pipeline.
