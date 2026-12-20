"""Tests for deterministic and pluggable LLM extraction plus schema repair."""

import json
from datetime import date
from typing import Any

from app.extract import (
    OllamaClient,
    OpenAICompatibleClient,
    extract_deterministic,
    extract_meeting_notes,
    extract_with_llm_and_repair,
)


class SequenceLLM:
    """Stub LLM client returning scripted responses in order."""

    provider_name = "stub-llm"

    def __init__(self, responses: list[str | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, str]] = []

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_no_action_items_meeting_returns_empty_list() -> None:
    transcript = (
        "[00:00] Elena: Just a quick temperature check on search latency.\n"
        "[00:15] Marco: Latency stayed around 180ms all week.\n"
        "[00:30] Elena: Maybe worth exploring hybrid reranking in Q1 if traffic grows.\n"
        "[00:45] Marco: We aren't committing to any changes right now, no follow-ups needed."
    )
    notes = extract_deterministic(transcript, date(2026, 12, 17))
    assert notes.action_items == []
    assert notes.decisions == []
    assert "No action items were committed" in notes.summary


def test_messy_meeting_keeps_vague_date_null_with_warning() -> None:
    transcript = (
        "[00:00] Alex: Quick sync.\n"
        "[00:10] Jordan: Someone needs to audit the mobile signup form next week.\n"
        "[00:25] Alex: I'll share the copy deck by Friday.\n"
        "[00:40] Taylor: We should probably refresh the help screenshots at some point."
    )
    notes = extract_deterministic(transcript, date(2026, 12, 15))
    assert len(notes.action_items) == 2
    audit = next(i for i in notes.action_items if "audit" in i.task.lower())
    assert audit.owner == "unassigned"
    assert audit.due_date is None
    assert any("next week" in w.lower() for w in notes.warnings)

    copy = next(i for i in notes.action_items if "copy deck" in i.task.lower())
    assert copy.owner == "Alex"
    assert copy.due_date == "2026-12-18"


def test_request_and_confirmation_are_deduplicated() -> None:
    transcript = (
        "[00:10] Nina: Omar, can you reserve the projector and microphones by this Friday?\n"
        "[00:20] Omar: Sure, I'll reserve the projector and microphones by this Friday."
    )
    notes = extract_deterministic(transcript, date(2026, 12, 16))
    assert len(notes.action_items) == 1
    assert notes.action_items[0].owner == "Omar"
    assert notes.action_items[0].due_date == "2026-12-18"


def test_llm_schema_repair_retry_succeeds() -> None:
    bad_first = json.dumps(
        {
            "summary": "Sync notes",
            "decisions": [],
            "action_items": [{"task": "Ship fix", "owner": "Sam", "due_date": "not-a-date"}],
        }
    )
    good_second = json.dumps(
        {
            "summary": "Sync notes",
            "decisions": ["Ship patch"],
            "action_items": [
                {
                    "task": "Ship fix",
                    "owner": "Sam",
                    "due_date": "2026-12-18",
                    "evidence": "Sam: I'll ship the fix by Friday.",
                }
            ],
            "warnings": [],
        }
    )
    stub = SequenceLLM([bad_first, good_second])
    notes = extract_with_llm_and_repair("Sam: I'll ship the fix by Friday.", date(2026, 12, 14), stub)

    assert len(stub.calls) == 2
    assert notes.extraction_mode == "stub-llm"
    assert notes.action_items[0].due_date == "2026-12-18"
    assert any("repair succeeded" in w.lower() for w in notes.warnings)
    assert "Validation error:" in stub.calls[1][1]


def test_llm_repair_exhausted_falls_back_gracefully() -> None:
    stub = SequenceLLM(["not valid json at all", "{still broken"])
    notes = extract_with_llm_and_repair("Maya: Quick kickoff.", date(2026, 12, 14), stub)

    assert len(stub.calls) == 2
    assert notes.extraction_mode == "fallback"
    assert notes.action_items == []
    assert any("fell back" in w.lower() for w in notes.warnings)


def test_llm_transport_error_falls_back_gracefully() -> None:
    stub = SequenceLLM([ConnectionError("Ollama unreachable")])
    notes = extract_meeting_notes("Maya: Quick kickoff.", date(2026, 12, 14), llm_client=stub)

    assert notes.extraction_mode == "fallback"
    assert any("unreachable" in w.lower() for w in notes.warnings)


class _DummyResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self._payload


def test_ollama_and_openai_clients_build_expected_requests() -> None:
    captured: list[tuple[str, dict[str, Any]]] = []

    def fake_ollama_post(url: str, json: dict[str, Any], timeout: float) -> _DummyResponse:
        captured.append((url, json))
        return _DummyResponse({"message": {"content": '{"summary":"ok","decisions":[],"action_items":[]}'}})

    ollama = OllamaClient(base_url="http://localhost:11434/", model="test-model", http_post=fake_ollama_post)
    assert "summary" in ollama.generate("sys", "user")
    assert captured[0][0] == "http://localhost:11434/api/chat"
    assert captured[0][1]["format"] == "json"

    def fake_openai_post(url: str, headers: dict[str, str], json: dict[str, Any], timeout: float) -> _DummyResponse:
        assert headers["Authorization"] == "Bearer sk-test"
        captured.append((url, json))
        return _DummyResponse(
            {"choices": [{"message": {"content": '{"summary":"ok","decisions":[],"action_items":[]}'}}]}
        )

    openai = OpenAICompatibleClient(
        base_url="https://example.com/v1", api_key="sk-test", model="gpt-test", http_post=fake_openai_post
    )
    assert "summary" in openai.generate("sys", "user")
    assert captured[1][0] == "https://example.com/v1/chat/completions"
