"""Meeting notes extraction: deterministic rule-based extractor + pluggable LLM interface.

The LLM path validates JSON output against MeetingNotes, retries exactly once
with a schema-repair prompt on failure, and degrades gracefully to a warning-
annotated fallback so the API never crashes or invents unsupported tasks.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date
from typing import Any, Callable, Protocol

import httpx
from pydantic import ValidationError

from app.dates import has_vague_date, resolve_due_date_with_phrase
from app.schemas import ActionItem, MeetingNotes

# Strip leading timestamp prefix like [00:14]
_TS_PREFIX_RE = re.compile(r"^\s*\[(?:\d{1,2}:)?\d{1,2}:\d{2}(?:\.\d+)?\]\s*")
_SPEAKER_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 ._-]{0,25}):\s*(.+)$")
_NON_SPEAKER_PREFIXES = {
    "decision",
    "final decision",
    "action item",
    "action",
    "todo",
    "task",
    "note",
}

# Decision patterns
_DECISION_PATTERNS = [
    re.compile(r"\b(?:final\s+)?decision\s*:\s*(.+)", re.IGNORECASE),
    re.compile(r"\bwe\s+(?:also\s+)?decided\s+to\s+(.+)", re.IGNORECASE),
    re.compile(r"\bwe\s+(?:also\s+)?agreed\s+to\s+(.+)", re.IGNORECASE),
    re.compile(r"\bteam\s+decided\s+to\s+(.+)", re.IGNORECASE),
    re.compile(r"\bagreed\s*[,:-]\s*we(?:'re|\s+are)?\s+going\s+to\s+(.+)", re.IGNORECASE),
]

# Explicit non-commitment / brainstorm filters
_NO_TASK_RE = re.compile(
    r"\b(?:no\s+follow-ups?|aren't\s+committing|not\s+committing|won't\b|will\s+not\b|"
    r"should\s+probably|might\s+help|maybe\s+worth|just\s+a\s+quick\s+temperature|"
    r"just\s+sharing\s+context|someday|at\s+some\s+point|if\s+traffic\s+grows)\b",
    re.IGNORECASE,
)

# Action item patterns
_EXPLICIT_ACTION_RE = re.compile(r"\b(?:action\s+item|todo|task)\s*:\s*(.+)", re.IGNORECASE)
_NAMED_ASSIGNMENT_INNER_RE = re.compile(
    r"^([A-Z][a-zA-Z]{1,20})\s+(?:to|will|should)\s+(.+)$"
)
_SELF_COMMIT_RE = re.compile(
    r"\b(?:i(?:\s+will|'ll))\s+(?!be\b|probably\b|maybe\b|try\s+to\s+think\b)([^.?!]+)",
    re.IGNORECASE,
)
_DIRECT_REQUEST_RE = re.compile(
    r"^([A-Z][a-zA-Z]{1,20})\s*,\s*(?:can|could|would)\s+you\s+([^?.!]+)\??",
    re.IGNORECASE,
)
_UNASSIGNED_NEED_RE = re.compile(
    r"\b(?:someone\s+needs\s+to|we\s+need\s+someone\s+to)\s+([^.?!]+)",
    re.IGNORECASE,
)
_THIRD_PERSON_WILL_RE = re.compile(
    r"\b([A-Z][a-zA-Z]{1,20})\s+will\s+([^.?!]+)"
)
_NOT_A_PERSON = {
    "we",
    "they",
    "it",
    "this",
    "that",
    "there",
    "someone",
    "everyone",
    "today",
    "tomorrow",
    "sure",
    "okay",
    "yeah",
    "yes",
    "no",
    "agreed",
    "cool",
    "great",
    "nice",
    "sounds",
    "thanks",
    "decision",
    "action",
}

_TRAILING_FILLER_RE = re.compile(
    r"\s+(?:by|on|due|before|for|until)\s*$", re.IGNORECASE
)
_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)
_STOPWORDS = {
    "the", "a", "an", "to", "for", "of", "in", "on", "and", "or", "with", "by", "this", "next", "is", "are",
}


class LLMClient(Protocol):
    """Protocol implemented by Ollama / OpenAI-compatible text generators."""

    provider_name: str

    def generate(self, system_prompt: str, user_prompt: str) -> str: ...


def _clean_sentence(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip(" \t\r\n.,;:-")
    if not cleaned:
        return ""
    return cleaned[0].upper() + cleaned[1:]


def _strip_date_phrase(task_text: str, matched_phrase: str | None) -> str:
    cleaned = task_text.strip()
    if matched_phrase:
        # Remove the exact matched phrase (case-insensitive) plus any leading preposition.
        pattern = re.compile(
            rf"(?:\s+(?:by|on|due|before|for))?\s*{re.escape(matched_phrase)}\b",
            re.IGNORECASE,
        )
        cleaned = pattern.sub("", cleaned)
    vague = has_vague_date(cleaned)
    if vague:
        pattern = re.compile(rf"(?:\s+(?:by|in|during))?\s*{re.escape(vague)}\b", re.IGNORECASE)
        cleaned = pattern.sub("", cleaned)
    cleaned = _TRAILING_FILLER_RE.sub("", cleaned).strip(" \t\r\n.,;:-")
    return _clean_sentence(cleaned)


def _token_set(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if w not in _STOPWORDS and len(w) > 1}


def _deduplicate_actions(items: list[ActionItem]) -> list[ActionItem]:
    """Collapse duplicate request+confirmation action items, preferring named owners."""
    deduped: list[ActionItem] = []
    for item in items:
        tokens = _token_set(item.task)
        merged = False
        for idx, existing in enumerate(deduped):
            ex_tokens = _token_set(existing.task)
            if not tokens or not ex_tokens:
                continue
            overlap = len(tokens & ex_tokens) / len(tokens | ex_tokens)
            if overlap >= 0.7:
                # Prefer an entry with a known owner or due date.
                score_new = (item.owner != "unassigned", item.due_date is not None, len(item.task))
                score_old = (existing.owner != "unassigned", existing.due_date is not None, len(existing.task))
                if score_new > score_old:
                    deduped[idx] = item
                merged = True
                break
        if not merged:
            deduped.append(item)
    return deduped


def _split_line(raw_line: str) -> tuple[str | None, str]:
    """Return (speaker, utterance) stripping optional timestamp prefixes."""
    without_ts = _TS_PREFIX_RE.sub("", raw_line).strip()
    if match := _SPEAKER_RE.match(without_ts):
        candidate, rest = match.group(1).strip(), match.group(2).strip()
        if candidate.lower() not in _NON_SPEAKER_PREFIXES:
            return candidate, rest
    return None, without_ts


def _build_summary(
    lines: list[tuple[str | None, str]],
    decisions: list[str],
    action_items: list[ActionItem],
) -> str:
    if not lines:
        return "Empty transcript; no summary generated."
    speakers = []
    for speaker, _ in lines:
        if speaker and speaker not in speakers:
            speakers.append(speaker)
    topic_line = _clean_sentence(lines[0][1])
    if len(topic_line) > 120:
        topic_line = topic_line[:117].rstrip() + "..."
    parts: list[str] = []
    if speakers:
        parts.append(f"Participants: {', '.join(speakers[:6])}.")
    parts.append(f"Opening context: {topic_line}.")
    if decisions:
        parts.append(f"Recorded {len(decisions)} decision(s).")
    if action_items:
        parts.append(f"Extracted {len(action_items)} action item(s).")
    else:
        parts.append("No action items were committed.")
    return " ".join(parts)


def extract_deterministic(transcript: str, meeting_date: date) -> MeetingNotes:
    """Extract summary, decisions, and grounded action items deterministically."""
    decisions: list[str] = []
    seen_decisions: set[str] = set()
    raw_actions: list[ActionItem] = []
    warnings: list[str] = []
    parsed_lines: list[tuple[str | None, str]] = []

    for raw_line in transcript.splitlines():
        evidence = raw_line.strip()
        if not evidence:
            continue
        speaker, utterance = _split_line(evidence)
        if not utterance:
            continue
        parsed_lines.append((speaker, utterance))

        # 1. Decisions (evaluated even on casual lines)
        for pattern in _DECISION_PATTERNS:
            if match := pattern.search(utterance):
                decision_text = _clean_sentence(match.group(1))
                key = decision_text.lower()
                if decision_text and key not in seen_decisions:
                    seen_decisions.add(key)
                    decisions.append(decision_text)
                break

        # Skip pure brainstorming / explicit non-commitments for action items.
        if _NO_TASK_RE.search(utterance):
            continue

        # 2. Action item extraction (priority order)
        task_candidate: str | None = None
        owner = "unassigned"

        if match := _EXPLICIT_ACTION_RE.search(utterance):
            body = match.group(1).strip()
            if inner := _NAMED_ASSIGNMENT_INNER_RE.match(body):
                candidate_owner, task_candidate = inner.group(1), inner.group(2)
                owner = candidate_owner if candidate_owner.lower() not in _NOT_A_PERSON else "unassigned"
            else:
                task_candidate = body
                owner = "unassigned"
        elif match := _UNASSIGNED_NEED_RE.search(utterance):
            task_candidate = match.group(1)
            owner = "unassigned"
        elif match := _SELF_COMMIT_RE.search(utterance):
            task_candidate = match.group(1)
            owner = speaker if speaker else "unassigned"
        elif match := _DIRECT_REQUEST_RE.match(utterance):
            candidate_owner, task_candidate = match.group(1), match.group(2)
            owner = candidate_owner if candidate_owner.lower() not in _NOT_A_PERSON else "unassigned"
        elif match := _THIRD_PERSON_WILL_RE.search(utterance):
            candidate_owner, task_candidate = match.group(1), match.group(2)
            if candidate_owner.lower() not in _NOT_A_PERSON:
                owner = candidate_owner
            else:
                task_candidate = None

        if not task_candidate:
            continue

        due_date, matched_phrase = resolve_due_date_with_phrase(task_candidate, meeting_date)
        vague_phrase = has_vague_date(task_candidate) if due_date is None else None
        cleaned_task = _strip_date_phrase(task_candidate, matched_phrase)
        if len(cleaned_task) < 4:
            continue

        if vague_phrase:
            warnings.append(
                f"Vague timeframe '{vague_phrase}' left unset (due_date=null) for: {cleaned_task}"
            )

        raw_actions.append(
            ActionItem(
                task=cleaned_task,
                owner=owner,
                due_date=due_date,
                evidence=evidence,
            )
        )

    action_items = _deduplicate_actions(raw_actions)
    summary = _build_summary(parsed_lines, decisions, action_items)

    return MeetingNotes(
        summary=summary,
        decisions=decisions,
        action_items=action_items,
        extraction_mode="deterministic",
        warnings=warnings,
    )


def _strip_code_fences(raw_text: str) -> str:
    return _CODE_FENCE_RE.sub("", raw_text).strip()


def _parse_and_validate_notes(raw_text: str, extraction_mode: str) -> MeetingNotes:
    cleaned = _strip_code_fences(raw_text)
    payload = json.loads(cleaned)
    if not isinstance(payload, dict):
        raise ValueError("Model output must be a JSON object.")
    payload.setdefault("extraction_mode", extraction_mode)
    payload.setdefault("warnings", [])
    return MeetingNotes.model_validate(payload)


def _build_extraction_prompts(transcript: str, meeting_date: date) -> tuple[str, str]:
    system_prompt = (
        "You extract structured meeting notes as strict JSON only. "
        "Do NOT invent tasks, owners, or due dates. If no tasks were committed, "
        "return action_items: []. Use 'unassigned' when no owner is named and "
        "null when no concrete due date is stated. "
        "Required JSON keys: summary (string), decisions (string[]), "
        "action_items ([{task, owner, due_date (YYYY-MM-DD|null), evidence}]), "
        "warnings (string[])."
    )
    user_prompt = (
        f"Meeting date: {meeting_date.isoformat()}\n"
        f"Transcript:\n{transcript}\n\n"
        "Return only valid JSON matching the schema."
    )
    return system_prompt, user_prompt


def _build_repair_prompt(bad_output: str, error_message: str) -> str:
    return (
        "Your previous output failed JSON schema validation.\n"
        f"Validation error: {error_message}\n"
        f"Previous output:\n{bad_output[:4000]}\n\n"
        "Return ONLY corrected valid JSON matching: "
        '{"summary": str, "decisions": [str], '
        '"action_items": [{"task": str, "owner": str, "due_date": "YYYY-MM-DD"|null, "evidence": str}], '
        '"warnings": [str]}.'
    )


def _build_fallback_notes(transcript: str, error_message: str) -> MeetingNotes:
    first_line = next((line.strip() for line in transcript.splitlines() if line.strip()), "")
    _, utterance = _split_line(first_line) if first_line else (None, "")
    summary = (
        f"Fallback mode: unable to complete structured extraction. Opening line: {utterance[:140]}"
        if utterance
        else "Fallback mode: unable to complete structured extraction."
    )
    return MeetingNotes(
        summary=summary,
        decisions=[],
        action_items=[],
        extraction_mode="fallback",
        warnings=[f"Extraction fell back after failure: {error_message}"],
    )


def extract_with_llm_and_repair(
    transcript: str,
    meeting_date: date,
    llm_client: LLMClient,
    *,
    max_repair_attempts: int = 1,
) -> MeetingNotes:
    """Call an LLM client, validate schema, perform up to 1 repair retry, or degrade safely."""
    system_prompt, user_prompt = _build_extraction_prompts(transcript, meeting_date)
    last_error = ""
    raw_output = ""

    for attempt in range(max_repair_attempts + 1):
        prompt = user_prompt if attempt == 0 else _build_repair_prompt(raw_output, last_error)
        try:
            raw_output = llm_client.generate(system_prompt, prompt)
        except Exception as exc:
            return _build_fallback_notes(transcript, f"{llm_client.provider_name} request error: {exc}")

        try:
            notes = _parse_and_validate_notes(raw_output, extraction_mode=llm_client.provider_name)
            if attempt > 0:
                notes.warnings.append(
                    f"Schema repair succeeded on retry {attempt} after validation error."
                )
            return notes
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            last_error = str(exc)

    return _build_fallback_notes(
        transcript,
        f"{llm_client.provider_name} output invalid after {max_repair_attempts} repair retry: {last_error}",
    )


class OllamaClient:
    """Pluggable client for a local Ollama server (/api/chat)."""

    provider_name = "ollama"

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        http_post: Callable[..., Any] | None = None,
    ) -> None:
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
        self.model = model or os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")
        self.timeout = timeout or float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))
        self._http_post = http_post or httpx.post

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        resp = self._http_post(
            f"{self.base_url}/api/chat",
            json={
                "model": self.model,
                "stream": False,
                "format": "json",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        return str(data["message"]["content"])


class OpenAICompatibleClient:
    """Pluggable client for any OpenAI-compatible /chat/completions endpoint."""

    provider_name = "openai"

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        http_post: Callable[..., Any] | None = None,
    ) -> None:
        self.base_url = (base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("OPENAI_API_KEY", "")
        self.model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self.timeout = timeout or float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))
        self._http_post = http_post or httpx.post

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is not configured.")
        resp = self._http_post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        return str(data["choices"][0]["message"]["content"])


def extract_meeting_notes(
    transcript: str,
    meeting_date: date,
    provider: str = "auto",
    llm_client: LLMClient | None = None,
) -> MeetingNotes:
    """Run extraction using the configured provider or fall back to deterministic rules."""
    if llm_client is not None:
        return extract_with_llm_and_repair(transcript, meeting_date, llm_client)

    chosen = provider.strip().lower()
    if chosen == "auto":
        chosen = os.getenv("EXTRACTION_PROVIDER", "deterministic").strip().lower() or "deterministic"

    if chosen == "ollama":
        return extract_with_llm_and_repair(transcript, meeting_date, OllamaClient())
    if chosen == "openai":
        return extract_with_llm_and_repair(transcript, meeting_date, OpenAICompatibleClient())

    return extract_deterministic(transcript, meeting_date)
