"""Real faster-whisper transcription adapter plus transcript text parser.

Whisper weights are intentionally NOT bundled with this repository. Configure
WHISPER_MODEL_DIR (or WHISPER_ALLOW_DOWNLOAD=true) when running live audio
transcription. Temporary audio files are always deleted in a try/finally block.
"""

from __future__ import annotations

import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from app.schemas import TranscriptSegment

_TIMESTAMP_LINE_RE = re.compile(
    r"^\s*\[(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:\.\d+)?\]\s*(?:([A-Za-z][A-Za-z0-9 ._-]{0,30}):\s*)?(.+?)\s*$"
)
_SPEAKER_ONLY_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9 ._-]{0,30}):\s+(.+?)\s*$")
_NON_SPEAKER_LABELS = {
    "decision",
    "action item",
    "action",
    "todo",
    "note",
    "notes",
    "summary",
    "meeting",
    "date",
    "topic",
}


class TranscriptionError(RuntimeError):
    """Raised when audio transcription cannot proceed (e.g., missing weights or file)."""


@dataclass
class TranscriptionConfig:
    model_size: str = "small"
    device: str = "cpu"
    compute_type: str = "int8"
    model_dir: str | None = None
    no_speech_threshold: float = 0.6
    vad_filter: bool = True
    allow_download: bool = False

    @classmethod
    def from_env(cls) -> "TranscriptionConfig":
        model_dir = os.getenv("WHISPER_MODEL_DIR", "").strip() or None
        return cls(
            model_size=os.getenv("WHISPER_MODEL", "small").strip() or "small",
            device=os.getenv("WHISPER_DEVICE", "cpu").strip() or "cpu",
            compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip() or "int8",
            model_dir=model_dir,
            no_speech_threshold=float(os.getenv("WHISPER_NO_SPEECH_THRESHOLD", "0.6")),
            allow_download=os.getenv("WHISPER_ALLOW_DOWNLOAD", "").lower() in {"1", "true", "yes"},
        )


@dataclass
class TranscriptionResult:
    segments: list[TranscriptSegment]
    transcript: str
    audio_seconds: float
    elapsed_seconds: float
    real_time_factor: float | None
    filtered_silent_segments: int
    warnings: list[str]
    temp_deleted: bool = False


def format_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS (or HH:MM:SS when >= 1 hour)."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_segments_as_transcript(segments: list[TranscriptSegment]) -> str:
    """Render timestamped TranscriptSegment items into plain transcript lines."""
    lines: list[str] = []
    for seg in segments:
        ts = format_timestamp(seg.start)
        if seg.speaker:
            lines.append(f"[{ts}] {seg.speaker}: {seg.text}")
        else:
            lines.append(f"[{ts}] {seg.text}")
    return "\n".join(lines)


def parse_transcript_text(transcript: str) -> list[TranscriptSegment]:
    """Parse raw pasted/uploaded transcript text into timestamped segments."""
    segments: list[TranscriptSegment] = []
    fallback_time = 0.0

    for raw_line in transcript.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if match := _TIMESTAMP_LINE_RE.match(line):
            hours_s, mins_s, secs_s, speaker, text = match.groups()
            hours = int(hours_s) if hours_s else 0
            start = float(hours * 3600 + int(mins_s) * 60 + int(secs_s))
            if speaker and speaker.strip().lower() in _NON_SPEAKER_LABELS:
                text = f"{speaker.strip()}: {text}"
                speaker = None
            segments.append(
                TranscriptSegment(
                    start=start,
                    end=start + 10.0,
                    text=text.strip(),
                    speaker=speaker.strip() if speaker else None,
                )
            )
            fallback_time = start + 10.0
            continue

        if match := _SPEAKER_ONLY_RE.match(line):
            speaker, text = match.groups()
            if speaker.strip().lower() not in _NON_SPEAKER_LABELS:
                segments.append(
                    TranscriptSegment(
                        start=fallback_time,
                        end=fallback_time + 10.0,
                        text=text.strip(),
                        speaker=speaker.strip(),
                    )
                )
                fallback_time += 10.0
                continue

        segments.append(
            TranscriptSegment(
                start=fallback_time,
                end=fallback_time + 10.0,
                text=line,
            )
        )
        fallback_time += 10.0

    # Tighten segment end times to the next segment's start when ordered.
    for idx in range(len(segments) - 1):
        if segments[idx + 1].start >= segments[idx].start:
            segments[idx].end = segments[idx + 1].start

    return segments


