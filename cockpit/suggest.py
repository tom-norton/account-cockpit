"""Claude drafts the "why" and the next step. A person approves it.

For each flagged account Claude gets one fact sheet (scoring.fact_sheet) and
returns structured JSON: which play from the fixed playbook, a short
explanation that cites this account's actual signals, and a task subject and
body the CSM can edit before approving.

Guard rails, all enforced in code rather than hoped for in the prompt:
- the response is constrained to a JSON schema whose play_id is an enum of
  the playbook's ids, so Claude cannot invent a play;
- signals_cited is filtered to codes that actually fired for this account,
  and a draft that cites none is treated as ungrounded and replaced by the
  rules draft;
- any failure (no API key, refusal, network error, bad JSON) falls back to a
  rules-only draft, labelled as such in the UI. The list never breaks.

Claude never ranks accounts and never writes to HubSpot. scoring.py ranks;
the CSM's click writes.
"""
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel, ValidationError

from cockpit.playbook import PLAYS, PLAY_IDS, get_play

MODEL = "claude-opus-5-5"
EFFORT = "low"
PROMPT_VERSION = "2026-12-05.1"
# Facts Claude may cite that are not scored reasons.
EXTRA_CITABLE = {"csm_note", "open_tickets", "weekly_usage", "seat_count", "arr"}


class Suggestion(BaseModel):
    play_id: str
    why: str
    signals_cited: list[str]
    task_subject: str
    task_body: str


SCHEMA = {
    "type": "object",
    "properties": {
        "play_id": {"type": "string", "enum": PLAY_IDS},
        "why": {"type": "string"},
        "signals_cited": {"type": "array", "items": {"type": "string"}},
        "task_subject": {"type": "string"},
        "task_body": {"type": "string"},
    },
    "required": ["play_id", "why", "signals_cited", "task_subject", "task_body"],
    "additionalProperties": False,
}


def _playbook_text():
    return "\n".join(f"- {p.id} ({p.name}): {p.when}" for p in PLAYS)


SYSTEM_PROMPT = f"""You help a customer success manager (CSM) plan their day. A rules \
score has already decided this account needs attention; your job is to explain why in \
plain words and draft one next step the CSM will review, edit and approve or reject.

You receive one account's fact sheet as JSON. It is the only source of truth. Do not \
invent people, events, numbers or history that are not in it.

Pick exactly one play from this playbook:
{_playbook_text()}

The fact sheet includes rules_suggested_play. Use it unless the facts clearly point to a \
different play; if you change it, the why must make the reason obvious.

Write:
- why: 2 or 3 sentences, at most 70 words, for a busy CSM. Lead with what matters most. \
Use the specific numbers and facts (for example "weekly active users down 42%", \
"renews in 41 days", the CSM note). No generic advice and no filler such as "it is \
important to" or "proactively engage". If signals point in different directions, say so.
- signals_cited: the codes of the facts your why relies on. Use the reason codes from \
the fact sheet, plus any of these when you rely on them: {", ".join(sorted(EXTRA_CITABLE))}.
- task_subject: an imperative task title of at most 80 characters, starting with the \
account name and a colon, for example "Halvorsen Freight: meet the new Head of Operations".
- task_body: 3 to 5 short plain-text lines (no markdown headings or bold), covering the \
goal of the touch, what to prepare or bring, and the one question to get answered.

Write in British English, in a direct, practical tone."""


def facts_hash(facts):
    payload = json.dumps(facts, sort_keys=True) + PROMPT_VERSION + MODEL
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def _valid_codes(facts):
    return {r["code"] for r in facts["reasons"]} | EXTRA_CITABLE


def rules_draft(facts, note="Rules draft"):
    """A deterministic draft built from the fact sheet alone, used when
    Claude is unavailable or its answer fails validation."""
    play = get_play(facts["rules_suggested_play"])
    reasons = sorted(facts["reasons"], key=lambda r: -r["points"])
    top = [r["label"] for r in reasons[:3]] or ["No flags"]
    why = "; ".join(top) + "."
    body = "\n".join([
        f"Play: {play.name}.",
        f"Signals: {why}",
        f"Context from the CSM note: {facts['csm_note']}",
    ])
    return {
        "play_id": play.id,
        "why": why,
        "signals_cited": [r["code"] for r in reasons[:3]],
        "task_subject": f"{facts['account']}: {play.name.lower()}"[:80],
        "task_body": body,
        "source": "rules",
        "source_note": note,
    }


def _clean(s, facts):
    """Validate and normalise one parsed Suggestion. Returns a dict or None."""
    if s.play_id not in PLAY_IDS:
        return None
    valid = _valid_codes(facts)
    cited = [c for c in dict.fromkeys(s.signals_cited) if c in valid]
    if not cited:
        return None  # ungrounded: cites nothing that is actually true of this account
    subject = s.task_subject.strip()
    if len(subject) > 80:
        subject = subject[:79].rstrip() + "…"
    return {
        "play_id": s.play_id,
        "why": s.why.strip(),
        "signals_cited": cited,
        "task_subject": subject,
        "task_body": s.task_body.strip(),
    }


def make_client():
    """Anthropic client if a key is configured, else None (rules drafts only)."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    import anthropic
    return anthropic.Anthropic()


def draft_with_claude(client, facts):
    """One account -> one draft dict. Never raises: any failure returns a
    rules draft whose source_note says what went wrong."""
    if client is None:
        return rules_draft(facts, "Rules draft (no Claude API key configured)")
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": json.dumps(facts, indent=1)}],
        )
    except Exception as exc:  # network, auth, rate limit: the list must still render
        return rules_draft(facts, f"Rules draft (Claude call failed: {type(exc).__name__})")

    if response.stop_reason == "refusal":
        return rules_draft(facts, "Rules draft (Claude declined this request)")
    text = next((b.text for b in response.content if b.type == "text"), "")
    try:
        parsed = Suggestion.model_validate_json(text)
    except ValidationError:
        return rules_draft(facts, "Rules draft (Claude returned invalid JSON)")
    cleaned = _clean(parsed, facts)
    if cleaned is None:
        return rules_draft(facts, "Rules draft (Claude's draft did not cite this account's signals)")
    cleaned["source"] = "claude"
    cleaned["source_note"] = f"Drafted by Claude ({MODEL})"
    cleaned["model"] = getattr(response, "model", MODEL)
    return cleaned


def draft_many(client, facts_list, max_workers=4):
    """Drafts for several accounts in parallel, same order as facts_list."""
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        return list(pool.map(lambda f: draft_with_claude(client, f), facts_list))


def load_cache(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def from_cache(cache, account_key, facts):
    """A cached draft only counts if it was made from exactly these facts,
    with this prompt version and model."""
    entry = cache.get(account_key)
    if entry and entry.get("facts_hash") == facts_hash(facts):
        draft = dict(entry["draft"])
        draft["source"] = "cache"
        draft["source_note"] = f"Drafted by Claude ({entry.get('model', MODEL)}), cached {entry.get('generated_on', '')}".strip()
        return draft
    return None
