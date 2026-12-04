"""Signals and the rules score. Pure pandas, no Streamlit, no API calls.

Two steps:
1. compute_signals(): joins the CRM record with usage and support data and
   derives one row of signals per account (usage trend, seat utilisation,
   open tickets, days to renewal, ...). This join is the "shared customer
   record" in miniature.
2. score_accounts(): turns signals into points, a tier and a list of
   human-readable reasons, each tagged with a stable code. Claude later
   cites those codes, which is how the app checks that an explanation is
   grounded in this account's actual data.

The ranking is deterministic and fully explained by cockpit/config.py.
Claude never decides which accounts are on the list.
"""
import pandas as pd

from cockpit import config as C

RECENT_WEEKS = range(0, 4)   # weeks_ago 0-3
PRIOR_WEEKS = range(4, 8)    # weeks_ago 4-7


def _pct(x):
    return f"{x * 100:.0f}%"


def compute_signals(companies, usage, tickets):
    """One row per account: the CRM fields plus derived usage/support signals."""
    recent = (usage[usage["weeks_ago"].isin(RECENT_WEEKS)]
              .groupby("account_key")["active_users"].mean().rename("active_users_recent"))
    prior = (usage[usage["weeks_ago"].isin(PRIOR_WEEKS)]
             .groupby("account_key")["active_users"].mean().rename("active_users_prior"))

    open_t = tickets[tickets["status"] == "open"]
    open_count = open_t.groupby("account_key").size().rename("open_tickets")
    open_p1 = open_t[open_t["priority"] == "P1"].groupby("account_key").size().rename("open_p1")
    oldest = open_t.groupby("account_key")["opened_days_ago"].max().rename("oldest_open_ticket_days")
    p1_age = (open_t[open_t["priority"] == "P1"].groupby("account_key")["opened_days_ago"]
              .max().rename("oldest_open_p1_days"))

    df = (companies.set_index("account_key")
          .join([recent, prior, open_count, open_p1, oldest, p1_age])
          .reset_index())
    for col in ("open_tickets", "open_p1"):
        df[col] = df[col].fillna(0).astype(int)
    for col in ("oldest_open_ticket_days", "oldest_open_p1_days"):
        df[col] = df[col].fillna(0).astype(int)
    df["active_users_recent"] = df["active_users_recent"].fillna(0.0)
    df["active_users_prior"] = df["active_users_prior"].fillna(0.0)

    # A brand-new account has no prior period; treat its trend as unknown (0),
    # not as infinite growth or a -100% drop.
    df["usage_change"] = [
        (r - p) / p if p > 0 else 0.0
        for r, p in zip(df["active_users_recent"], df["active_users_prior"])
    ]
    df["utilisation"] = [
        r / s if s > 0 else 0.0
        for r, s in zip(df["active_users_recent"], df["contract_seats"])
    ]
    return df


def _reasons_for(row):
    """List of reasons for one account. Each reason:
    {code, kind (risk|opportunity|timing), points, label}."""
    reasons = []

    def add(code, kind, points, label):
        reasons.append({"code": code, "kind": kind, "points": points, "label": label})

    change = row["usage_change"]
    if change <= C.USAGE_DROP_SEVERE:
        add("usage_decline", "risk", C.POINTS_USAGE_SEVERE,
            f"Weekly active users down {_pct(-change)} vs the prior 4 weeks")
    elif change <= C.USAGE_DROP_MODERATE:
        add("usage_decline", "risk", C.POINTS_USAGE_MODERATE,
            f"Weekly active users down {_pct(-change)} vs the prior 4 weeks")

    util = row["utilisation"]
    onboarding = row["customer_since_days"] < C.ONBOARDING_WINDOW_DAYS
    if onboarding and util < C.ONBOARDING_UTILISATION:
        add("onboarding_drift", "risk", C.POINTS_ONBOARDING_DRIFT,
            f"Customer for {row['customer_since_days']} days, only {_pct(util)} of seats active")
    elif util < C.UTILISATION_LOW:
        add("low_utilisation", "risk", C.POINTS_UTILISATION_LOW,
            f"Only {_pct(util)} of {row['contract_seats']} seats active")
    elif util < C.UTILISATION_SOFT:
        add("low_utilisation", "risk", C.POINTS_UTILISATION_SOFT,
            f"{_pct(util)} of {row['contract_seats']} seats active")
    elif util >= C.UTILISATION_EXPANSION:
        add("expansion_signal", "opportunity", C.POINTS_EXPANSION,
            f"{_pct(util)} of {row['contract_seats']} seats active, at or over contract")

    if row["open_p1"] > 0:
        noun = "ticket" if row["open_p1"] == 1 else "tickets"
        add("open_p1", "risk", C.POINTS_OPEN_P1,
            f"{row['open_p1']} open P1 {noun}, open for {row['oldest_open_p1_days']} days")
    if row["open_tickets"] >= C.OPEN_TICKETS_HEAVY:
        add("ticket_load", "risk", C.POINTS_TICKETS_HEAVY,
            f"{row['open_tickets']} open support tickets")

    days = row["renewal_in_days"]
    if days <= C.RENEWAL_NEAR_DAYS:
        add("renewal_window", "timing", C.POINTS_RENEWAL_NEAR, f"Renews in {days} days")
    elif days <= C.RENEWAL_UPCOMING_DAYS:
        add("renewal_window", "timing", C.POINTS_RENEWAL_UPCOMING, f"Renews in {days} days")

    sentiment = row["csm_sentiment"]
    pts = C.POINTS_SENTIMENT.get(sentiment, 0)
    if pts:
        add("csm_sentiment", "risk", pts, f"CSM sentiment: {sentiment}")

    if row["last_touch_days"] > C.NO_TOUCH_DAYS:
        add("no_recent_touch", "risk", C.POINTS_NO_TOUCH,
            f"No CSM touch logged in {row['last_touch_days']} days")
    return reasons


