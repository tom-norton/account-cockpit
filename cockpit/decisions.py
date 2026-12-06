"""Append-only log of what the CSM decided about each suggestion.

Every approve, edit-then-approve and reject is written as one JSON line, with
what Claude drafted next to what the person actually sent. That pairing is
the raw material for judging the drafts later (how often are they approved
untouched, edited, rejected, and why), which is how "people decide" becomes
something you can measure rather than a slogan.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parent.parent / "decisions.jsonl"


def record(account_key, account_name, draft, decision, final_subject=None, final_body=None,
           reject_reason=None, reject_note=None, hubspot_task_id=None, mode="demo", path=LOG_PATH):
    edited = decision == "approved" and (
        final_subject != draft.get("task_subject") or final_body != draft.get("task_body"))
    entry = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": mode,
        "account_key": account_key,
        "account": account_name,
        "decision": "approved_with_edits" if edited else decision,
        "play_id": draft.get("play_id"),
        "draft_source": draft.get("source"),
        "draft_subject": draft.get("task_subject"),
        "draft_body": draft.get("task_body"),
        "final_subject": final_subject,
        "final_body": final_body,
        "reject_reason": reject_reason,
        "reject_note": reject_note,
        "hubspot_task_id": hubspot_task_id,
    }
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    except OSError:
        pass  # read-only hosting: the in-session log in the UI still has it
    return entry
