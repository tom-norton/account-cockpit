import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cockpit import demo_data  # noqa: E402


@pytest.fixture(scope="session")
def demo():
    return demo_data.build()


def company(**overrides):
    """One healthy-by-default company row; tests override only what they test."""
    row = {
        "account_key": "test.example", "name": "Test Co", "segment": "Mid-Market",
        "arr_eur": 50_000, "contract_seats": 100, "renewal_in_days": 300,
        "customer_since_days": 800, "csm_sentiment": "Positive",
        "sentiment_note": "All fine.", "last_touch_days": 10,
    }
    row.update(overrides)
    return row


def weekly(key, recent, prior, older=None):
    """Usage rows: weeks 0-3 at `recent`, 4-7 at `prior`, 8-11 at `older`."""
    older = prior if older is None else older
    rows = []
    for w in range(12):
        val = recent if w < 4 else prior if w < 8 else older
        rows.append({"account_key": key, "weeks_ago": w, "active_users": val})
    return rows


def frames(companies, usage_rows, ticket_rows=()):
    tickets = pd.DataFrame(list(ticket_rows), columns=demo_data.TICKET_COLUMNS)
    return pd.DataFrame(companies), pd.DataFrame(usage_rows), tickets
