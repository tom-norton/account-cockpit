"""Removes what seed_hubspot.py created: every company tagged
cockpit_demo_record = true, and the tasks associated with those companies.
Leaves the property definitions in place (harmless, and re-seeding needs them).

    python scripts/reset_hubspot.py          # shows what would be removed
    python scripts/reset_hubspot.py --yes    # removes it

Removed records go to HubSpot's recycle bin, where they can be restored for
90 days.
"""
import os
import sys

import _bootstrap  # noqa: F401

from cockpit.hubspot import HubSpot, HubSpotError


def main():
    confirm = "--yes" in sys.argv
    try:
        hs = HubSpot(os.environ.get("HUBSPOT_TOKEN"))
        companies = hs.cockpit_companies()
        plan = [(c["id"], c["properties"].get("name"), hs.task_ids_for_company(c["id"])) for c in companies]
        n_tasks = sum(len(t) for _, _, t in plan)
        print(f"Found {len(plan)} demo companies and {n_tasks} tasks associated with them.")
        if not confirm:
            print("Nothing removed. Run again with --yes to remove them.")
            return 0
        for cid, name, task_ids in plan:
            for tid in task_ids:
                hs.archive_task(tid)
            hs.archive_company(cid)
            print(f"  removed {name} ({len(task_ids)} tasks)")
    except HubSpotError as exc:
        print(f"Stopped: {exc}")
        return 1
    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
