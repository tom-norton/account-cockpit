from cockpit import demo_data


def test_generator_is_deterministic():
    a = demo_data.build()
    b = demo_data.build()
    for x, y in zip(a, b):
        assert x.equals(y)


def test_shapes_and_keys(demo):
    companies, usage, tickets = demo
    assert companies["account_key"].is_unique
    assert all(k.endswith(".example") for k in companies["account_key"])  # reserved TLD, never a real company
    assert len(usage) == len(companies) * demo_data.WEEKS
    assert set(usage["account_key"]) == set(companies["account_key"])
    assert set(tickets["account_key"]) <= set(companies["account_key"])
    assert (usage["active_users"] >= 0).all()


def test_committed_csvs_match_generator(demo):
    """The committed CSVs must be exactly what the generator produces."""
    import pandas as pd
    from cockpit.sources import DATA_DIR
    companies, usage, tickets = demo
    pd.testing.assert_frame_equal(pd.read_csv(DATA_DIR / "companies.csv"), companies, check_dtype=False)
    pd.testing.assert_frame_equal(pd.read_csv(DATA_DIR / "usage_weekly.csv"), usage, check_dtype=False)
    pd.testing.assert_frame_equal(pd.read_csv(DATA_DIR / "tickets.csv"), tickets, check_dtype=False)
