"""Tests for relative date resolution."""

from datetime import date

import pytest

from app.dates import has_vague_date, resolve_due_date


@pytest.mark.parametrize(
    ("anchor", "text", "expected"),
    [
        ("2026-12-14", "Update retry logic by 2026-12-16", "2026-12-16"),
        ("2026-12-14", "Publish changelog by tomorrow", "2026-12-15"),
        ("2026-12-18", "Deploy rollback script by end of day", "2026-12-18"),
        ("2026-12-18", "Ship hotfix EOD", "2026-12-18"),
        ("2026-12-14", "Send draft today", "2026-12-14"),
        ("2026-12-14", "Follow up day after tomorrow", "2026-12-16"),
        ("2026-12-14", "Write tests by Friday", "2026-12-18"),
        ("2026-12-16", "Reserve projector by this Friday", "2026-12-18"),
        ("2026-12-16", "Order badges by next Monday", "2026-12-21"),
        ("2026-12-18", "Verify alert by next Monday", "2026-12-21"),
        ("2026-12-16", "Design poster by Dec 22", "2026-12-22"),
        ("2026-12-16", "Finalize roadmap by December 24th", "2026-12-24"),
        ("2026-12-20", "Kickoff meeting on Jan 5", "2027-01-05"),
        ("2026-12-15", "Send metrics by 12/18", "2026-12-18"),
        # Must NOT invent concrete dates for vague phrases or unstated deadlines.
        ("2026-12-15", "Audit mobile signup form next week", None),
        ("2026-12-15", "Refresh screenshots sometime soon", None),
        ("2026-12-15", "Follow up with customer support on top tickets", None),
    ],
)
def test_resolve_due_date(anchor: str, text: str, expected: str | None) -> None:
    assert resolve_due_date(text, date.fromisoformat(anchor)) == expected


def test_has_vague_date() -> None:
    assert has_vague_date("Audit the form next week") == "next week"
    assert has_vague_date("Ship by Friday") is None
