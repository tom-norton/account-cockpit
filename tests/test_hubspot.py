"""No live portal in CI: requests are mocked. Checks the error contract the
app depends on, the task payload, and the date/offset round trip."""
from datetime import date

import pandas as pd
import pytest

from cockpit import hubspot as H


class FakeResp:
    def __init__(self, status, data=None, text=""):
        self.status_code, self._data, self.text = status, data or {}, text
        self.content = b"x" if data is not None else b""

    def json(self):
        return self._data


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.responses.pop(0)


def test_missing_token_is_a_friendly_error():
    with pytest.raises(H.HubSpotError, match="No HubSpot token"):
        H.HubSpot("")


@pytest.mark.parametrize("status,match", [(401, "rejected the token"), (403, "missing"), (429, "rate limit"),
                                          (500, "HubSpot error 500")])
def test_http_errors_map_to_hubspot_error(status, match):
    hs = H.HubSpot("t", session=FakeSession([FakeResp(status, text="boom")]))
    with pytest.raises(H.HubSpotError, match=match):
        hs.list_companies()


def test_403_names_the_scope_for_the_failing_area():
    hs = H.HubSpot("t", session=FakeSession([FakeResp(403)]))
    with pytest.raises(H.HubSpotError, match="crm.objects.companies.write"):
        hs.archive_company("1")


def test_network_failure_is_a_hubspot_error():
    import requests

    class Boom:
        def request(self, *a, **k):
            raise requests.exceptions.ConnectionError()
    with pytest.raises(H.HubSpotError, match="Couldn't reach"):
        H.HubSpot("t", session=Boom()).list_companies()


def test_paging_follows_after_cursor():
    s = FakeSession([FakeResp(200, {"results": [{"id": "1"}], "paging": {"next": {"after": "abc"}}}),
                     FakeResp(200, {"results": [{"id": "2"}]})])
    assert [r["id"] for r in H.HubSpot("t", session=s).list_companies()] == ["1", "2"]
    assert s.calls[1][2]["params"]["after"] == "abc"


def test_create_task_then_default_association():
    s = FakeSession([FakeResp(201, {"id": "99"}), FakeResp(200, {})])
    tid = H.HubSpot("t", session=s).create_task("555", "Subj", "Body", "CALL", "HIGH", 2, owner_id="7")
    assert tid == "99"
    method, url, kw = s.calls[0]
    props = kw["json"]["properties"]
    assert (method, url.endswith("/crm/v3/objects/tasks")) == ("POST", True)
    assert props["hs_task_subject"] == "Subj" and props["hs_task_priority"] == "HIGH"
    assert props["hs_task_type"] == "CALL" and props["hubspot_owner_id"] == "7"
    assert H.TASK_MARKER in props["hs_task_body"]
    assert s.calls[1][0] == "PUT"
    assert s.calls[1][1].endswith("/crm/v4/objects/tasks/99/associations/default/companies/555")


def test_cockpit_companies_filters_on_tag():
    s = FakeSession([FakeResp(200, {"results": [
        {"id": "1", "properties": {"cockpit_demo_record": "true"}},
        {"id": "2", "properties": {"cockpit_demo_record": None}},
        {"id": "3", "properties": {}}]})])
    assert [c["id"] for c in H.HubSpot("t", session=s).cockpit_companies()] == ["1"]


def test_offsets_round_trip_through_hubspot_dates(demo):
    companies, _, _ = demo
    today = date(2026, 12, 4)
    records = [{"id": str(i), "properties": {"domain": r["account_key"], **H.frame_row_to_properties(r, today)}}
               for i, (_, r) in enumerate(companies.iterrows())]
    back = H.companies_to_frame(records, today).set_index("account_key")
    orig = companies.set_index("account_key")
    for col in ("renewal_in_days", "customer_since_days", "last_touch_days", "contract_seats", "arr_eur"):
        pd.testing.assert_series_equal(back[col].astype(float), orig[col].astype(float), check_names=False)


def test_epoch_ms_dates_are_parsed():
    assert H._parse_date("1796342400000") == date(2026, 12, 4)


def test_records_missing_key_dates_are_skipped():
    recs = [{"id": "1", "properties": {"domain": "a.example", "cockpit_renewal_date": None,
                                       "cockpit_customer_since": "2024-01-01"}}]
    assert H.companies_to_frame(recs).empty
