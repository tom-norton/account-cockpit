"""Creates the Account Cockpit properties and the demo companies in HubSpot.

    python scripts/seed_hubspot.py

Safe to re-run: properties that exist are left alone, and companies are
matched on domain and updated rather than duplicated. Every company it
creates is tagged cockpit_demo_record = true so scripts/reset_hubspot.py can
remove exactly what this script made. Renewal, start and last-touch dates
are set relative to today, so re-running refreshes them.
"""
import os

import _bootstrap  # noqa: F401

from cockpit.hubspot import HubSpot, HubSpotError, frame_row_to_properties
from cockpit.sources import load_demo


def main():
    try:
        hs = HubSpot(os.environ.get("HUBSPOT_TOKEN"))
        created = hs.ensure_properties()
        print(f"Properties: created {len(created)}" + (f" ({', '.join(created)})" if created else ", all already existed"))

        companies, _, _ = load_demo()
        existing = {c["properties"].get("domain"): c["id"] for c in hs.list_companies(["domain"])
                    if c.get("properties", {}).get("domain")}
        counts = {"created": 0, "updated": 0}
        for _, row in companies.iterrows():
            _, action = hs.upsert_company(row["account_key"], frame_row_to_properties(row), existing)
            counts[action] += 1
        print(f"Companies: {counts['created']} created, {counts['updated']} updated")
    except HubSpotError as exc:
        print(f"Stopped: {exc}")
        return 1
    print("Done. In HubSpot, go to CRM > Companies to see them. Then run: streamlit run app.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
