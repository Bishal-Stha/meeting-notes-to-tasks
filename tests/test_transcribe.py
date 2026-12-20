"""Tests for FasterWhisperTranscriber adapter and transcript parsing."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.transcribe import (
    FasterWhisperTranscriber,
    TranscriptionConfig,
    TranscriptionError,
    parse_transcript_text,
)


class FakeWhisperModel:
    def __init__(self, segments, duration: float = 12.0, raise_exc: Exception | None = None) -> None:
        self._segments = segments
        self._duration = duration
        self._raise_exc = raise_exc
        self.last_seen_path: Path | None = None

    def transcribe(self, audio_path: str, vad_filter: bool = True, beam_size: int = 5):
        self.last_seen_path = Path(audio_path)
        assert self.last_seen_path.exists()
        if self._raise_exc:
            raise self._raise_exc
        return iter(self._segments), SimpleNamespace(duration=self._duration)


def test_parse_transcript_text_with_timestamps_and_speakers() -> None:
    raw = (
        "[00:00] Maya: Welcome everyone.\n"
        "[00:15] Decision: Ship v2.4.\n"
        "Dev: I will update the config.\n"
        "Plain unlabelled line."
    )
    segments = parse_transcript_text(raw)
    assert len(segments) == 4
    assert segments[0].start == 0.0
    assert segments[0].end == 15.0
    assert segments[0].speaker == "Maya"
    assert segments[1].speaker is None
    assert segments[1].text.startswith("Decision:")
    assert segments[2].speaker == "Dev"
    assert segments[3].speaker is None


def test_silence_filtering_and_rtf_metric(tmp_path: Path) -> None:
    audio_file = tmp_path / "meeting.wav"
    audio_file.write_bytes(b"RIFFfakewav")

    fake_model = FakeWhisperModel(
        segments=[
            SimpleNamespace(start=0.0, end=4.0, text="I will publish the changelog by tomorrow.", no_speech_prob=0.12),
            SimpleNamespace(start=4.0, end=9.0, text="...", no_speech_prob=0.95),
            SimpleNamespace(start=9.0, end=12.0, text="   ", no_speech_prob=0.05),
        ],
        duration=12.0,
    )
    transcriber = FasterWhisperTranscriber(
        config=TranscriptionConfig(no_speech_threshold=0.6),
        model_loader=lambda _cfg: fake_model,
    )
    result = transcriber.transcribe_file(audio_file)

    assert len(result.segments) == 1
    assert result.filtered_silent_segments == 2
    assert result.audio_seconds == 12.0
    assert result.real_time_factor is not None and result.real_time_factor > 0
    assert any("Filtered 2 silent" in w for w in result.warnings)


def test_temp_audio_deleted_after_success_and_failure() -> None:
    ok_model = FakeWhisperModel(
        segments=[SimpleNamespace(start=0.0, end=2.0, text="Hello team.", no_speech_prob=0.05)],
        duration=2.0,
    )
    transcriber = FasterWhisperTranscriber(model_loader=lambda _cfg: ok_model)
    result = transcriber.transcribe_upload_bytes(b"fake-audio-bytes", suffix=".wav")
    assert result.temp_deleted is True
    assert ok_model.last_seen_path is not None
    assert not ok_model.last_seen_path.exists()

    failing_model = FakeWhisperModel(segments=[], raise_exc=RuntimeError("decoder crash"))
    failing_transcriber = FasterWhisperTranscriber(model_loader=lambda _cfg: failing_model)
    with pytest.raises(TranscriptionError, match="decoder crash"):
        failing_transcriber.transcribe_upload_bytes(b"fake-audio-bytes", suffix=".mp3")
    assert failing_model.last_seen_path is not None
    assert not failing_model.last_seen_path.exists()


def test_missing_model_dir_and_missing_audio_errors(tmp_path: Path) -> None:
    transcriber = FasterWhisperTranscriber(
        config=TranscriptionConfig(model_dir=str(tmp_path / "does-not-exist"))
    )
    audio_file = tmp_path / "sample.wav"
    audio_file.write_bytes(b"abc")
    with pytest.raises(TranscriptionError, match="WHISPER_MODEL_DIR"):
        transcriber.transcribe_file(audio_file)

    with pytest.raises(TranscriptionError, match="not found"):
        transcriber.transcribe_file(tmp_path / "missing.wav")
