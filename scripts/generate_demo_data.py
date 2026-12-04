"""Regenerates data/companies.csv, data/usage_weekly.csv and data/tickets.csv
from cockpit/demo_data.py. Same seed, same output, byte for byte.

    python scripts/generate_demo_data.py
"""
import _bootstrap  # noqa: F401

from cockpit import demo_data
from cockpit.sources import DATA_DIR


def main():
    companies, usage, tickets = demo_data.build()
    DATA_DIR.mkdir(exist_ok=True)
    companies.to_csv(DATA_DIR / "companies.csv", index=False, lineterminator="\n")
    usage.to_csv(DATA_DIR / "usage_weekly.csv", index=False, lineterminator="\n")
    tickets.to_csv(DATA_DIR / "tickets.csv", index=False, lineterminator="\n")
    print(f"Wrote {len(companies)} companies, {len(usage)} usage rows, {len(tickets)} tickets to {DATA_DIR}")


if __name__ == "__main__":
    main()
