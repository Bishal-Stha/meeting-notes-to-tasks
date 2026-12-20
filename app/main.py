"""FastAPI service for local meeting transcription, task extraction, and exports."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.export import export_csv, export_markdown, slugify_filename
from app.extract import extract_meeting_notes
from app.schemas import (
    ExportRequest,
    MeetingNotes,
    ProcessResponse,
    ProcessTranscriptRequest,
    SampleMeeting,
)
from app.transcribe import (
    FasterWhisperTranscriber,
    TranscriptionError,
    parse_transcript_text,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_PATH = REPO_ROOT / "samples" / "eval_meetings.jsonl"
ALLOWED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".webm", ".mp4"}
MAX_AUDIO_MB = float(os.getenv("MAX_AUDIO_MB", "50"))


def create_app() -> FastAPI:
    app = FastAPI(
        title="meeting-notes-to-tasks",
        description="Local meeting audio/transcript to summary, decisions, and action items.",
        version="0.1.0",
    )

    allowed_origins = [
        origin.strip()
        for origin in os.getenv(
            "ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    return app


app = create_app()
_transcriber = FasterWhisperTranscriber()


def get_transcriber() -> FasterWhisperTranscriber:
    """Dependency hook so tests can inject a stubbed Whisper model."""
    return _transcriber


def _load_samples() -> list[SampleMeeting]:
    if not SAMPLES_PATH.exists():
        return []
    samples: list[SampleMeeting] = []
    for line in SAMPLES_PATH.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw:
            continue
        row = json.loads(raw)
        samples.append(
            SampleMeeting(
                id=row["id"],
                title=row["title"],
                meeting_date=row["meeting_date"],
                category=row.get("category", "General"),
                description=row.get("description", ""),
                transcript=row["transcript"],
                is_scripted=bool(row.get("is_scripted", True)),
            )
        )
    return samples


@app.get("/health")
def health() -> dict[str, object]:
    """Basic service readiness probe."""
    return {
        "status": "ok",
        "extraction_provider": os.getenv("EXTRACTION_PROVIDER", "deterministic"),
        "whisper_model": os.getenv("WHISPER_MODEL", "small"),
        "whisper_model_dir_configured": bool(os.getenv("WHISPER_MODEL_DIR", "").strip()),
        "samples_count": len(_load_samples()),
    }


@app.get("/samples", response_model=list[SampleMeeting])
def list_samples() -> list[SampleMeeting]:
    """Return built-in scripted sample meetings for offline testing and demos."""
    return _load_samples()


@app.post("/process/transcript", response_model=ProcessResponse)
def process_transcript(payload: ProcessTranscriptRequest) -> ProcessResponse:
    """Parse pasted/uploaded transcript text and extract structured meeting notes."""
    transcript = payload.transcript.strip()
    if not transcript:
        raise HTTPException(status_code=400, detail="Transcript cannot be empty.")

    segments = parse_transcript_text(transcript)
    notes: MeetingNotes = extract_meeting_notes(
        transcript=transcript,
        meeting_date=payload.meeting_date,
        provider=payload.provider,
    )
    return ProcessResponse(
        title=(payload.title or "Meeting Notes").strip() or "Meeting Notes",
        meeting_date=payload.meeting_date.isoformat(),
        segments=segments,
        transcript=transcript,
        notes=notes,
        temp_deleted=False,
    )


@app.post("/process/audio", response_model=ProcessResponse)
async def process_audio(
    file: Annotated[UploadFile, File(...)],
    meeting_date: Annotated[date, Form(...)],
    title: Annotated[str, Form()] = "Meeting Recording",
    provider: Annotated[str, Form()] = "auto",
    transcriber: FasterWhisperTranscriber = Depends(get_transcriber),
) -> ProcessResponse:
    """Transcribe uploaded audio via faster-whisper, extract tasks, and delete audio immediately."""
    filename = file.filename or "recording.wav"
    suffix = Path(filename).suffix.lower() or ".wav"
    if suffix not in ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_AUDIO_EXTENSIONS))}",
        )

    max_bytes = int(MAX_AUDIO_MB * 1024 * 1024)
    data = await file.read()
    await file.close()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Audio file exceeds {MAX_AUDIO_MB:g} MB upload limit.",
        )

    try:
        transcription = transcriber.transcribe_upload_bytes(data, suffix=suffix)
    except TranscriptionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    notes = extract_meeting_notes(
        transcript=transcription.transcript,
        meeting_date=meeting_date,
        provider=provider,
    )
    notes.warnings = [*transcription.warnings, *notes.warnings]

    return ProcessResponse(
        title=title.strip() or Path(filename).stem or "Meeting Recording",
        meeting_date=meeting_date.isoformat(),
        segments=transcription.segments,
        transcript=transcription.transcript,
        notes=notes,
        audio_seconds=transcription.audio_seconds,
        elapsed_seconds=transcription.elapsed_seconds,
        real_time_factor=transcription.real_time_factor,
        temp_deleted=transcription.temp_deleted,
    )


@app.post("/export/markdown")
def export_notes_markdown(payload: ExportRequest) -> Response:
    """Generate a downloadable Markdown summary + task list entirely in memory."""
    md_text = export_markdown(
        title=payload.title,
        meeting_date=payload.meeting_date,
        notes=payload.notes,
        segments=payload.segments,
    )
    filename = f"{slugify_filename(payload.title)}-{payload.meeting_date}.md"
    return Response(
        content=md_text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/export/csv")
def export_notes_csv(payload: ExportRequest) -> Response:
    """Generate a downloadable CSV of action items entirely in memory."""
    csv_text = export_csv(
        title=payload.title,
        meeting_date=payload.meeting_date,
        notes=payload.notes,
    )
    filename = f"{slugify_filename(payload.title)}-{payload.meeting_date}.csv"
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