class FasterWhisperTranscriber:
    """Thin wrapper around faster-whisper with silence filtering and timing metrics."""

    def __init__(
        self,
        config: TranscriptionConfig | None = None,
        model_loader: Callable[[TranscriptionConfig], Any] | None = None,
    ) -> None:
        self.config = config or TranscriptionConfig.from_env()
        self._model_loader = model_loader or self._default_model_loader
        self._model: Any = None

    @staticmethod
    def _default_model_loader(config: TranscriptionConfig) -> Any:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise TranscriptionError(
                "faster-whisper is not installed in this Python environment."
            ) from exc

        model_target = config.model_dir or config.model_size
        if config.model_dir and not Path(config.model_dir).exists():
            raise TranscriptionError(
                f"Configured WHISPER_MODEL_DIR does not exist: {config.model_dir}"
            )

        try:
            return WhisperModel(
                model_target,
                device=config.device,
                compute_type=config.compute_type,
                local_files_only=not config.allow_download,
            )
        except Exception as exc:
            raise TranscriptionError(
                f"Whisper model '{model_target}' is not cached locally. "
                "Set WHISPER_MODEL_DIR to pre-downloaded weights or set "
                "WHISPER_ALLOW_DOWNLOAD=true, or paste/upload a transcript directly. "
                f"Underlying error: {exc}"
            ) from exc

    def _get_model(self) -> Any:
        if self._model is None:
            self._model = self._model_loader(self.config)
        return self._model

    def transcribe_file(self, audio_path: str | Path) -> TranscriptionResult:
        """Transcribe a local audio file and return segments + real-time factor.

        Real-time factor (RTF) is reported as audio_seconds / elapsed_seconds
        (higher values indicate faster-than-real-time decoding).
        """
        path = Path(audio_path)
        if not path.exists():
            raise TranscriptionError(f"Audio file not found: {path}")
        if path.stat().st_size == 0:
            raise TranscriptionError("Uploaded audio file is empty.")

        model = self._get_model()
        t0 = time.perf_counter()
        try:
            raw_segments, info = model.transcribe(
                str(path),
                vad_filter=self.config.vad_filter,
                beam_size=5,
            )
            raw_list = list(raw_segments)
        except TranscriptionError:
            raise
        except Exception as exc:
            raise TranscriptionError(f"Audio transcription failed: {exc}") from exc
        elapsed = max(time.perf_counter() - t0, 1e-6)

        segments: list[TranscriptSegment] = []
        filtered_silent = 0
        for seg in raw_list:
            text = (getattr(seg, "text", "") or "").strip()
            no_speech = getattr(seg, "no_speech_prob", None)
            if not text:
                filtered_silent += 1
                continue
            if no_speech is not None and float(no_speech) >= self.config.no_speech_threshold:
                filtered_silent += 1
                continue
            segments.append(
                TranscriptSegment(
                    start=round(max(0.0, float(getattr(seg, "start", 0.0))), 2),
                    end=round(max(0.0, float(getattr(seg, "end", 0.0))), 2),
                    text=text,
                    no_speech_prob=round(float(no_speech), 4) if no_speech is not None else None,
                )
            )

        audio_seconds = float(getattr(info, "duration", 0.0) or 0.0)
        if audio_seconds <= 0.0 and segments:
            audio_seconds = segments[-1].end
        rtf = round(audio_seconds / elapsed, 2) if audio_seconds > 0 else None

        warnings: list[str] = []
        if filtered_silent:
            warnings.append(
                f"Filtered {filtered_silent} silent or low-speech segment(s) "
                f"(no_speech_prob >= {self.config.no_speech_threshold})."
            )
        if not segments:
            warnings.append("No intelligible speech was detected in the audio.")

        return TranscriptionResult(
            segments=segments,
            transcript=format_segments_as_transcript(segments),
            audio_seconds=round(audio_seconds, 2),
            elapsed_seconds=round(elapsed, 3),
            real_time_factor=rtf,
            filtered_silent_segments=filtered_silent,
            warnings=warnings,
            temp_deleted=False,
        )

    def transcribe_upload_bytes(self, data: bytes, suffix: str = ".wav") -> TranscriptionResult:
        """Write uploaded bytes to a temp file, transcribe, and ALWAYS delete the temp file."""
        if not data:
            raise TranscriptionError("Uploaded audio payload is empty.")
        safe_suffix = suffix if suffix.startswith(".") and len(suffix) <= 10 else ".audio"
        fd, temp_path_str = tempfile.mkstemp(prefix="meeting_audio_", suffix=safe_suffix)
        temp_path = Path(temp_path_str)
        deleted = False
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            result = self.transcribe_file(temp_path)
        finally:
            try:
                if temp_path.exists():
                    temp_path.unlink()
                deleted = not temp_path.exists()
            except OSError:
                deleted = False
        result.temp_deleted = deleted
        return result
