"""Tests for Markdown/CSV exporters and FastAPI endpoints."""

import csv
import io
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.export import export_csv, export_markdown
from app.main import app, get_transcriber
from app.schemas import ActionItem, MeetingNotes, TranscriptSegment
from app.transcribe import FasterWhisperTranscriber, TranscriptionError


def test_markdown_and_csv_exporters() -> None:
    notes = MeetingNotes(
        summary="Quick sprint kickoff.",
        decisions=["Freeze feature work Wednesday"],
        action_items=[
            ActionItem(
                task="Publish changelog",
                owner="Sam",
                due_date="2026-12-15",
                evidence="[00:10] Sam: I will publish changelog by tomorrow.",
            )
        ],
        extraction_mode="deterministic",
        warnings=["Sample warning"],
    )
    segments = [TranscriptSegment(start=10.0, end=15.0, text="I will publish changelog by tomorrow.", speaker="Sam")]

    md = export_markdown("Sprint 14", "2026-12-14", notes, segments)
    assert "# Sprint 14" in md
    assert "| [ ] | Publish changelog | Sam | 2026-12-15 |" in md
    assert "Freeze feature work Wednesday" in md
    assert "Sample warning" in md
    assert "`[00:10]` **Sam:**" in md

    raw_csv = export_csv("Sprint 14", "2026-12-14", notes)
    rows = list(csv.DictReader(io.StringIO(raw_csv)))
    assert len(rows) == 1
    assert rows[0]["owner"] == "Sam"
    assert rows[0]["due_date"] == "2026-12-15"


def test_api_health_samples_and_transcript_flow() -> None:
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["samples_count"] == 5

    samples = client.get("/samples")
    assert samples.status_code == 200
    data = samples.json()
    assert len(data) == 5
    assert all(item["is_scripted"] is True for item in data)

    resp = client.post(
        "/process/transcript",
        json={
            "title": "Demo Sync",
            "meeting_date": "2026-12-14",
            "transcript": (
                "[00:00] Maya: We decided to ship on Friday.\n"
                "[00:10] Sam: I will update the docs by tomorrow."
            ),
            "provider": "deterministic",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["notes"]["decisions"] == ["Ship on Friday"]
    assert body["notes"]["action_items"][0]["owner"] == "Sam"
    assert body["notes"]["action_items"][0]["due_date"] == "2026-12-15"

    # Exports
    md_resp = client.post(
        "/export/markdown",
        json={
            "title": body["title"],
            "meeting_date": body["meeting_date"],
            "notes": body["notes"],
            "segments": body["segments"],
        },
    )
    assert md_resp.status_code == 200
    assert "text/markdown" in md_resp.headers["content-type"]
    assert "attachment;" in md_resp.headers["content-disposition"]

    csv_resp = client.post(
        "/export/csv",
        json={
            "title": body["title"],
            "meeting_date": body["meeting_date"],
            "notes": body["notes"],
        },
    )
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]


def test_api_process_audio_mocked_and_errors() -> None:
    class MockModel:
        def transcribe(self, _path: str, vad_filter: bool = True, beam_size: int = 5):
            return (
                iter([SimpleNamespace(start=0.0, end=5.0, text="I will send the report by tomorrow.", no_speech_prob=0.1)]),
                SimpleNamespace(duration=5.0),
            )

    app.dependency_overrides[get_transcriber] = lambda: FasterWhisperTranscriber(
        model_loader=lambda _cfg: MockModel()
    )
    try:
        client = TestClient(app)
        resp = client.post(
            "/process/audio",
            files={"file": ("clip.wav", b"RIFFdata", "audio/wav")},
            data={"meeting_date": "2026-12-14", "title": "Audio Test"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["temp_deleted"] is True
        assert body["audio_seconds"] == 5.0
        assert body["notes"]["action_items"][0]["due_date"] == "2026-12-15"

        bad_ext = client.post(
            "/process/audio",
            files={"file": ("notes.txt", b"hello", "text/plain")},
            data={"meeting_date": "2026-12-14"},
        )
        assert bad_ext.status_code == 400
    finally:
        app.dependency_overrides.clear()

    def failing_loader(_cfg):
        raise TranscriptionError("Whisper model not cached")

    app.dependency_overrides[get_transcriber] = lambda: FasterWhisperTranscriber(model_loader=failing_loader)
    try:
        client = TestClient(app)
        resp = client.post(
            "/process/audio",
            files={"file": ("clip.wav", b"RIFFdata", "audio/wav")},
            data={"meeting_date": "2026-12-14"},
        )
        assert resp.status_code == 503
        assert "not cached" in resp.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()
