"""HubSpot connector: read the book of business, write approved tasks.

Uses a HubSpot service key (or a legacy private app token, which works the
same way) sent as a Bearer token. See docs/hubspot-setup.md for the scopes.

Reads:  companies carrying the cockpit_* properties (the CRM side of the
        account record), and owners (to assign tasks).
Writes: one task per approved next step, associated with the company.
        The seed and reset scripts also create/remove the demo companies and
        the cockpit_* property definitions.

Every failure raises HubSpotError with a message a non-developer can act on,
never a raw HTTP exception. The app catches it and falls back to demo data.
"""
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import requests

API_BASE = "https://api.hubapi.com"
TIMEOUT = 20
PAGE_SIZE = 100
MAX_PAGES = 50
GROUP_NAME = "account_cockpit"
TASK_MARKER = "Created by Account Cockpit after CSM approval."

# Internal name -> definition. Created on companies by scripts/seed_hubspot.py.
PROPERTIES = {
    "cockpit_arr": {"label": "ARR (EUR)", "type": "number", "fieldType": "number"},
    "cockpit_segment": {"label": "Segment", "type": "enumeration", "fieldType": "select",
                        "options": ["SMB", "Mid-Market", "Enterprise"]},
    "cockpit_contract_seats": {"label": "Contracted seats", "type": "number", "fieldType": "number"},
    "cockpit_renewal_date": {"label": "Renewal date", "type": "date", "fieldType": "date"},
    "cockpit_customer_since": {"label": "Customer since", "type": "date", "fieldType": "date"},
    "cockpit_csm_sentiment": {"label": "CSM sentiment", "type": "enumeration", "fieldType": "select",
                              "options": ["Positive", "Neutral", "Concerned"]},
    "cockpit_sentiment_note": {"label": "CSM sentiment note", "type": "string", "fieldType": "textarea"},
    "cockpit_last_csm_touch": {"label": "Last CSM touch", "type": "date", "fieldType": "date"},
    "cockpit_demo_record": {"label": "Account Cockpit demo record", "type": "enumeration",
                            "fieldType": "booleancheckbox", "options": ["true", "false"]},
}
READ_PROPERTIES = ["name", "domain", *PROPERTIES.keys()]

SCOPE_HINT = {
    "companies_read": "crm.objects.companies.read",
    "companies_write": "crm.objects.companies.write",
    "schemas": "crm.schemas.companies.read and crm.schemas.companies.write",
    "tasks": ("crm.objects.contacts.read and crm.objects.contacts.write (HubSpot has no separate "
              "tasks scope; tasks use the contacts scopes)"),
    "owners": "crm.objects.owners.read",
}


class HubSpotError(Exception):
    """Anything that stops a HubSpot read or write. The message is written
    for the person running the app, not for a developer."""


def _option_list(values):
    return [{"label": v.title() if v in ("true", "false") else v, "value": v, "displayOrder": i}
            for i, v in enumerate(values)]


