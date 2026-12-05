"""Checks the HubSpot service key before you seed anything. Read-only: it
makes no changes to your portal.

    python scripts/check_hubspot.py

It tries one read for each area the app needs and prints PASS or FAIL with
what to fix. Write permissions can't be tested without writing, so the
seed script reports those (with the same plain-English messages) on its
first write.
"""
import os

import _bootstrap  # noqa: F401

from cockpit.hubspot import HubSpot, HubSpotError

CHECKS = [
    ("Token accepted, companies readable", "GET", "/crm/v3/objects/companies", "companies_read", {"limit": 1}),
    ("Company properties readable (schemas)", "GET", "/crm/v3/properties/companies", "schemas", {}),
    ("Tasks readable (contacts scopes)", "GET", "/crm/v3/objects/tasks", "tasks", {"limit": 1}),
    ("Owners readable (optional: assigns tasks to you)", "GET", "/crm/v3/owners", "owners", {"limit": 1}),
]


def main():
    try:
        hs = HubSpot(os.environ.get("HUBSPOT_TOKEN"))
    except HubSpotError as exc:
        print(f"FAIL  {exc}")
        return 1
    failures = 0
    for label, method, path, scope, params in CHECKS:
        try:
            hs._request(method, path, scope=scope, params=params)
            print(f"PASS  {label}")
        except HubSpotError as exc:
            failures += 1
            print(f"FAIL  {label}\n      {exc}")
    print()
    print("All good. Next: python scripts/seed_hubspot.py" if not failures
          else f"{failures} check(s) failed. Fix the scopes above, then run this again.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
