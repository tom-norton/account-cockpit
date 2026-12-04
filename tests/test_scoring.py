import pytest

from cockpit import config as C
from cockpit import scoring
from tests.conftest import company, frames, weekly


def score_one(usage_recent=70, usage_prior=70, tickets=(), **overrides):
    c = company(**overrides)
    cs, us, ts = frames([c], weekly(c["account_key"], usage_recent, usage_prior), tickets)
    book = scoring.build_book(cs, us, ts)
    row = book.iloc[0]
    return row, {r["code"]: r for r in row["reasons"]}


def test_healthy_account_scores_zero():
    row, reasons = score_one()
    assert row["score"] == 0
    assert row["tier"] == C.TIER_HEALTHY
    assert reasons == {}
    assert row["default_play"] == "value_review"


def test_usage_decline_thresholds():
    _, r = score_one(usage_recent=60, usage_prior=100)   # -40%
    assert r["usage_decline"]["points"] == C.POINTS_USAGE_SEVERE
    _, r = score_one(usage_recent=80, usage_prior=100)   # -20%
    assert r["usage_decline"]["points"] == C.POINTS_USAGE_MODERATE
    _, r = score_one(usage_recent=90, usage_prior=100)   # -10%: no flag
    assert "usage_decline" not in r


def test_usage_decline_label_uses_real_numbers():
    _, r = score_one(usage_recent=58, usage_prior=100)
    assert "42%" in r["usage_decline"]["label"]


def test_new_account_with_no_prior_usage_is_not_a_decline():
    c = company(customer_since_days=20)
    rows = [{"account_key": c["account_key"], "weeks_ago": w, "active_users": 30 if w < 3 else 0} for w in range(12)]
    cs, us, ts = frames([c], rows)
    row = scoring.build_book(cs, us, ts).iloc[0]
    codes = {r["code"] for r in row["reasons"]}
    assert "usage_decline" not in codes
    assert "onboarding_drift" in codes


def test_onboarding_drift_replaces_low_utilisation_for_new_customers():
    _, r = score_one(usage_recent=20, usage_prior=15, customer_since_days=60)
    assert "onboarding_drift" in r and "low_utilisation" not in r


def test_expansion_is_an_opportunity_not_a_risk():
    _, r = score_one(usage_recent=99, usage_prior=95)
    assert r["expansion_signal"]["kind"] == "opportunity"


def test_open_p1_drives_support_escalation():
    tickets = [{"account_key": "test.example", "ticket_id": "T-1", "priority": "P1",
                "status": "open", "opened_days_ago": 3, "subject": "Down"}]
    row, r = score_one(tickets=tickets)
    assert r["open_p1"]["points"] == C.POINTS_OPEN_P1
    assert "3 days" in r["open_p1"]["label"]
    assert row["default_play"] == "support_escalation"


def test_closed_tickets_are_ignored():
    tickets = [{"account_key": "test.example", "ticket_id": f"T-{i}", "priority": "P1",
                "status": "closed", "opened_days_ago": 30, "subject": "Old"} for i in range(5)]
    row, r = score_one(tickets=tickets)
    assert "open_p1" not in r and "ticket_load" not in r


def test_renewal_with_risk_is_renewal_prep_but_healthy_renewal_is_value_review():
    row, _ = score_one(renewal_in_days=40, csm_sentiment="Concerned")
    assert row["default_play"] == "renewal_prep"
    row, _ = score_one(renewal_in_days=40)
    assert row["default_play"] == "value_review"


def test_exec_check_in_only_for_large_accounts():
    row, _ = score_one(csm_sentiment="Concerned", arr_eur=C.EXEC_ARR_MIN)
    assert row["default_play"] == "exec_check_in"
    row, _ = score_one(csm_sentiment="Concerned", arr_eur=C.EXEC_ARR_MIN - 1)
    assert row["default_play"] != "exec_check_in"


@pytest.mark.parametrize("score,tier", [(0, C.TIER_HEALTHY), (C.TIER_WATCH_MIN, C.TIER_WATCH),
                                        (C.TIER_ACT_MIN - 1, C.TIER_WATCH), (C.TIER_ACT_MIN, C.TIER_ACT)])
def test_tier_boundaries(score, tier):
    assert scoring.tier_for(score) == tier


def test_score_is_sum_of_reason_points(demo):
    book = scoring.build_book(*demo)
    for _, row in book.iterrows():
        assert row["score"] == sum(r["points"] for r in row["reasons"])


def test_book_sorted_by_score_then_arr(demo):
    book = scoring.build_book(*demo)
    keys = list(zip(book["score"], book["arr_eur"]))
    assert keys == sorted(keys, key=lambda k: (-k[0], -k[1]))


def test_demo_book_tells_the_intended_stories(demo):
    """Guards the demo narrative: if a generator or threshold change moves
    these accounts, the demo (and the cached Claude drafts) need a look."""
    book = scoring.build_book(*demo).set_index("name")
    assert book.loc["Halvorsen Freight", "tier"] == C.TIER_ACT
    assert book.loc["Halvorsen Freight", "default_play"] == "renewal_prep"
    assert book.loc["Brightwater Clinics", "default_play"] == "support_escalation"
    assert book.loc["Orchard & Vale", "default_play"] == "adoption_outreach"
    assert book.loc["Kestrel Capital", "default_play"] == "exec_check_in"
    assert book.loc["Lumen Robotics", "default_play"] == "value_review"
    assert (book["tier"] == C.TIER_HEALTHY).sum() > len(book) / 2  # a real book is mostly healthy


def test_fact_sheet_contains_only_this_account(demo):
    companies, usage, tickets = demo
    book = scoring.build_book(companies, usage, tickets)
    row = book.iloc[0]
    facts = scoring.fact_sheet(row, usage, tickets)
    assert facts["account"] == row["name"]
    assert len(facts["weekly_active_users_oldest_to_newest"]) == 12
    assert {r["code"] for r in facts["reasons"]} == {r["code"] for r in row["reasons"]}
