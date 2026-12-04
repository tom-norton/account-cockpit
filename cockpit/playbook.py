"""The fixed set of plays a next step can come from.

Claude picks one of these and fills in the specifics; it cannot invent a
new play. That keeps suggestions predictable, reviewable and testable, and
mirrors how a CS ops team actually designs plays: a small menu the whole
team understands, applied with judgement per account.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Play:
    id: str
    name: str
    when: str           # when this play is the right one (shown to Claude and the CSM)
    task_type: str      # HubSpot hs_task_type: CALL, EMAIL or TODO
    priority: str       # HubSpot hs_task_priority: HIGH, MEDIUM or LOW
    due_in_days: int


PLAYS = [
    Play(
        id="support_escalation",
        name="Support escalation",
        when="An open P1 or a pile-up of open tickets is hurting the customer. "
             "Get the right engineer engaged, set a clear update cadence and own "
             "the communication until it is resolved.",
        task_type="CALL", priority="HIGH", due_in_days=1,
    ),
    Play(
        id="renewal_prep",
        name="Renewal prep",
        when="Renewal is close and at least one risk signal is present. Confirm "
             "the decision maker and process, address the risk directly, and "
             "line up proof of value before the commercial conversation.",
        task_type="CALL", priority="HIGH", due_in_days=2,
    ),
    Play(
        id="exec_check_in",
        name="Exec check-in",
        when="A large account where the relationship itself is at risk "
             "(concerned sentiment, a sponsor change, a budget review). Bring in "
             "a leader on our side to meet their sponsor.",
        task_type="TODO", priority="HIGH", due_in_days=3,
    ),
    Play(
        id="adoption_outreach",
        name="Adoption outreach",
        when="Usage is falling, seats are sitting idle, or a new customer has "
             "not got going. Find out what is blocking them and offer targeted "
             "enablement for the teams that have gone quiet.",
        task_type="EMAIL", priority="MEDIUM", due_in_days=3,
    ),
    Play(
        id="value_review",
        name="Value review",
        when="The account is healthy or growing and a renewal or expansion "
             "conversation is coming. Show the outcomes they got, using their "
             "own usage numbers, and agree next-period goals.",
        task_type="TODO", priority="MEDIUM", due_in_days=7,
    ),
]

PLAYS_BY_ID = {p.id: p for p in PLAYS}
PLAY_IDS = [p.id for p in PLAYS]


def get_play(play_id):
    return PLAYS_BY_ID[play_id]
