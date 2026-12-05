"""Pre-generates Claude's drafts for the demo data and saves them to
data/suggestions_cache.json, so the public demo shows real Claude output
without an API key on the hosted app.

    python scripts/build_suggestion_cache.py          # drafts only missing or stale entries
    python scripts/build_suggestion_cache.py --all    # redrafts everything

Needs ANTHROPIC_API_KEY in .env. Drafts are made for every account in the
"Act today" and "Watch" tiers. Each entry stores a hash of the exact facts
it was drafted from; if the demo data, prompt or model changes, the app
ignores the stale entry instead of showing an out-of-date explanation.
"""
import json
import sys
from datetime import date

import _bootstrap  # noqa: F401

from cockpit import config as C
from cockpit import scoring, suggest
from cockpit.sources import DATA_DIR, load_demo

CACHE_PATH = DATA_DIR / "suggestions_cache.json"


def main():
    client = suggest.make_client()
    if client is None:
        print("ANTHROPIC_API_KEY is not set. Add it to .env and try again.")
        return 1
    companies, usage, tickets = load_demo()
    book = scoring.build_book(companies, usage, tickets)
    flagged = book[book["tier"].isin([C.TIER_ACT, C.TIER_WATCH])]
    old = {} if "--all" in sys.argv else suggest.load_cache(CACHE_PATH)
    cache, todo = {}, []
    for _, row in flagged.iterrows():
        f = scoring.fact_sheet(row, usage, tickets)
        if suggest.from_cache(old, row["account_key"], f):
            cache[row["account_key"]] = old[row["account_key"]]  # still current: keep the reviewed draft
        else:
            todo.append((row, f))
    print(f"{len(cache)} drafts still current. Drafting {len(todo)} with {suggest.MODEL}...")
    drafts = suggest.draft_many(client, [f for _, f in todo])

    problems = []
    for (row, f), d in zip(todo, drafts):
        if d["source"] != "claude":
            problems.append(f"{row['name']}: {d['source_note']}")
            continue
        cache[row["account_key"]] = {
            "facts_hash": suggest.facts_hash(f),
            "model": d.get("model", suggest.MODEL),
            "generated_on": date.today().isoformat(),
            "draft": {k: d[k] for k in ("play_id", "why", "signals_cited", "task_subject", "task_body")},
        }
        print(f"  {row['name']:<24} {d['play_id']:<20} {d['task_subject']}")
    CACHE_PATH.write_text(json.dumps(cache, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved {len(cache)} drafts to {CACHE_PATH}")
    for p in problems:
        print(f"  NOT CACHED  {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