def tier_for(score):
    if score >= C.TIER_ACT_MIN:
        return C.TIER_ACT
    if score >= C.TIER_WATCH_MIN:
        return C.TIER_WATCH
    return C.TIER_HEALTHY


def default_play(row, reasons):
    """The rules' own pick of play. Used as the suggestion when Claude is
    unavailable, and passed to Claude as a starting point it may overrule."""
    codes = {r["code"] for r in reasons}
    risk_points = sum(r["points"] for r in reasons if r["kind"] == "risk")
    if "open_p1" in codes:
        return "support_escalation"
    if row["renewal_in_days"] <= 90 and risk_points >= 20:
        return "renewal_prep"
    if row["csm_sentiment"] == "Concerned" and row["arr_eur"] >= C.EXEC_ARR_MIN:
        return "exec_check_in"
    if codes & {"usage_decline", "low_utilisation", "onboarding_drift", "no_recent_touch", "ticket_load"}:
        return "adoption_outreach"
    return "value_review"


def score_accounts(signals):
    """Adds score, tier, reasons and default_play; sorted most urgent first
    (score, then ARR, so the bigger account wins a tie)."""
    df = signals.copy()
    df["reasons"] = [_reasons_for(row) for _, row in df.iterrows()]
    df["score"] = [sum(r["points"] for r in rs) for rs in df["reasons"]]
    df["tier"] = df["score"].map(tier_for)
    df["default_play"] = [default_play(row, rs) for (_, row), rs in zip(df.iterrows(), df["reasons"])]
    df["top_reason"] = [
        # Ties go to a risk or opportunity signal over plain renewal timing.
        max(rs, key=lambda r: (r["points"], r["kind"] != "timing"))["label"] if rs else "No flags"
        for rs in df["reasons"]
    ]
    return df.sort_values(["score", "arr_eur"], ascending=[False, False]).reset_index(drop=True)


def build_book(companies, usage, tickets):
    return score_accounts(compute_signals(companies, usage, tickets))


def fact_sheet(row, usage, tickets):
    """Everything Claude is allowed to know about one account, as plain data.
    Also the input to the suggestion cache key, so changing any fact here
    invalidates a cached suggestion."""
    weekly = (usage[usage["account_key"] == row["account_key"]]
              .sort_values("weeks_ago", ascending=False)["active_users"].tolist())
    open_t = tickets[(tickets["account_key"] == row["account_key"]) & (tickets["status"] == "open")]
    return {
        "account": row["name"],
        "segment": row["segment"],
        "arr_eur": int(row["arr_eur"]),
        "contract_seats": int(row["contract_seats"]),
        "renewal_in_days": int(row["renewal_in_days"]),
        "customer_since_days": int(row["customer_since_days"]),
        "csm_sentiment": row["csm_sentiment"],
        "csm_note": row["sentiment_note"],
        "days_since_last_csm_touch": int(row["last_touch_days"]),
        "weekly_active_users_oldest_to_newest": [int(v) for v in weekly],
        "usage_change_last4_vs_prior4": round(float(row["usage_change"]), 3),
        "seat_utilisation": round(float(row["utilisation"]), 3),
        "open_tickets": [
            {"priority": t.priority, "subject": t.subject, "opened_days_ago": int(t.opened_days_ago)}
            for t in open_t.itertuples()
        ],
        "score": int(row["score"]),
        "tier": row["tier"],
        "reasons": [{"code": r["code"], "label": r["label"], "points": r["points"]} for r in row["reasons"]],
        "rules_suggested_play": row["default_play"],
    }