class HubSpot:
    def __init__(self, token, session=None):
        if not token:
            raise HubSpotError("No HubSpot token configured. Add HUBSPOT_TOKEN to your .env file "
                               "(see docs/hubspot-setup.md, step 4).")
        self.token = token
        self.http = session or requests.Session()

    # ── transport ────────────────────────────────────────────────────────────
    def _request(self, method, path, scope="companies_read", ok=(200, 201, 204), **kwargs):
        try:
            resp = self.http.request(
                method, f"{API_BASE}{path}", timeout=TIMEOUT,
                headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
                **kwargs,
            )
        except requests.exceptions.RequestException as exc:
            raise HubSpotError(f"Couldn't reach HubSpot ({type(exc).__name__}). Check your connection.") from exc

        if resp.status_code in ok:
            return resp.json() if resp.content else {}
        if resp.status_code == 401:
            raise HubSpotError("HubSpot rejected the token (401). It may be mistyped, rotated or "
                               "expired. Copy it again from the service key page (setup guide, step 3).")
        if resp.status_code == 403:
            raise HubSpotError(f"HubSpot accepted the token but refused this request (403). The key is "
                               f"most likely missing {SCOPE_HINT.get(scope, 'a scope')}. Add it on the "
                               f"service key's scopes and save (setup guide, step 3).")
        if resp.status_code == 429:
            raise HubSpotError("HubSpot rate limit hit (429). Wait ten seconds and try again.")
        raise HubSpotError(f"HubSpot error {resp.status_code}: {resp.text[:300]}")

    def _paged_get(self, path, params, scope):
        results, after = [], None
        for _ in range(MAX_PAGES):
            p = dict(params, limit=PAGE_SIZE)
            if after:
                p["after"] = after
            data = self._request("GET", path, scope=scope, params=p)
            results.extend(data.get("results", []))
            after = data.get("paging", {}).get("next", {}).get("after")
            if not after:
                break
        return results

    # ── reads ────────────────────────────────────────────────────────────────
    def list_companies(self, properties=READ_PROPERTIES):
        return self._paged_get("/crm/v3/objects/companies",
                               {"properties": ",".join(properties)}, scope="companies_read")

    def cockpit_companies(self):
        return [c for c in self.list_companies()
                if str(c.get("properties", {}).get("cockpit_demo_record", "")).lower() == "true"]

    def first_owner_id(self):
        """The portal's first owner, used as the task assignee. None if the
        key lacks owners.read; tasks are still created, just unassigned."""
        try:
            owners = self._request("GET", "/crm/v3/owners", scope="owners", params={"limit": 1})
        except HubSpotError:
            return None
        results = owners.get("results", [])
        return str(results[0]["id"]) if results else None

    def existing_property_names(self):
        data = self._request("GET", "/crm/v3/properties/companies", scope="schemas")
        return {p["name"] for p in data.get("results", [])}

    # ── setup writes (seed / reset) ──────────────────────────────────────────
    def ensure_properties(self):
        """Creates the property group and any missing cockpit_* properties.
        Returns the list of names it created (empty if all existed)."""
        self._request("POST", "/crm/v3/properties/companies/groups", scope="schemas", ok=(200, 201, 409),
                      json={"name": GROUP_NAME, "label": "Account Cockpit", "displayOrder": -1})
        existing = self.existing_property_names()
        created = []
        for name, spec in PROPERTIES.items():
            if name in existing:
                continue
            body = {"name": name, "label": spec["label"], "type": spec["type"],
                    "fieldType": spec["fieldType"], "groupName": GROUP_NAME}
            if "options" in spec:
                body["options"] = _option_list(spec["options"])
            self._request("POST", "/crm/v3/properties/companies", scope="schemas", ok=(200, 201, 409), json=body)
            created.append(name)
        return created

    def upsert_company(self, domain, properties, existing_by_domain):
        props = {"domain": domain, **properties}
        if domain in existing_by_domain:
            cid = existing_by_domain[domain]
            self._request("PATCH", f"/crm/v3/objects/companies/{cid}", scope="companies_write",
                          json={"properties": props})
            return cid, "updated"
        data = self._request("POST", "/crm/v3/objects/companies", scope="companies_write",
                             json={"properties": props})
        return data["id"], "created"

    def archive_company(self, company_id):
        self._request("DELETE", f"/crm/v3/objects/companies/{company_id}", scope="companies_write")

    def task_ids_for_company(self, company_id):
        data = self._paged_get(f"/crm/v4/objects/companies/{company_id}/associations/tasks", {}, scope="tasks")
        return [str(r["toObjectId"]) for r in data]

    def archive_task(self, task_id):
        self._request("DELETE", f"/crm/v3/objects/tasks/{task_id}", scope="tasks")

    # ── the one write the app makes ──────────────────────────────────────────
    def create_task(self, company_id, subject, body, task_type, priority, due_in_days, owner_id=None):
        """Creates a task and associates it with the company. Returns the task id."""
        # Count days from the CSM's local date, so "due in 1 day" approved on a
        # Friday evening is Saturday, not Sunday once UTC has rolled over.
        due_day = date.today() + timedelta(days=due_in_days)
        due = datetime(due_day.year, due_day.month, due_day.day, 9, 0, tzinfo=timezone.utc)
        props = {
            "hs_timestamp": due.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "hs_task_subject": subject,
            "hs_task_body": f"{body}\n\n{TASK_MARKER}",
            "hs_task_status": "NOT_STARTED",
            "hs_task_priority": priority,
            "hs_task_type": task_type,
        }
        if owner_id:
            props["hubspot_owner_id"] = owner_id
        task = self._request("POST", "/crm/v3/objects/tasks", scope="tasks", json={"properties": props})
        task_id = task["id"]
        # The v4 "default" association avoids hard-coding an association type id.
        self._request("PUT", f"/crm/v4/objects/tasks/{task_id}/associations/default/companies/{company_id}",
                      scope="tasks")
        return task_id


# ── mapping between HubSpot records and the app's account table ──────────────
def _parse_date(value):
    if not value:
        return None
    s = str(value)
    if s.isdigit():  # HubSpot sometimes returns date properties as epoch ms
        return datetime.fromtimestamp(int(s) / 1000, tz=timezone.utc).date()
    return date.fromisoformat(s[:10])


def companies_to_frame(records, today=None):
    """HubSpot company records -> the same columns demo_data produces, with
    real dates turned back into day offsets from today."""
    today = today or date.today()
    rows = []
    for rec in records:
        p = rec.get("properties", {})
        renewal = _parse_date(p.get("cockpit_renewal_date"))
        since = _parse_date(p.get("cockpit_customer_since"))
        touch = _parse_date(p.get("cockpit_last_csm_touch"))
        if not (p.get("domain") and renewal and since):
            continue  # not enough data to score; skip rather than guess
        rows.append({
            "account_key": p["domain"],
            "hubspot_id": rec["id"],
            "name": p.get("name") or p["domain"],
            "segment": p.get("cockpit_segment") or "Mid-Market",
            "arr_eur": float(p.get("cockpit_arr") or 0),
            "contract_seats": int(float(p.get("cockpit_contract_seats") or 0)),
            "renewal_in_days": (renewal - today).days,
            "customer_since_days": (today - since).days,
            "csm_sentiment": p.get("cockpit_csm_sentiment") or "Neutral",
            "sentiment_note": p.get("cockpit_sentiment_note") or "",
            "last_touch_days": (today - touch).days if touch else 999,
        })
    return pd.DataFrame(rows)


def frame_row_to_properties(row, today=None):
    """One demo_data company row -> HubSpot company properties (offsets
    turned into real dates as of today)."""
    today = today or date.today()
    return {
        "name": row["name"],
        "cockpit_arr": str(int(row["arr_eur"])),
        "cockpit_segment": row["segment"],
        "cockpit_contract_seats": str(int(row["contract_seats"])),
        "cockpit_renewal_date": (today + timedelta(days=int(row["renewal_in_days"]))).isoformat(),
        "cockpit_customer_since": (today - timedelta(days=int(row["customer_since_days"]))).isoformat(),
        "cockpit_csm_sentiment": row["csm_sentiment"],
        "cockpit_sentiment_note": row["sentiment_note"],
        "cockpit_last_csm_touch": (today - timedelta(days=int(row["last_touch_days"]))).isoformat(),
        "cockpit_demo_record": "true",
    }
