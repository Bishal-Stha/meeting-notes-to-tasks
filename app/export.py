"""In-memory Markdown and CSV exporters for meeting notes and action items."""

from __future__ import annotations

import csv
import io
import re

from app.schemas import MeetingNotes, TranscriptSegment
from app.transcribe import format_timestamp


def slugify_filename(title: str, default: str = "meeting-notes") -> str:
    """Turn a meeting title into a safe lowercase filename stem."""
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", title.strip().lower()).strip("-")
    return slug[:60] or default


def export_markdown(
    title: str,
    meeting_date: str,
    notes: MeetingNotes,
    segments: list[TranscriptSegment] | None = None,
) -> str:
    """Render structured meeting notes as clean Markdown suitable for Notion or GitHub."""
    lines: list[str] = [
        f"# {title.strip() or 'Meeting Notes'}",
        "",
        f"- **Date:** {meeting_date}",
        f"- **Extraction mode:** `{notes.extraction_mode}`",
        "",
        "## Summary",
        "",
        notes.summary,
        "",
    ]

    if notes.warnings:
        lines.extend(["## Warnings", ""])
        for warning in notes.warnings:
            lines.append(f"- {warning}")
        lines.append("")

    lines.extend(["## Decisions", ""])
    if notes.decisions:
        for decision in notes.decisions:
            lines.append(f"- {decision}")
    else:
        lines.append("_No formal decisions recorded._")
    lines.append("")

    lines.extend(["## Action Items", ""])
    if notes.action_items:
        lines.append("| Done | Task | Owner | Due Date |")
        lines.append("| --- | --- | --- | --- |")
        for item in notes.action_items:
            task = item.task.replace("|", "\\|")
            owner = item.owner.replace("|", "\\|")
            due = item.due_date or "—"
            lines.append(f"| [ ] | {task} | {owner} | {due} |")
    else:
        lines.append("_No action items committed._")
    lines.append("")

    if segments:
        lines.extend(["## Transcript", ""])
        for seg in segments:
            ts = format_timestamp(seg.start)
            prefix = f"**{seg.speaker}:** " if seg.speaker else ""
            lines.append(f"- `[{ts}]` {prefix}{seg.text}")
        lines.append("")

    return "\n".join(lines)


def export_csv(
    title: str,
    meeting_date: str,
    notes: MeetingNotes,
) -> str:
    """Render action items as CSV suitable for spreadsheets or issue trackers."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["meeting_title", "meeting_date", "task", "owner", "due_date", "evidence"])
    for item in notes.action_items:
        writer.writerow(
            [
                title.strip() or "Meeting Notes",
                meeting_date,
                item.task,
                item.owner,
                item.due_date or "",
                item.evidence,
            ]
        )
    return buf.getvalue()
