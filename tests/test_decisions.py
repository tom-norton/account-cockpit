import json

from cockpit import decisions

DRAFT = {"play_id": "renewal_prep", "source": "claude", "task_subject": "S", "task_body": "B"}


def test_untouched_approval(tmp_path):
    p = tmp_path / "log.jsonl"
    e = decisions.record("k", "Acme", DRAFT, "approved", "S", "B", path=p)
    assert e["decision"] == "approved"
    assert json.loads(p.read_text())["draft_subject"] == "S"


def test_edited_approval_is_distinguished(tmp_path):
    e = decisions.record("k", "Acme", DRAFT, "approved", "S edited", "B", path=tmp_path / "l.jsonl")
    assert e["decision"] == "approved_with_edits"
    assert e["draft_subject"] == "S" and e["final_subject"] == "S edited"


def test_rejection_keeps_reason(tmp_path):
    e = decisions.record("k", "Acme", DRAFT, "rejected", reject_reason="Wrong play", path=tmp_path / "l.jsonl")
    assert e["decision"] == "rejected" and e["reject_reason"] == "Wrong play"


def test_rejection_keeps_note_and_draft(tmp_path):
    e = decisions.record("k", "Acme", DRAFT, "rejected", reject_reason="Already handled",
                         reject_note="Spoke to them yesterday", path=tmp_path / "l.jsonl")
    assert e["reject_note"] == "Spoke to them yesterday"
    assert e["draft_subject"] == "S" and e["final_subject"] is None
