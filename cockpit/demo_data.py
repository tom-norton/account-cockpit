"""Seeded generator for the demo book of business.

The vendor is a fictional B2B SaaS company and every customer is made up
(domains use the reserved `.example` TLD). Each account is built from an
archetype -- a usage cliff before renewal, a P1 fire, a stalled new customer,
an expansion candidate -- so the demo has real situations a CSM would
recognise, plus a healthy majority, the way a real book looks.

Dates are stored as offsets from "today" (renewal_in_days, weeks_ago, ...),
not absolute dates, so the demo never goes stale: an account that renews in
41 days renews in 41 days whenever the app is opened. The HubSpot seed
script turns these offsets into real dates at seeding time.

Re-running with the same seed reproduces the same CSVs byte for byte. Tune
by editing ACCOUNTS or the archetype functions and re-running, never by
hand-editing rows.
"""
import numpy as np
import pandas as pd

SEED = 20261204
WEEKS = 12

COMPANY_COLUMNS = [
    "account_key", "name", "segment", "arr_eur", "contract_seats",
    "renewal_in_days", "customer_since_days", "csm_sentiment",
    "sentiment_note", "last_touch_days",
]
USAGE_COLUMNS = ["account_key", "weeks_ago", "active_users"]
TICKET_COLUMNS = ["account_key", "ticket_id", "priority", "status", "opened_days_ago", "subject"]

# name, segment, arr_eur, seats, renewal_in_days, customer_since_days,
# sentiment, note, last_touch_days, archetype
ACCOUNTS = [
    ("Halvorsen Freight", "Enterprise", 186_000, 420, 41, 1_150, "Concerned",
     "Our champion, the Head of Operations, left six weeks ago. Her replacement has not logged in yet.",
     38, "usage_cliff"),
    ("Brightwater Clinics", "Mid-Market", 64_000, 150, 210, 640, "Neutral",
     "Scheduling sync with their EHR broke after their upgrade last week. The IT lead is frustrated.",
     6, "p1_fire"),
    ("Orchard & Vale", "Mid-Market", 48_000, 120, 300, 72, "Neutral",
     "Kick-off went well, but their admin went on leave straight after it.",
     52, "stalled_onboarding"),
    ("Kestrel Capital", "Enterprise", 242_000, 380, 150, 1_900, "Concerned",
     "The CFO asked for a usage and ROI summary ahead of their next budget review.",
     21, "exec_risk"),
    ("Lumen Robotics", "Mid-Market", 72_000, 160, 78, 820, "Positive",
     "They are hiring heavily in support and asked about adding another team.",
     12, "expansion"),
    ("Tidewell Insurance", "Enterprise", 158_000, 350, 260, 1_400, "Neutral",
     "Steady account. The next quarterly check-in is already booked.",
     30, "slow_decline"),
    ("Northgate Retail", "Mid-Market", 56_000, 140, 28, 1_050, "Positive",
     "Happy customer. The renewal paperwork is with their procurement team.",
     9, "renewal_healthy"),
    ("Pemberton Labs", "SMB", 18_000, 40, 190, 500, "Neutral",
     "Several small how-to questions this month, nothing urgent.",
     15, "ticket_noise"),
    ("Corvid Analytics", "SMB", 22_000, 50, 112, 700, "Neutral",
     "No recent contact. The last QBR was cancelled by the customer.",
     74, "gone_dark"),
    ("Saltmarsh Energy", "Enterprise", 205_000, 450, 95, 1_600, "Neutral",
     "Two business units use the product heavily. A third barely uses it.",
     19, "partial_adoption"),
    ("Fernhill Education", "Mid-Market", 41_000, 110, 55, 900, "Concerned",
     "They moved budget to a competitor pilot in one region.",
     27, "competitive_threat"),
    ("Juniper Mobility", "SMB", 15_000, 35, 240, 95, "Positive",
     "Fast start. The admin finished setup in the first week.",
     11, "fast_onboarding"),
]

HEALTHY = [
    ("Ashby Logistics", "Mid-Market", 52_000, 130),
    ("Redfern Partners", "SMB", 16_000, 40),
    ("Copperline Telecom", "Enterprise", 176_000, 400),
    ("Whitlock Foods", "Mid-Market", 47_000, 120),
    ("Marlowe Legal", "SMB", 21_000, 45),
    ("Stonebridge Health", "Enterprise", 214_000, 460),
    ("Quill & Co", "SMB", 12_000, 30),
    ("Belmont Hotels", "Mid-Market", 61_000, 150),
    ("Ironwood Manufacturing", "Enterprise", 168_000, 380),
    ("Harbourview Bank", "Enterprise", 230_000, 500),
    ("Elmstead Media", "SMB", 19_000, 45),
    ("Greyfield Software", "Mid-Market", 58_000, 140),
]

HEALTHY_NOTES = [
    "Engaged admin. Monthly office hours are well attended.",
    "No concerns raised. The sponsor joined the last QBR.",
    "Rolling the product out to a second team next quarter.",
    "Quiet but healthy. Usage is steady week to week.",
]

TICKET_SUBJECTS = {
    "P1": ["EHR scheduling sync failing for all clinics", "SSO login failures across the organisation"],
    "P2": ["Report exports timing out", "Webhook deliveries delayed", "Permissions not applying to new users"],
    "P3": ["How to bulk-edit user roles", "Question about the dashboard date filter",
           "Request for an API rate-limit increase", "How to set up a team workspace",
           "CSV import column mapping"],
}


def _domain(name):
    slug = (name.lower().replace("&", "and").replace(" ", "-").replace(".", ""))
    return f"{slug}.example"


