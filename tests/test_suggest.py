"""Claude is mocked here: these tests check the guard rails around the call
(schema, grounding, fallbacks, cache), not the model's writing."""
import json
from types import SimpleNamespace

import pytest

from cockpit import scoring, suggest
from cockpit.playbook import PLAY_IDS


@pytest.fixture
def facts(demo):
    companies, usage, tickets = demo
    book = scoring.build_book(companies, usage, tickets)
    row = book[book["name"] == "Halvorsen Freight"].iloc[0]
    return scoring.fact_sheet(row, usage, tickets)


class FakeClient:
    def __init__(self, payload=None, stop_reason="end_turn", exc=None):
        self.calls = []
        self._payload, self._stop, self._exc = payload, stop_reason, exc
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._exc:
            raise self._exc
        text = self._payload if isinstance(self._payload, str) else json.dumps(self._payload)
        return SimpleNamespace(stop_reason=self._stop, model=kwargs["model"],
                               content=[SimpleNamespace(type="text", text=text)])


def good_payload(**overrides):
    p = {"play_id": "renewal_prep",
         "why": "Weekly active users fell 42% after the champion left, and it renews in 41 days.",
         "signals_cited": ["usage_decline", "renewal_window", "csm_note"],
         "task_subject": "Halvorsen Freight: meet the new Head of Operations",
         "task_body": "Goal: re-establish a sponsor.\nBring: usage trend.\nAsk: who signs the renewal?"}
    p.update(overrides)
    return p


def test_schema_enum_is_the_playbook():
    assert suggest.SCHEMA["properties"]["play_id"]["enum"] == PLAY_IDS
    assert suggest.SCHEMA["additionalProperties"] is False


def test_good_draft_passes_through(facts):
    client = FakeClient(good_payload())
    d = suggest.draft_with_claude(client, facts)
    assert d["source"] == "claude"
    assert d["play_id"] == "renewal_prep"
    assert d["signals_cited"] == ["usage_decline", "renewal_window", "csm_note"]
    call = client.calls[0]
    assert call["model"] == suggest.MODEL
    assert call["output_config"]["format"]["schema"] == suggest.SCHEMA
    assert json.loads(call["messages"][0]["content"]) == facts


def test_signals_not_true_of_this_account_are_dropped(facts):
    d = suggest.draft_with_claude(FakeClient(good_payload(signals_cited=["usage_decline", "open_p1"])), facts)
    assert d["signals_cited"] == ["usage_decline"]


def test_ungrounded_draft_falls_back_to_rules(facts):
    d = suggest.draft_with_claude(FakeClient(good_payload(signals_cited=["open_p1", "made_up"])), facts)
    assert d["source"] == "rules"
    assert "did not cite" in d["source_note"]


@pytest.mark.parametrize("client,note", [
    (None, "no Claude API key"),
    (FakeClient(stop_reason="refusal", payload="{}"), "declined"),
    (FakeClient(payload="not json"), "invalid JSON"),
    (FakeClient(exc=TimeoutError()), "TimeoutError"),
])
def test_every_failure_returns_a_rules_draft(facts, client, note):
    d = suggest.draft_with_claude(client, facts)
    assert d["source"] == "rules"
    assert note in d["source_note"]
    assert d["play_id"] == facts["rules_suggested_play"]


def test_long_subject_is_trimmed(facts):
    d = suggest.draft_with_claude(FakeClient(good_payload(task_subject="x" * 200)), facts)
    assert len(d["task_subject"]) <= 80


def test_cache_hit_only_for_identical_facts(facts):
    cache = {"halvorsen-freight.example": {"facts_hash": suggest.facts_hash(facts), "model": "m",
                                           "generated_on": "2026-12-05", "draft": good_payload()}}
    hit = suggest.from_cache(cache, "halvorsen-freight.example", facts)
    assert hit["source"] == "cache" and hit["play_id"] == "renewal_prep"
    changed = dict(facts, renewal_in_days=facts["renewal_in_days"] + 1)
    assert suggest.from_cache(cache, "halvorsen-freight.example", changed) is None


def test_committed_cache_is_current(demo):
    """Every cached draft must match today's demo facts; a stale cache means
    the hosted demo would silently show rules drafts instead."""
    from cockpit import config as C
    from cockpit.sources import DATA_DIR
    cache = suggest.load_cache(DATA_DIR / "suggestions_cache.json")
    if not cache:
        pytest.skip("No suggestion cache committed yet")
    companies, usage, tickets = demo
    book = scoring.build_book(companies, usage, tickets)
    flagged = book[book["tier"].isin([C.TIER_ACT, C.TIER_WATCH])]
    for _, row in flagged.iterrows():
        facts = scoring.fact_sheet(row, usage, tickets)
        assert suggest.from_cache(cache, row["account_key"], facts) is not None, row["name"]
