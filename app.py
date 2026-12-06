"""Account Cockpit: a CSM's morning view of which accounts need them today,
why, and a drafted next step they approve before anything is written.

UI only. Ranking lives in cockpit/scoring.py, drafting in cockpit/suggest.py,
HubSpot in cockpit/hubspot.py.
"""
import json
import os
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from cockpit import config as C
from cockpit import decisions, scoring, suggest
from cockpit.hubspot import HubSpot, HubSpotError
from cockpit.playbook import get_play
from cockpit.sources import DATA_DIR, load_demo, load_live

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

st.set_page_config(page_title="Account Cockpit", page_icon=":material/radar:", layout="wide",
                   initial_sidebar_state="collapsed")


def _secret(name):
    """Environment first (local .env), then Streamlit secrets (hosted)."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        return st.secrets.get(name)
    except Exception:  # no secrets file at all
        return None


for _name in ("ANTHROPIC_API_KEY",):
    if _secret(_name) and not os.environ.get(_name):
        os.environ[_name] = _secret(_name)

st.markdown("""
<style>
  .block-container { padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1560px; }
  h1 { font-size: 1.9rem !important; font-weight: 650 !important; letter-spacing: -0.01em; margin-bottom: 0 !important; }
  h2 { font-size: 1.35rem !important; font-weight: 650 !important; margin-bottom: 0.1rem !important; }
  h4 { font-size: 0.8rem !important; font-weight: 650 !important; text-transform: uppercase;
       letter-spacing: 0.06em; color: #57606a !important; margin: 1.1rem 0 0.35rem 0 !important; }
  .sub { color: #57606a; font-size: 0.95rem; margin-top: 0.15rem; }
  .tag { display: inline-block; font-size: 0.75rem; font-weight: 600; padding: 0.1rem 0.5rem;
         border-radius: 4px; margin-left: 0.4rem; vertical-align: middle; }
  .tag.act { background: #FDECEA; color: #A4262C; }
  .tag.watch { background: #FFF4E0; color: #8A5300; }
  .tag.healthy { background: #E8F3EE; color: #1E6B48; }
  .note { border-left: 3px solid #D0D7DE; padding: 0.2rem 0 0.2rem 0.8rem; color: #24292f;
          font-size: 0.95rem; margin: 0.4rem 0; }
  .reason { display: flex; justify-content: space-between; padding: 0.28rem 0;
            border-bottom: 1px solid #EEF0F2; font-size: 0.92rem; }
  .reason .pts { color: #57606a; font-variant-numeric: tabular-nums; }
  .cite { font-size: 0.7rem; font-weight: 600; color: #1F5F5B; background: #E6F0EF;
          border-radius: 4px; padding: 0.05rem 0.35rem; margin-left: 0.45rem; white-space: nowrap; }
  .why { font-size: 1.0rem; line-height: 1.5; margin: 0.3rem 0 0.6rem 0; }
  .muted { color: #6e7781; font-size: 0.82rem; }
</style>
""", unsafe_allow_html=True)

CITE_TAG = "<span class='cite'>in draft</span>"
TIER_CLASS = {C.TIER_ACT: "act", C.TIER_WATCH: "watch", C.TIER_HEALTHY: "healthy"}
CACHE_PATH = DATA_DIR / "suggestions_cache.json"

# ── data ─────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### Data source")
    token = _secret("HUBSPOT_TOKEN")
    mode_label = st.radio(
        "Data source", ["Demo data", "Live HubSpot"], label_visibility="collapsed",
        index=1 if token else 0, disabled=not token,
        help=None if token else "Live HubSpot needs HUBSPOT_TOKEN in .env. See docs/hubspot-setup.md.",
    )
    live = mode_label == "Live HubSpot"


@st.cache_data(ttl=300, show_spinner=False)
def _demo():
    return load_demo()


@st.cache_data(ttl=300, show_spinner="Reading companies from HubSpot…")
def _live(tok):
    return load_live(tok)


fallback_msg = None
if live:
    try:
        companies, usage, tickets = _live(token)
    except HubSpotError as exc:
        fallback_msg = str(exc)
        live = False
        companies, usage, tickets = _demo()
else:
    companies, usage, tickets = _demo()

book = scoring.build_book(companies, usage, tickets)
mode = "live" if live else "demo"
client = suggest.make_client()
cache = suggest.load_cache(CACHE_PATH)

if "decided" not in st.session_state:
    st.session_state.decided = {}   # account_key -> log entry
if "log" not in st.session_state:
    st.session_state.log = []


@st.cache_data(show_spinner=False, max_entries=200)
def _claude_draft(facts_json):
    return suggest.draft_with_claude(suggest.make_client(), json.loads(facts_json))


@st.cache_data(show_spinner=False, max_entries=20)
def _claude_drafts_for_book(facts_jsons):
    """Live mode: draft every flagged account in parallel, once per data load,
    so moving between accounts afterwards is instant."""
    facts_list = [json.loads(f) for f in facts_jsons]
    drafts = suggest.draft_many(suggest.make_client(), facts_list, max_workers=5)
    return {suggest.facts_hash(f): d for f, d in zip(facts_list, drafts)}


live_drafts = {}
if mode == "live" and client is not None:
    flagged = book[book["tier"].isin([C.TIER_ACT, C.TIER_WATCH])]
    facts_jsons = tuple(json.dumps(scoring.fact_sheet(r, usage, tickets), sort_keys=True)
                        for _, r in flagged.iterrows())
    with st.spinner(f"Claude is drafting next steps for {len(facts_jsons)} flagged accounts…"):
        live_drafts = _claude_drafts_for_book(facts_jsons)


def draft_for(row):
    facts = scoring.fact_sheet(row, usage, tickets)
    if mode == "demo":
        cached = suggest.from_cache(cache, row["account_key"], facts)
        if cached:
            return cached
    if suggest.facts_hash(facts) in live_drafts:
        return live_drafts[suggest.facts_hash(facts)]
    if client is not None:
        with st.spinner("Claude is drafting a next step…"):
            return _claude_draft(json.dumps(facts, sort_keys=True))
    return suggest.rules_draft(facts, "Rules draft (no Claude API key configured)")


# ── sidebar: how it works ────────────────────────────────────────────────────
with st.sidebar:
    if fallback_msg:
        st.warning(f"Showing demo data. {fallback_msg}")
    if mode == "demo":
        st.caption("Demo data: a fictional book of 24 customer accounts. Approving a step logs the "
                   "decision here instead of writing to HubSpot.")
    else:
        st.caption("Live: companies from HubSpot, joined to mock product-usage and support data. "
                   "Approving a step creates a task in HubSpot.")
    st.markdown("### How the score works")
    st.caption("Accounts are ranked by fixed, transparent rules, not by the AI. "
               f"{C.TIER_ACT_MIN}+ points is *{C.TIER_ACT}*, {C.TIER_WATCH_MIN}–{C.TIER_ACT_MIN - 1} is *{C.TIER_WATCH}*.")
    st.markdown(f"""
| Signal | Points |
|---|---|
| Weekly active users down 30%+ (15%+) | {C.POINTS_USAGE_SEVERE} ({C.POINTS_USAGE_MODERATE}) |
| Open P1 ticket | {C.POINTS_OPEN_P1} |
| New customer, under {C.ONBOARDING_UTILISATION:.0%} of seats active | {C.POINTS_ONBOARDING_DRIFT} |
| CSM sentiment Concerned (Neutral) | {C.POINTS_SENTIMENT['Concerned']} ({C.POINTS_SENTIMENT['Neutral']}) |
| Renews within {C.RENEWAL_NEAR_DAYS} ({C.RENEWAL_UPCOMING_DAYS}) days | {C.POINTS_RENEWAL_NEAR} ({C.POINTS_RENEWAL_UPCOMING}) |
| Under {C.UTILISATION_LOW:.0%} ({C.UTILISATION_SOFT:.0%}) of seats active | {C.POINTS_UTILISATION_LOW} ({C.POINTS_UTILISATION_SOFT}) |
| {C.UTILISATION_EXPANSION:.0%}+ of seats active (expansion) | {C.POINTS_EXPANSION} |
| {C.OPEN_TICKETS_HEAVY}+ open tickets | {C.POINTS_TICKETS_HEAVY} |
| No CSM touch in {C.NO_TOUCH_DAYS}+ days | {C.POINTS_NO_TOUCH} |
""")
    st.caption("Claude then explains each flagged account and drafts one next step from a fixed "
               "playbook. Nothing is written until a person approves it.")

# ── header ───────────────────────────────────────────────────────────────────
today = date.today()
counts = book["tier"].value_counts()
n_act, n_watch = int(counts.get(C.TIER_ACT, 0)), int(counts.get(C.TIER_WATCH, 0))
arr_total = book["arr_eur"].sum()
arr_at_risk = book.loc[book["tier"] == C.TIER_ACT, "arr_eur"].sum()

st.title("Your accounts today")
st.markdown(
    f"<div class='sub'>{today.strftime('%A %-d %B') if os.name != 'nt' else today.strftime('%A %#d %B')} · "
    f"{len(book)} accounts · €{arr_total / 1e6:.1f}M ARR · "
    f"<b>{n_act} need you today</b> (€{arr_at_risk / 1e3:,.0f}K ARR), {n_watch} to watch · "
    f"{'Live HubSpot' if mode == 'live' else 'Demo data'}</div>",
    unsafe_allow_html=True,
)
st.write("")

view = st.segmented_control(
    "View", [C.TIER_ACT, C.TIER_WATCH, "All accounts"], default=C.TIER_ACT,
    format_func=lambda v: {C.TIER_ACT: f"Needs you today ({n_act})", C.TIER_WATCH: f"Watch ({n_watch})",
                           "All accounts": f"All accounts ({len(book)})"}[v],
    label_visibility="collapsed", key="view",
) or C.TIER_ACT
shown = book if view == "All accounts" else book[book["tier"] == view]
shown = shown.reset_index(drop=True)

left, right = st.columns([13, 10], gap="large")

# ── focus list ───────────────────────────────────────────────────────────────
with left:
    status = {k: v["decision"].replace("_", " ").capitalize() for k, v in st.session_state.decided.items()}
    table = pd.DataFrame({
        "Account": shown["name"],
        "Score": shown["score"],
        "Why": shown["top_reason"],
        "ARR": [f"€{v / 1000:,.0f}K" for v in shown["arr_eur"]],
        "Renews": shown["renewal_in_days"],
    })
    if status:  # only once something has been decided, to keep the list narrow
        table["Status"] = [status.get(k, "") for k in shown["account_key"]]
    event = st.dataframe(
        table, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
        key=f"list_{view}", height=min(38 + 35 * len(table), 560),
        column_config={
            "Account": st.column_config.TextColumn(width="medium"),
            "Score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d", width="small"),
            "Why": st.column_config.TextColumn(width="medium"),
            "ARR": st.column_config.TextColumn(width="small"),
            "Renews": st.column_config.NumberColumn(format="in %d d", width="small"),
            "Status": st.column_config.TextColumn(width="small"),
        },
    )
    st.caption("Select a row to see why it is on your list and the drafted next step. "
               "The sidebar (top left) explains how the score works.")
    picked = event.selection.rows[0] if event.selection.rows else 0

if shown.empty:
    with right:
        st.info("Nothing in this view.")
    st.stop()

row = shown.iloc[picked]
key = row["account_key"]

# ── account detail ───────────────────────────────────────────────────────────
with right:
    renew_on = today + timedelta(days=int(row["renewal_in_days"]))
    st.markdown(f"## {row['name']}<span class='tag {TIER_CLASS[row['tier']]}'>{row['tier']} · {row['score']}</span>",
                unsafe_allow_html=True)
    st.markdown(
        f"<div class='sub'>{row['segment']} · €{row['arr_eur']:,.0f} ARR · {row['contract_seats']} seats · "
        f"renews {renew_on.strftime('%d %b %Y')} (in {row['renewal_in_days']} days)</div>",
        unsafe_allow_html=True)

    draft = draft_for(row)
    cited = set(draft.get("signals_cited", []))

    c1, c2 = st.columns([1, 1], gap="medium")
    with c1:
        st.markdown("#### Why it's on your list")
        if row["reasons"]:
            html = "".join(
                f"<div class='reason'><span class='lbl'>{r['label']}"
                f"{CITE_TAG if r['code'] in cited else ''}</span>"
                f"<span class='pts'>+{r['points']}</span></div>" for r in row["reasons"])
            st.markdown(html, unsafe_allow_html=True)
            if draft.get("source") in ("claude", "cache") and cited:
                st.markdown("<div class='muted'>Tagged <span class='cite' style='margin-left:0'>in draft</span> "
                            "= a fact Claude's explanation relies on.</div>", unsafe_allow_html=True)
        else:
            st.markdown("<div class='muted'>No flags. Healthy on every signal.</div>", unsafe_allow_html=True)
        st.markdown(f"#### CSM note{CITE_TAG if 'csm_note' in cited else ''}", unsafe_allow_html=True)
        st.markdown(f"<div class='note'>{row['sentiment_note']}</div>"
                    f"<div class='muted'>Sentiment: {row['csm_sentiment']} · last touch {row['last_touch_days']} days ago</div>",
                    unsafe_allow_html=True)
    with c2:
        st.markdown("#### Weekly active users, last 12 weeks")
        u = usage[usage["account_key"] == key].copy()
        u["week"] = -u["weeks_ago"]
        line = alt.Chart(u).mark_line(point=alt.OverlayMarkDef(size=18), color="#1F5F5B", strokeWidth=2).encode(
            x=alt.X("week:Q", title=None, axis=alt.Axis(values=[-11, -8, -4, 0], labelExpr="datum.value == 0 ? 'last wk' : -datum.value + ' wks ago'", grid=False)),
            y=alt.Y("active_users:Q", title=None, scale=alt.Scale(zero=True), axis=alt.Axis(tickCount=4)),
            tooltip=[alt.Tooltip("weeks_ago:Q", title="Weeks ago"), alt.Tooltip("active_users:Q", title="Active users")],
        )
        seats = alt.Chart(pd.DataFrame({"seats": [row["contract_seats"]]})).mark_rule(
            strokeDash=[4, 4], color="#8C959F").encode(y="seats:Q")
        label = alt.Chart(pd.DataFrame({"seats": [row["contract_seats"]], "week": [-11], "t": ["contracted seats"]})).mark_text(
            align="left", dy=-7, fontSize=11, color="#6e7781").encode(x="week:Q", y="seats:Q", text="t:N")
        st.altair_chart((line + seats + label).properties(height=170), width="stretch")
        open_t = tickets[(tickets["account_key"] == key) & (tickets["status"] == "open")]
        st.markdown("#### Open tickets")
        if open_t.empty:
            st.markdown("<div class='muted'>None open.</div>", unsafe_allow_html=True)
        else:
            st.markdown("".join(
                f"<div class='reason'><span class='lbl'>{t.priority} · {t.subject}</span>"
                f"<span class='pts'>{t.opened_days_ago}d</span></div>" for t in open_t.itertuples()),
                unsafe_allow_html=True)

    # ── suggested next step ──────────────────────────────────────────────────
    st.markdown("#### Suggested next step")
    play = get_play(draft["play_id"])
    changed = draft["play_id"] != row["default_play"]
    with st.container(border=True):
        st.markdown(f"**{play.name}** <span class='muted'>· {draft['source_note']}"
                    f"{' · changed from the rules pick, ' + get_play(row['default_play']).name if changed else ''}</span>",
                    unsafe_allow_html=True)
        st.markdown(f"<div class='why'>{draft['why']}</div>", unsafe_allow_html=True)

        done = st.session_state.decided.get(key)
        if done:
            if done["decision"].startswith("approved"):
                where = (f"Task created in HubSpot (id {done['hubspot_task_id']})." if done.get("hubspot_task_id")
                         else "Logged. In demo mode nothing is written to HubSpot.")
                st.success(f"Approved{' with your edits' if done['decision'] == 'approved_with_edits' else ''}. {where}")
            else:
                extra = f" ({done['reject_note']})" if done.get("reject_note") else ""
                st.info(f"Rejected: {done['reject_reason']}{extra}. Logged so the drafts can be improved.")
        else:
            subject = st.text_input("Task", value=draft["task_subject"], key=f"subj_{key}", max_chars=120)
            body = st.text_area("Notes", value=draft["task_body"], key=f"body_{key}", height=200)
            st.markdown(f"<div class='muted'>Creates a {play.task_type.lower()} task, {play.priority.lower()} "
                        f"priority, due in {play.due_in_days} day{'s' if play.due_in_days != 1 else ''}, on this company"
                        f"{'' if mode == 'live' else ' (demo mode: logged only)'}.</div>", unsafe_allow_html=True)
            b1, b2, _ = st.columns([3, 2, 2])
            approve = b1.button("Approve and create task", type="primary", key=f"ok_{key}", width="stretch")
            with b2.popover("Reject", width="stretch"):
                reason = st.radio("Why?", ["Already handled", "Wrong play", "Facts are wrong", "Not a priority today"],
                                  key=f"why_{key}")
                note = st.text_input("Anything to add? (optional)", key=f"note_{key}", max_chars=200,
                                     placeholder="e.g. Spoke to them yesterday")
                reject = st.button("Confirm reject", key=f"no_{key}")

            if approve:
                task_id = None
                if mode == "live":
                    try:
                        hs = HubSpot(token)
                        task_id = hs.create_task(row["hubspot_id"], subject, body, play.task_type, play.priority,
                                                 play.due_in_days, owner_id=hs.first_owner_id())
                    except HubSpotError as exc:
                        st.error(f"Not created. {exc}")
                        st.stop()
                entry = decisions.record(key, row["name"], draft, "approved", subject, body,
                                         hubspot_task_id=task_id, mode=mode)
                st.session_state.decided[key] = entry
                st.session_state.log.append(entry)
                st.rerun()
            if reject:
                entry = decisions.record(key, row["name"], draft, "rejected", reject_reason=reason,
                                         reject_note=note.strip() or None, mode=mode)
                st.session_state.decided[key] = entry
                st.session_state.log.append(entry)
                st.rerun()

# ── today's decisions (full width, so the draft and what was sent sit side by side) ──
if st.session_state.log:
    st.divider()
    st.markdown("#### Today's decisions")
    log = pd.DataFrame(st.session_state.log).fillna("")
    play_names = {p: get_play(p).name for p in log["play_id"].unique() if p}
    def _detail(e):
        if e["decision"] == "rejected":
            return " · ".join(x for x in (e["reject_reason"], e.get("reject_note", "")) if x)
        changed = [part for part, d, f in (("task", "draft_subject", "final_subject"),
                                           ("notes", "draft_body", "final_body")) if e[d] != e[f]]
        return f"Edited the {' and '.join(changed)}" if changed else "Sent as drafted"
    view_log = pd.DataFrame({
        "Account": log["account"],
        "Decision": log["decision"].str.replace("_", " ").str.capitalize(),
        "Play": log["play_id"].map(play_names),
        "Claude drafted": log["draft_subject"],
        "You sent": [("Nothing" if d == "rejected" else f) for d, f in zip(log["decision"], log["final_subject"])],
        "What changed, or why rejected": [_detail(e) for e in log.to_dict("records")],
    })
    st.dataframe(view_log, hide_index=True, width="stretch", column_config={
        "Claude drafted": st.column_config.TextColumn(width="medium"),
        "You sent": st.column_config.TextColumn(width="medium"),
    })
    cap, dl = st.columns([3, 1])
    cap.caption("Each decision keeps Claude's full draft next to what you sent, or why you rejected it. "
                "That is the data for judging the drafts and improving them over time.")
    dl.download_button("Download log", log.to_csv(index=False).encode("utf-8"),
                       file_name="cockpit_decisions.csv", mime="text/csv", width="stretch")