def _series(rng, start, end, noise=0.04):
    """WEEKS values going from `start` (12 weeks ago) to `end` (last week),
    with multiplicative noise. Index 0 = 11 weeks ago ... index 11 = last week."""
    base = np.linspace(start, end, WEEKS)
    return np.maximum(0, base * (1 + rng.normal(0, noise, WEEKS)))


def _usage_for(rng, archetype, seats):
    """Weekly active users, oldest week first."""
    s = seats
    if archetype == "usage_cliff":
        # Flat around 70% for 6 weeks, then falls away after the champion left.
        shape = np.array([0.72, 0.71, 0.73, 0.70, 0.72, 0.71, 0.68, 0.60, 0.46, 0.40, 0.37, 0.35])
        vals = np.maximum(0, shape * s * (1 + rng.normal(0, 0.03, WEEKS)))
    elif archetype == "p1_fire":
        vals = _series(rng, 0.74 * s, 0.70 * s)
    elif archetype == "stalled_onboarding":
        # Only ~10 weeks old: zeros before go-live, then a weak start.
        vals = np.concatenate([np.zeros(2), _series(rng, 0.10 * s, 0.22 * s)[:10]])
    elif archetype == "exec_risk":
        vals = _series(rng, 0.76 * s, 0.46 * s)
    elif archetype == "expansion":
        vals = _series(rng, 0.88 * s, 1.02 * s, noise=0.02)
    elif archetype == "slow_decline":
        vals = _series(rng, 0.78 * s, 0.52 * s)
    elif archetype == "renewal_healthy":
        vals = _series(rng, 0.78 * s, 0.80 * s)
    elif archetype == "ticket_noise":
        vals = _series(rng, 0.70 * s, 0.71 * s)
    elif archetype == "gone_dark":
        vals = _series(rng, 0.62 * s, 0.52 * s)
    elif archetype == "partial_adoption":
        vals = _series(rng, 0.52 * s, 0.50 * s)
    elif archetype == "competitive_threat":
        vals = _series(rng, 0.74 * s, 0.42 * s)
    elif archetype == "fast_onboarding":
        # ~13 weeks old, so the whole 12-week window is post-go-live.
        vals = _series(rng, 0.40 * s, 0.82 * s)
    else:  # healthy
        level = rng.uniform(0.66, 0.86)
        vals = _series(rng, level * s, level * s * rng.uniform(0.97, 1.05))
    return np.round(vals).astype(int)


def _tickets_for(rng, archetype, key, counter):
    tickets = []

    def add(priority, status, opened, subject=None):
        counter[0] += 1
        tickets.append({
            "account_key": key,
            "ticket_id": f"T-{counter[0]:04d}",
            "priority": priority,
            "status": status,
            "opened_days_ago": opened,
            "subject": subject or rng.choice(TICKET_SUBJECTS[priority]),
        })

    if archetype == "p1_fire":
        add("P1", "open", 4, TICKET_SUBJECTS["P1"][0])
        add("P2", "open", 6, "Appointment reminders sending twice")
        add("P2", "open", 9)
        add("P3", "open", 12)
        add("P3", "closed", 40)
    elif archetype == "ticket_noise":
        for d in (3, 8, 13):
            add("P3", "open", d)
    elif archetype == "partial_adoption":
        add("P2", "open", 10, "Permissions not applying to new users")
    elif archetype == "usage_cliff":
        add("P3", "closed", 55)
    else:
        # A little background noise for everyone else, mostly closed.
        for _ in range(rng.integers(0, 3)):
            add(rng.choice(["P2", "P3"], p=[0.25, 0.75]), "closed", int(rng.integers(20, 80)))
        if rng.random() < 0.25:
            add("P3", "open", int(rng.integers(2, 20)))
    return tickets


def build(seed=SEED):
    """Returns (companies_df, usage_df, tickets_df)."""
    rng = np.random.default_rng(seed)
    companies, usage, tickets = [], [], []
    counter = [0]

    rows = [dict(zip(
        ["name", "segment", "arr_eur", "contract_seats", "renewal_in_days",
         "customer_since_days", "csm_sentiment", "sentiment_note", "last_touch_days", "archetype"], a))
        for a in ACCOUNTS]
    for i, (name, segment, arr, seats) in enumerate(HEALTHY):
        rows.append({
            "name": name, "segment": segment, "arr_eur": arr, "contract_seats": seats,
            "renewal_in_days": int(rng.integers(130, 360)),
            "customer_since_days": int(rng.integers(400, 2_000)),
            "csm_sentiment": "Positive" if rng.random() < 0.6 else "Neutral",
            "sentiment_note": HEALTHY_NOTES[i % len(HEALTHY_NOTES)],
            "last_touch_days": int(rng.integers(5, 35)),
            "archetype": "healthy",
        })

    for r in rows:
        key = _domain(r["name"])
        companies.append({"account_key": key, **{k: r[k] for k in COMPANY_COLUMNS if k != "account_key"}})
        weekly = _usage_for(rng, r["archetype"], r["contract_seats"])
        for idx, val in enumerate(weekly):
            usage.append({"account_key": key, "weeks_ago": WEEKS - 1 - idx, "active_users": int(val)})
        tickets.extend(_tickets_for(rng, r["archetype"], key, counter))

    companies_df = pd.DataFrame(companies, columns=COMPANY_COLUMNS)
    usage_df = pd.DataFrame(usage, columns=USAGE_COLUMNS).sort_values(["account_key", "weeks_ago"]).reset_index(drop=True)
    tickets_df = pd.DataFrame(tickets, columns=TICKET_COLUMNS)
    return companies_df, usage_df, tickets_df
