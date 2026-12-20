"""Evaluation harness for meeting-notes-to-tasks on the 5 scripted sample meetings.

Usage:
    python eval/run_eval.py

Outputs:
    eval/results.json
    eval/results.txt
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.extract import extract_meeting_notes  # noqa: E402

SAMPLES_PATH = REPO_ROOT / "samples" / "eval_meetings.jsonl"
RESULTS_JSON = Path(__file__).resolve().parent / "results.json"
RESULTS_TXT = Path(__file__).resolve().parent / "results.txt"

_STOPWORDS = {
    "the", "a", "an", "to", "for", "of", "in", "on", "and", "or", "with", "by", "this", "next",
}


def _tokens(text: str) -> set[str]:
    return {
        tok
        for tok in re.findall(r"[a-z0-9]+", text.lower())
        if tok not in _STOPWORDS and len(tok) > 1
    }


def _token_f1(pred: str, gold: str) -> float:
    p_tok, g_tok = _tokens(pred), _tokens(gold)
    if not p_tok or not g_tok:
        return 0.0
    overlap = len(p_tok & g_tok)
    if overlap == 0:
        return 0.0
    prec = overlap / len(p_tok)
    rec = overlap / len(g_tok)
    return 2 * prec * rec / (prec + rec)


def _match_items(predicted: list[dict], gold: list[dict], threshold: float = 0.5) -> list[tuple[dict, dict]]:
    """Greedy 1-to-1 matching between predicted and gold action items by task token F1."""
    pairs: list[tuple[float, int, int]] = []
    for i, p in enumerate(predicted):
        for j, g in enumerate(gold):
            score = _token_f1(p["task"], g["task"])
            if score >= threshold:
                pairs.append((score, i, j))
    pairs.sort(reverse=True)
    used_p: set[int] = set()
    used_g: set[int] = set()
    matched: list[tuple[dict, dict]] = []
    for _, i, j in pairs:
        if i in used_p or j in used_g:
            continue
        used_p.add(i)
        used_g.add(j)
        matched.append((predicted[i], gold[j]))
    return matched


def _match_count(predicted: list[str], gold: list[str], threshold: float = 0.5) -> int:
    pred_dicts = [{"task": p} for p in predicted]
    gold_dicts = [{"task": g} for g in gold]
    return len(_match_items(pred_dicts, gold_dicts, threshold=threshold))


def run_evaluation(provider: str = "deterministic") -> dict:
    rows = [
        json.loads(line)
        for line in SAMPLES_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    per_meeting: list[dict] = []
    total_pred = 0
    total_gold = 0
    total_matched = 0
    total_owner_correct = 0
    total_date_correct = 0
    total_dec_gold = 0
    total_dec_matched = 0
    no_task_hallucinations = 0

    for row in rows:
        meeting_date = date.fromisoformat(row["meeting_date"])
        notes = extract_meeting_notes(row["transcript"], meeting_date, provider=provider)
        pred_items = [item.model_dump() for item in notes.action_items]
        gold_items = row["ground_truth"]["action_items"]
        gold_decisions = row["ground_truth"]["decisions"]

        matched = _match_items(pred_items, gold_items)
        owner_correct = sum(
            1 for p, g in matched if p["owner"].strip().lower() == g["owner"].strip().lower()
        )
        date_correct = sum(1 for p, g in matched if p["due_date"] == g["due_date"])
        dec_matched = _match_count(notes.decisions, gold_decisions)

        if len(gold_items) == 0:
            no_task_hallucinations += len(pred_items)

        total_pred += len(pred_items)
        total_gold += len(gold_items)
        total_matched += len(matched)
        total_owner_correct += owner_correct
        total_date_correct += date_correct
        total_dec_gold += len(gold_decisions)
        total_dec_matched += dec_matched

        precision = len(matched) / len(pred_items) if pred_items else (1.0 if not gold_items else 0.0)
        recall = len(matched) / len(gold_items) if gold_items else 1.0
        per_meeting.append(
            {
                "id": row["id"],
                "title": row["title"],
                "meeting_date": row["meeting_date"],
                "gold_tasks": len(gold_items),
                "pred_tasks": len(pred_items),
                "matched_tasks": len(matched),
                "precision": round(precision, 4),
                "recall": round(recall, 4),
                "owner_correct": owner_correct,
                "date_correct": date_correct,
                "gold_decisions": len(gold_decisions),
                "matched_decisions": dec_matched,
                "extraction_mode": notes.extraction_mode,
                "warnings": notes.warnings,
            }
        )

    overall_precision = total_matched / total_pred if total_pred else 1.0
    overall_recall = total_matched / total_gold if total_gold else 1.0
    owner_acc = total_owner_correct / total_matched if total_matched else 0.0
    date_acc = total_date_correct / total_matched if total_matched else 0.0
    dec_recall = total_dec_matched / total_dec_gold if total_dec_gold else 1.0

    summary = {
        "dataset": "samples/eval_meetings.jsonl (5 scripted sample meetings)",
        "extraction_mode": provider,
        "meetings_evaluated": len(rows),
        "total_gold_tasks": total_gold,
        "total_pred_tasks": total_pred,
        "total_matched_tasks": total_matched,
        "action_item_precision": round(overall_precision, 4),
        "action_item_recall": round(overall_recall, 4),
        "owner_accuracy": round(owner_acc, 4),
        "date_accuracy": round(date_acc, 4),
        "decision_recall": round(dec_recall, 4),
        "no_action_items_hallucinations": no_task_hallucinations,
        "per_meeting": per_meeting,
    }
    return summary


def format_report(summary: dict) -> str:
    lines = [
        "Meeting Notes Extraction Evaluation (5 Scripted Sample Meetings)",
        f"Mode: {summary['extraction_mode']}",
        "=" * 78,
        f"{'Meeting':<24} {'Gold':>4} {'Pred':>4} {'Match':>5} {'Owner':>6} {'Date':>6} {'Dec':>6}",
        "-" * 78,
    ]
    for m in summary["per_meeting"]:
        owner_str = f"{m['owner_correct']}/{m['matched_tasks']}" if m["matched_tasks"] else "n/a"
        date_str = f"{m['date_correct']}/{m['matched_tasks']}" if m["matched_tasks"] else "n/a"
        dec_str = f"{m['matched_decisions']}/{m['gold_decisions']}" if m["gold_decisions"] else "n/a"
        lines.append(
            f"{m['id']:<24} {m['gold_tasks']:>4} {m['pred_tasks']:>4} "
            f"{m['matched_tasks']:>5} {owner_str:>6} {date_str:>6} {dec_str:>6}"
        )
    lines.extend(
        [
            "-" * 78,
            f"Action-item precision : {summary['action_item_precision'] * 100:.1f}% "
            f"({summary['total_matched_tasks']}/{summary['total_pred_tasks']})",
            f"Action-item recall    : {summary['action_item_recall'] * 100:.1f}% "
            f"({summary['total_matched_tasks']}/{summary['total_gold_tasks']})",
            f"Owner accuracy        : {summary['owner_accuracy'] * 100:.1f}%",
            f"Date accuracy         : {summary['date_accuracy'] * 100:.1f}%",
            f"Decision recall       : {summary['decision_recall'] * 100:.1f}%",
            f"Hallucinated tasks on no-action-items meeting: {summary['no_action_items_hallucinations']}",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    summary = run_evaluation(provider="deterministic")
    RESULTS_JSON.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    report = format_report(summary)
    RESULTS_TXT.write_text(report, encoding="utf-8")
    print(report, end="")
    if summary["no_action_items_hallucinations"] > 0:
        print("FAIL: hallucinated tasks detected on no-action-items meeting.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
