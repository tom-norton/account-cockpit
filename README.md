# Account Cockpit

A customer success manager's morning view. It shows which accounts need them today and why, with a drafted next step for each that the CSM approves, edits or rejects before anything is written to the CRM.

**[Live demo](https://controlroom.streamlit.app/)** · Built by [Tom Norton](https://www.linkedin.com/in/tom-p-norton/) · Companion to [GTM Health Diagnostic](https://github.com/tom-norton/gtm-health-diagnostic)

![The focus list and an account's drafted next step](docs/img/cockpit.png)

## Why this exists

A health-score dashboard tells a CS team how the book is doing. It doesn't tell a CSM where to spend the next hour. When I ran a book of enterprise accounts, deciding what to prioritise meant weighing health scores, usage, open tickets, renewal dates and my own notes together, then working out who needed me and what to do about it. The score was a starting point that I checked against what I knew first-hand.

This prototype does that join and that first pass. The ranking stays transparent and rule-based. Claude explains each flagged account and drafts one concrete next step. The CSM makes the call.

## What a CSM sees

1. **A focus list.** Today's accounts in three views: *Needs you today*, *Watch*, and *All accounts*. Each shows its score, the main reason, ARR and days to renewal.
2. **Why each account is on the list.** Every point of the score as a line item ("Weekly active users down 42% vs the prior 4 weeks +30", "Renews in 41 days +20"), plus the CSM's own note, a 12-week usage chart against contracted seats, and open tickets.
3. **A drafted next step.** One play from a fixed playbook, a two-to-three sentence explanation that cites this account's numbers, and a task title and notes the CSM can edit.
4. **Approve or reject.** Approving creates a task on the company in HubSpot (live mode). Rejecting asks why: a reason from a short list, plus an optional note. Every decision appears in a log under the list, with Claude's draft task next to what was sent and what changed, and the full log downloads as CSV.

## How it's built

```mermaid
flowchart LR
    HS[HubSpot companies<br/>ARR · renewal · sentiment · notes] --> JOIN
    USAGE[Product usage<br/>weekly active users, mock] --> JOIN
    TICKETS[Support tickets<br/>mock] --> JOIN
    JOIN[Account record<br/>joined on domain] --> SCORE[Rules score<br/>cockpit/scoring.py]
    SCORE --> LIST[Focus list]
    SCORE --> FACTS[Fact sheet per flagged account]
    FACTS --> CLAUDE[Claude<br/>play + why + task draft<br/>JSON schema constrained]
    PLAYBOOK[Playbook<br/>5 fixed plays] --> CLAUDE
    CLAUDE --> GUARD[Guard rails<br/>grounding check · rules fallback]
    GUARD --> CSM{CSM reviews}
    CSM -- approve / edit --> TASK[HubSpot task<br/>on the company]
    CSM -- reject + reason --> LOG[(Decision log)]
    TASK --> LOG
```

### The ranking is rules, not AI

`cockpit/scoring.py` turns each account's signals into points, using thresholds that all live in `cockpit/config.py`:

| Signal | Points |
|---|---|
| Weekly active users down 30%+ (15%+), last 4 weeks vs prior 4 | 30 (15) |
| Open P1 ticket | 30 |
| New customer (under 120 days) with under 50% of seats active | 25 |
| CSM sentiment Concerned (Neutral) | 25 (5) |
| Renews within 60 (120) days | 20 (10) |
| Under 40% (60%) of contracted seats active | 15 (8) |
| 95%+ of seats active (an expansion signal, not a risk) | 15 |
| 3+ open tickets | 10 |
| No CSM touch logged in 45+ days | 10 |

40 or more points is *Act today*, 20–39 is *Watch*. Ties go to the larger account.

I kept the ranking deterministic on purpose. A CSM should be able to predict why an account is on their list, a team lead should be able to tune a threshold and see exactly what moves, and it has to be testable. A model deciding the order would give up all three for very little gain. This also mirrors how CS platforms already work: a configurable health score, read alongside the CSM's own judgement.

### Claude drafts, the CSM decides

For each flagged account, `cockpit/suggest.py` sends Claude one **fact sheet**: that account's signals, usage series, open tickets, CSM note, and the play the rules would pick. Claude returns JSON with:

- `play_id`: one of five plays (support escalation, renewal prep, exec check-in, adoption outreach, value review). The response format is constrained to a JSON schema whose `play_id` is an enum of the playbook, so Claude can't invent a play. It can overrule the rules' pick when the facts point elsewhere, and the UI shows when it does.
- `why`: two or three sentences that must use the account's own numbers.
- `signals_cited`: the codes of the facts the explanation relies on.
- `task_subject` and `task_body`: the draft task.

The guard rails are enforced in code rather than left to the prompt:

- **Grounding check.** Any cited signal that didn't actually fire for this account is dropped. A draft left with no valid citation is thrown away and replaced by a rules draft. In the UI, any reason the draft leaves out is greyed out, so it's visible when Claude has set a fact aside.
- **Nothing breaks without the model.** No API key, a refusal, a network error or bad JSON all fall back to a deterministic rules draft, labelled as such.
- **Claude never writes.** The only write in the app is the HubSpot task, and it happens only when the person clicks Approve.
- **Decisions are logged as pairs.** Each approve, edit-then-approve or reject is saved with the original draft beside the final text, and any rejection reason and note. That is the data you would use to judge and improve the drafts over time.

The model is `claude-opus-5-5` at low effort. Each call is one short, structured request. Server-side refusal fallbacks are on.

### What's real and what's mocked

| Data | Source | Notes |
|---|---|---|
| Companies, ARR, seats, renewal date, CSM sentiment and note, last touch | **HubSpot** (live mode) or `data/companies.csv` (demo) | Eight custom company properties, created by `scripts/seed_hubspot.py` |
| Weekly active users | `data/usage_weekly.csv`, **mocked** | Stands in for a product analytics source |
| Support tickets | `data/tickets.csv`, **mocked** | Stands in for a helpdesk |
| Next-step tasks | **Written to HubSpot** on approval | The `/crm/v3/objects/tasks` API, associated with the company |

All of it is generated by `cockpit/demo_data.py` from a fixed seed. The 24 customers are fictional, and their domains use the reserved `.example` TLD. Twelve are built from recognisable situations (a usage cliff after a champion leaves, with renewal in 41 days; a P1 incident; a new customer who stalled after kick-off; an expansion candidate at 99% of seats), and the rest are healthy, as most of a real book is.

Dates are stored as offsets from today, so the demo never goes stale: an account that renews in 41 days does so whenever you open it.

The join between CRM, usage and support data happens in pandas, on domain. In a real deployment that join would live in a warehouse or the CS platform. Here it is deliberately small so the whole path is readable.

### The hosted demo

The public link runs on demo data, with Claude's drafts generated ahead of time (`scripts/build_suggestion_cache.py`) and committed to `data/suggestions_cache.json`. That means no API key sits on a public app and nobody's clicks spend credits. Each cached draft stores a hash of the exact facts it was drafted from. If the data, prompt or model changes, the app ignores the stale draft rather than show an explanation that no longer matches, and a test fails until the cache is rebuilt. Approving in the demo logs the decision on screen instead of writing to HubSpot.

## Project structure

```
cockpit/
  config.py      every threshold and point value
  scoring.py     signals, the rules score, the per-account fact sheet
  playbook.py    the five plays
  suggest.py     the Claude call, guard rails, rules fallback, cache
  hubspot.py     HubSpot client: read companies, write tasks, seed/reset
  sources.py     demo vs live loading, same three dataframes either way
  decisions.py   append-only decision log
  demo_data.py   seeded generator for the demo book
scripts/         generate_demo_data, check_hubspot, seed_hubspot,
                 reset_hubspot, build_suggestion_cache, keep_awake
tests/           pytest, run in CI on every push
docs/            hubspot-setup.md (click-by-click)
app.py           Streamlit UI only
```

## Run it locally

```
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

That runs the demo with no keys. To have Claude draft live, copy `.env.example` to `.env` and add `ANTHROPIC_API_KEY`. To connect HubSpot, follow [docs/hubspot-setup.md](docs/hubspot-setup.md).

Tests: `pip install pytest`, then `pytest`.

## What I deliberately did not build

- **An account manager or sales view.** The same pattern of rules ranking, a grounded draft and a person approving extends to deals and expansion. Customer success came first because that is where I have run the motion myself.
- **Real product-usage or support integrations.** Both are mocked. Wiring a real product analytics or helpdesk source is connector work. It wouldn't change the design.
- **A warehouse or database.** The account record is a pandas join, recomputed on each load. That is fine for a book of tens of accounts, and the wrong choice for a team.
- **Gainsight.** I've used it heavily as a CSM, but I have no admin or API access to one, so its role here is played by HubSpot properties and mock data.
- **Sending anything to customers.** The output is a task for the CSM, not an email.
- **Scheduled runs or alerts.** It is pull, not push. A morning digest is the obvious next step.

Nobody uses this in production. It's a working prototype built to show the design.
