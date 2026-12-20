"""Strict Pydantic schemas for meeting transcription, extraction, and API payloads."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TranscriptSegment(BaseModel):
    """A single timestamped transcript segment."""

    model_config = ConfigDict(extra="ignore")

    start: float = Field(..., ge=0.0, description="Start time in seconds.")
    end: float = Field(..., ge=0.0, description="End time in seconds.")
    text: str = Field(..., min_length=1, description="Spoken text content.")
    speaker: str | None = Field(default=None, description="Optional speaker label.")
    no_speech_prob: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Whisper no-speech probability when transcribed from audio.",
    )

    @field_validator("text")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Transcript segment text cannot be empty.")
        return cleaned

    @field_validator("end")
    @classmethod
    def end_not_before_start(cls, value: float, info) -> float:
        start = info.data.get("start")
        if start is not None and value < start:
            return start
        return value


class ActionItem(BaseModel):
    """A concrete follow-up task grounded in the meeting transcript."""

    model_config = ConfigDict(extra="forbid")

    task: str = Field(..., min_length=3, description="Clear action item description.")
    owner: str = Field(
        default="unassigned",
        description="Responsible person's name, or 'unassigned' if not stated.",
    )
    due_date: str | None = Field(
        default=None,
        description="Resolved ISO date (YYYY-MM-DD), or null if no concrete date was stated.",
    )
    evidence: str = Field(
        default="",
        description="Verbatim transcript line supporting this action item.",
    )

    @field_validator("task", "evidence")
    @classmethod
    def strip_fields(cls, value: str) -> str:
        return value.strip()

    @field_validator("owner")
    @classmethod
    def normalize_owner(cls, value: str | None) -> str:
        if not value or not value.strip():
            return "unassigned"
        return value.strip()

    @field_validator("due_date")
    @classmethod
    def validate_iso_due_date(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        cleaned = value.strip()
        # Enforce strict YYYY-MM-DD calendar validity.
        parsed = date.fromisoformat(cleaned)
        return parsed.isoformat()


class MeetingNotes(BaseModel):
    """Structured meeting output returned by extraction."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., min_length=1, description="Short meeting summary.")
    decisions: list[str] = Field(
        default_factory=list,
        description="Key decisions explicitly agreed upon during the meeting.",
    )
    action_items: list[ActionItem] = Field(
        default_factory=list,
        description="Concrete action items. Empty list when no tasks were committed.",
    )
    extraction_mode: str = Field(
        default="deterministic",
        description="Extractor used (e.g., deterministic, ollama, openai, fallback).",
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Non-fatal warnings (e.g., vague dates, schema repair, fallback).",
    )

    @field_validator("summary")
    @classmethod
    def strip_summary(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Summary cannot be empty.")
        return cleaned


class ProcessTranscriptRequest(BaseModel):
    """Input payload for POST /process/transcript."""

    transcript: str = Field(..., min_length=1, max_length=200_000)
    meeting_date: date
    title: str | None = Field(default=None, max_length=200)
    provider: Literal["auto", "deterministic", "ollama", "openai"] = "auto"


class ProcessResponse(BaseModel):
    """Full response returned by transcript and audio processing endpoints."""

    title: str
    meeting_date: str
    segments: list[TranscriptSegment]
    transcript: str
    notes: MeetingNotes
    audio_seconds: float | None = None
    elapsed_seconds: float | None = None
    real_time_factor: float | None = None
    temp_deleted: bool = False


class SampleMeeting(BaseModel):
    """Scripted sample meeting returned by GET /samples."""

    id: str
    title: str
    meeting_date: str
    category: str
    description: str
    transcript: str
    is_scripted: bool = True


class ExportRequest(BaseModel):
    """Payload accepted by Markdown and CSV export endpoints."""

    title: str = Field(default="Meeting Notes", max_length=200)
    meeting_date: str
    notes: MeetingNotes
    segments: list[TranscriptSegment] = Field(default_factory=list)
