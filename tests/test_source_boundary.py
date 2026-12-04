# Copyright 2026 - Foobucket

"""Exercise documented feeds and metadata handling without network access."""

import asyncio
import json
import sys
from collections import deque
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from importlib import import_module
from pathlib import Path
from types import ModuleType

import pytest

# Use an isolated name so these pure-module tests work outside HA without
# replacing the real integration package used by lifecycle tests.
_module_name = "udot_source_boundary"
_namespace = ModuleType(_module_name)
_namespace.__path__ = [str(Path(__file__).parents[1] / "custom_components" / "udot_utah")]
sys.modules[_module_name] = _namespace
definitions = import_module(f"{_module_name}.definitions")
gateway_module = import_module(f"{_module_name}.gateway")
records_module = import_module(f"{_module_name}.records")
reports_module = import_module(f"{_module_name}.reports")
scope_module = import_module(f"{_module_name}.scope")


@pytest.mark.parametrize(
    ("feed", "endpoint", "row"),
    [
        ("alerts", "v2/get/alerts", {"Id": 1, "Regions": ["Wasatch"], "HighImportance": False}),
        ("events", "v2/get/event", {"ID": 8, "IsFullClosure": True, "RoadwayName": "I-15"}),
        ("roadconditions", "v3/get/roadconditions", {"Id": 2, "RoadCondition": "Dry", "EncodedPolyline": []}),
        ("weatherstations", "v2/get/weatherstations", {"Id": 3, "AirTemperature": "42 °F", "Latitude": None}),
        ("cameras", "v2/get/cameras", {"Id": 4, "Views": [{"Id": 7, "Status": "Enabled"}]}),
        ("messagesigns", "v2/get/messagesigns", {"Id": "UT-1", "Messages": ["<MSG>A<BR/>B</MSG>"]}),
        ("snowplows", "v2/get/servicevehicles", {"Id": 5, "Bearing": "North", "EncodedPolyline": ""}),
        ("forecast", "v2/get/futuredrivingconditions", {"Id": 6, "ForecastInfo": [{"Condition": "Yellow"}]}),
        ("mountainpasses", "v2/get/mountainpasses", {"Id": 9, "MaxElevation": "10200"}),
        ("restareas", "v2/get/restareas", {"Id": -10, "CarStalls": "0", "TruckStalls": "3"}),
    ],
)
def test_documented_feed_shape(feed, endpoint, row):
    """Parse a synthetic row shaped like each published endpoint example."""
    assert len(definitions.FEEDS) == 10
    assert definitions.FEEDS[feed].path == f"/api/{endpoint}"
    report = records_module.normalize_records(feed, [row])[0]
    assert report.source == feed
    assert report.identifier == str(row.get("Id", row.get("ID")))
    assert report.title


def test_nested_fields_and_immutable_records():
    """Read a documented camera wrapper, dated restriction and sign presentation."""
    camera = records_module.normalize_records(
        "cameras", [{"Id": 0, "Views": {"View": [{"Id": 2, "Status": "Enabled"}]}}]
    )[0]
    assert camera.attributes["views"][0]["id"] == "2"
    with pytest.raises(TypeError):
        camera.attributes["views"][0]["status"] = "Disabled"

    event = records_module.normalize_records(
        "events",
        [
            {
                "Id": 1,
                "IsFullClosure": "unknown",
                "TrafficRestrictions": [
                    {"ProjectId": "Ramp", "StartDate": "1800000000", "EndDate": 1800003600}
                ],
            }
        ],
    )[0]
    assert event.attributes["is_full_closure"] is None
    assert reports_module.get_report_windows(event)[0].start == datetime.fromtimestamp(1800000000, UTC)

    sign = records_module.normalize_records("messagesigns", [{"Id": 2, "Messages": ["<MSG>A<BR/>B</MSG>"]}])[
        0
    ]
    assert sign.attributes["messages"] == ("<MSG>A<BR/>B</MSG>",)
    assert sign.attributes["message_text"] == ("A\nB",)


def test_credentials_stay_out_of_exported_details():
    """Remove both nested credential fields and query credentials in free text."""
    assert reports_module.get_public_value(
        {
            "camera_url": "https://example.invalid/snapshot",
            "nested": [{"developer_key": "synthetic-key", "label": "text?token=example&visible=yes"}],
        }
    ) == {"nested": [{"label": "text?token=[redacted]&visible=yes"}]}


def test_polyline_and_corridor_index_use_the_right_position():
    """Find a long crossing but ignore a plow track when the current fix is away."""
    center = (-111.9, 40.7)
    route = [[center[0], 40.55 + index * 0.001] for index in range(300)]
    scope = scope_module.Scope.create(
        {
            "mode": "corridor",
            "corridor": {"type": "LineString", "coordinates": route},
            "buffer_km": 0.1,
            "is_unlocated_included": False,
        }
    )
    lines = (((-112.1, center[1]), (-111.7, center[1])),)
    crossing = records_module.TrafficRecord("events", "1", "Crossing", None, None, None, None, lines, {})
    plow = records_module.TrafficRecord("snowplows", "2", "Plow", 39.0, -112.0, None, None, lines, {})
    assert scope.select([plow, crossing]) == (crossing,)

    report = records_module.normalize_records(
        "roadconditions", [{"Id": 1, "EncodedPolyline": ["_p~iF~ps|U_ulLnnqC_mqNvxq`@", "??AA"]}]
    )[0]
    assert report.geometry[0][0] == (-120.2, 38.5)
    assert report.geometry[1] == ((0.0, 0.0), (0.00001, 0.00001))
    with pytest.raises(records_module.MalformedFeed):
        records_module.normalize_records("roadconditions", [{"Id": 1, "EncodedPolyline": "?"}])


class _Response:
    """Deliver a single synthetic response body through the normal streaming seam."""

    def __init__(self, status=200, payload=(), headers=None, *, body=None):
        self.status = status
        self.headers = headers or {}
        self.body = json.dumps(payload).encode() if body is None else body
        self.content_length = len(self.body)
        self.content = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return None

    async def iter_chunked(self, chunk_size):
        for offset in range(0, len(self.body), chunk_size):
            yield self.body[offset : offset + chunk_size]


class _Session:
    """Collect request metadata without opening any HTTP connection."""

    def __init__(self, *responses):
        self.responses = deque(responses)
        self.calls = []

    def get(self, url, **arguments):
        self.calls.append((asyncio.get_running_loop().time(), url, arguments))
        return self.responses.popleft()


def test_shared_budget_coalesces_a_concurrent_forced_refresh(monkeypatch):
    """Never duplicate a same-feed request or skip the slot between HTTP starts."""
    monkeypatch.setattr(gateway_module, "REQUEST_SPACING_SECONDS", 0.01)
    session = _Session(_Response(payload=[{"Id": 1}]), _Response(payload=[{"ID": 2}]))

    async def check():
        gateway = gateway_module.TrafficGateway(session, "synthetic-key")
        first, second = await asyncio.gather(
            gateway.async_refresh(("alerts", "events"), force=True),
            gateway.async_refresh(("alerts", "events"), force=True),
        )
        assert first == second
        assert all(snapshot.is_available for snapshot in first.values())

    asyncio.run(check())
    assert len(session.calls) == 2
    assert session.calls[1][0] - session.calls[0][0] >= 0.009
    for _, url, request in session.calls:
        assert url.startswith(definitions.API_ORIGIN)
        assert request["allow_redirects"] is False
        assert request["auto_decompress"] is False
        assert request["params"]["key"] == "synthetic-key"


def test_malformed_or_throttled_response_preserves_last_complete_data(monkeypatch):
    """Keep good records while refusing to present a partial or throttled feed as clear."""
    monkeypatch.setattr(gateway_module, "REQUEST_SPACING_SECONDS", 0)
    monkeypatch.setattr(gateway_module, "MIN_FORCED_AGE_SECONDS", 0)
    session = _Session(
        _Response(payload=[{"Id": 1}]),
        _Response(payload=[{"Id": 2}, {"Message": "missing ID"}]),
        _Response(status=429, headers={"Retry-After": "120"}),
    )

    async def check():
        gateway = gateway_module.TrafficGateway(session, "synthetic-key")
        success = (await gateway.async_refresh(("alerts",)))["alerts"]
        bad = (await gateway.async_refresh(("alerts",), force=True))["alerts"]
        assert success.is_available and not bad.is_available
        assert bad.records is success.records and bad.last_success == success.last_success
        paused = (await gateway.async_refresh(("alerts",), force=True))["alerts"]
        assert not paused.is_available and paused.records is success.records
        other = (await gateway.async_refresh(("events",), force=True))["events"]
        assert not other.is_available and other.records == ()

    asyncio.run(check())
    assert len(session.calls) == 3


def test_gateway_rejects_redirects_and_repairs_the_shared_key(monkeypatch):
    """Keep redirect targets private and recheck an explicitly rejected credential."""
    monkeypatch.setattr(gateway_module, "REQUEST_SPACING_SECONDS", 0)
    session = _Session(
        _Response(status=302, headers={"Location": "https://example.invalid/?key=synthetic-key"}),
        _Response(status=401),
        _Response(payload=[]),
    )

    async def check():
        gateway = gateway_module.TrafficGateway(session, "synthetic-key")
        before = (await gateway.async_refresh(("events",)))["events"]
        assert not before.is_available and "synthetic-key" not in before.error
        with pytest.raises(gateway_module.AuthError):
            await gateway.async_refresh(("alerts",))
        with pytest.raises(gateway_module.AuthError):
            await gateway.async_refresh(("events",), force=True)
        await gateway.async_validate()

    asyncio.run(check())
    assert len(session.calls) == 3


@pytest.mark.parametrize(
    "body",
    [
        b"<Error><Message>Invalid Key</Message></Error>",
        b'{"Message":"Invalid Key"}',
        b'{"Error":{"Message":"Invalid Key"}}',
    ],
)
def test_provider_bad_request_can_reject_the_key(body):
    """Treat a confirmed UDOT invalid-key response as a credential failure."""
    session = _Session(_Response(status=400, body=body))

    async def check():
        gateway = gateway_module.TrafficGateway(session, "synthetic-key")
        with pytest.raises(gateway_module.AuthError, match="UDOT rejected the developer API key"):
            await gateway.async_validate()

    asyncio.run(check())
    assert len(session.calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        b"<html><title>Bad request</title><p>Invalid Key or invalid format</p></html>",
        b'{"Message":"Invalid format","Documentation":"Check for an Invalid Key"}',
        b"<Error><Message>Invalid Key</Message></Error>" + b" " * 5000,
    ],
)
def test_other_bad_requests_do_not_invalidate_the_shared_key(monkeypatch, body):
    """Report ambiguous or oversized errors without exposing provider content."""
    monkeypatch.setattr(gateway_module, "REQUEST_SPACING_SECONDS", 0)
    session = _Session(_Response(status=400, body=body), _Response(payload=[]))

    async def check():
        gateway = gateway_module.TrafficGateway(session, "synthetic-key")
        bad = (await gateway.async_refresh(("alerts",)))["alerts"]
        assert not bad.is_available and bad.error == "UDOT metadata returned HTTP 400"
        assert (await gateway.async_refresh(("events",)))["events"].is_available

    asyncio.run(check())
    assert len(session.calls) == 2


def test_partial_rows_keep_previous_ids_and_never_report_complete(monkeypatch):
    """Publish good rows, retain last values for both copies of duplicate IDs, and recover."""
    monkeypatch.setattr(gateway_module, "REQUEST_SPACING_SECONDS", 0)
    monkeypatch.setattr(gateway_module, "MIN_FORCED_AGE_SECONDS", 0)
    initial = [{"Id": 1, "Message": "Known report"}, {"Id": 2, "Message": "Previously seen"}]
    partial = [
        {"Id": 1, "Message": "First duplicate"},
        {"Id": 1, "Message": "Second duplicate"},
        {"Message": "No identifier"},
        *({"Id": number, "Message": "Synthetic alert"} for number in range(3, 63)),
    ]
    session = _Session(_Response(payload=initial), _Response(payload=partial), _Response(payload=[]))

    async def check():
        gateway = gateway_module.TrafficGateway(session, "synthetic-key")
        before = (await gateway.async_refresh(("alerts",)))["alerts"]
        candidate = (await gateway.async_refresh(("alerts",), force=True))["alerts"]
        assert not candidate.is_available and candidate.row_count == 63 and candidate.rejected_rows == 3
        assert candidate.last_success == before.last_success
        assert candidate.last_received >= before.last_received
        assert {record.identifier: record for record in candidate.records}["1"].title == "Known report"
        assert {record.identifier: record for record in candidate.records}["2"].title == "Previously seen"
        assert gateway.get_fresh_sources(("alerts",)) == ()
        complete = (await gateway.async_refresh(("alerts",), force=True))["alerts"]
        assert complete.is_available and complete.records == () and complete.rejected_rows == 0
        assert gateway.get_fresh_sources(("alerts",)) == ("alerts",)

    asyncio.run(check())


def test_normalization_recovers_known_good_field_variants():
    """Retain repeated identical fields, nullable views and unknown stall counts."""
    camera, empty = records_module.normalize_records(
        "cameras",
        [
            {"ID": 5, "Id": 5, "Views": [{"Status": "Disabled"}, {"Id": 6, "Status": "Enabled"}]},
            {"Id": 7, "Views": {"View": None}},
        ],
    )
    assert [view["id"] for view in camera.attributes["views"]] == ["6"]
    assert empty.attributes["views"] == ()
    area = records_module.normalize_records(
        "restareas", [{"Id": 8, "CarStalls": "-1", "TruckStalls": "2.5"}]
    )[0]
    assert area.attributes["car_stalls"] is None and area.attributes["truck_stalls"] is None
    segment = records_module.normalize_records("roadconditions", [{"Id": 9, "EncodedPolyline": "??AA"}])[0]
    assert segment.geometry and segment.latitude is None and segment.longitude is None


def test_retry_after_caps_provider_values_and_handles_invalid_dates():
    """Avoid indefinite provider pauses while honoring normal delay headers."""
    now = datetime.now(UTC)
    assert gateway_module._retry_after("32") == 32
    assert gateway_module._retry_after("junk") == gateway_module.DEFAULT_PAUSE_SECONDS
    assert gateway_module._retry_after("1e100") == gateway_module.MAX_PROVIDER_PAUSE_SECONDS
    assert gateway_module._retry_after(format_datetime(now + timedelta(days=1), usegmt=True)) == (
        gateway_module.MAX_PROVIDER_PAUSE_SECONDS
    )
    assert gateway_module._retry_after(format_datetime(now - timedelta(days=1), usegmt=True)) == (
        gateway_module.REQUEST_SPACING_SECONDS
    )


def test_instance_budget_shares_throttle_and_validation_uses_cached_success(monkeypatch):
    """Pause different credentials together and avoid recent successful duplicate probes."""
    monkeypatch.setattr(gateway_module, "REQUEST_SPACING_SECONDS", 0)
    first = _Session(_Response(payload=[]), _Response(status=429, headers={"Retry-After": "30"}))
    second = _Session(_Response(payload=[]))

    async def check():
        budget = gateway_module.RequestBudget()
        primary = gateway_module.TrafficGateway(first, "synthetic-key-1", budget)
        secondary = gateway_module.TrafficGateway(second, "synthetic-key-2", budget)
        await primary.async_validate()
        await primary.async_validate()
        assert len(first.calls) == 1
        assert (await primary.async_refresh(("alerts",), force=True))["alerts"].is_available
        assert len(first.calls) == 1
        await primary.async_refresh(("events",))
        assert not (await secondary.async_refresh(("alerts",)))["alerts"].is_available
        assert second.calls == []
        assert secondary.diagnostics(("alerts", "unknown"))["sources"].keys() == {"alerts"}
        assert secondary.diagnostics(("alerts",))["provider_pause_remaining_s"] > 0

    asyncio.run(check())


def test_key_validation_uses_the_next_paced_slot(monkeypatch):
    """Prioritize a new key check over an already waiting background poll."""
    monkeypatch.setattr(gateway_module, "REQUEST_SPACING_SECONDS", 0.01)
    starts = []

    async def check():
        budget = gateway_module.RequestBudget()
        budget.next_start = asyncio.get_running_loop().time() + 0.03

        async def reserve(is_key_check):
            await budget.async_reserve(is_key_check=is_key_check)
            starts.append(is_key_check)

        background = asyncio.create_task(reserve(False))
        await asyncio.sleep(0)
        await asyncio.gather(background, reserve(True))

    asyncio.run(check())
    assert starts == [True, False]


def test_metadata_retries_transient_errors_under_the_budget(monkeypatch):
    """Retry a provider outage once and publish a complete empty response on recovery."""
    monkeypatch.setattr(gateway_module, "REQUEST_SPACING_SECONDS", 0.01)
    session = _Session(_Response(status=503), _Response(payload=[]))

    async def check():
        gateway = gateway_module.TrafficGateway(session, "synthetic-key")
        snapshot = (await gateway.async_refresh(("alerts",)))["alerts"]
        assert snapshot.is_available and snapshot.records == () and snapshot.row_count == 0

    asyncio.run(check())
    assert len(session.calls) == 2 and session.calls[1][0] - session.calls[0][0] >= 0.009


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (400, b'{"message":null,"error":"Invalid Key"}'),
        (200, b'<Error xmlns="urn:udot"><Code>42</Code><Message><![CDATA[Invalid Key]]></Message></Error>'),
    ],
)
def test_key_rejection_envelopes_can_vary(status, body):
    """Recognize the provider's message despite wrappers and unexpected status."""
    session = _Session(_Response(status=status, body=body))

    async def check():
        with pytest.raises(gateway_module.AuthError):
            await gateway_module.TrafficGateway(session, "synthetic-key").async_validate()

    asyncio.run(check())


def _point_report(identifier, lon, lat, *, road=None, direction=None, source="events", updated=None):
    """Build a synthetic located report for scope ranking assertions."""
    return records_module.TrafficRecord(
        source,
        identifier,
        f"Synthetic {identifier}",
        lat,
        lon,
        road,
        direction,
        (),
        {"last_updated": updated},
    )


def test_corridor_ranks_by_route_clearance_instead_of_its_start():
    """Prefer a nearer offset at the far end regardless of input order."""
    scope = scope_module.Scope.create(
        {
            "mode": "corridor",
            "corridor": {"type": "LineString", "coordinates": [[-111.90, 40.20], [-111.90, 41.20]]},
            "buffer_km": 2,
            "record_limit": 1,
        }
    )
    wider_offset_near_start = _point_report("1", -111.919, 40.24)
    closer_offset_near_end = _point_report("2", -111.903, 41.17)
    ranked = (closer_offset_near_end, wider_offset_near_start)
    assert scope.select(ranked) == ranked
    assert scope.select(list(reversed(ranked))) == ranked
    radius = scope_module.Scope.create(
        {"mode": "radius", "latitude": 40.2, "longitude": -111.9, "radius_km": 150}
    )
    assert radius.select(ranked) == tuple(reversed(ranked))


def test_statewide_rank_and_direction_respect_provider_semantics():
    """Rank by configured center or recency and ignore camera pointing direction."""
    near = _point_report("2", -111.9, 40.2, road="I-15N", direction="NB", updated=10)
    far = _point_report("10", -112, 41.2, road="I-15 SB", direction="SB", updated=20)
    camera = _point_report(
        "1", -111.91, 40.3, road="SR-67 Legacy Parkway", direction="South", source="cameras"
    )
    scenic = _point_report("21", -111.9, 40.4, road="US-89 / State St")
    centered = scope_module.Scope.create({"mode": "statewide", "latitude": 40.2, "longitude": -111.9})
    assert centered.select((far, near)) == (near, far)
    assert scope_module.Scope.create({"mode": "statewide"}).select((near, far)) == (far, near)
    filters = scope_module.Scope.create(
        {"mode": "statewide", "roads": "I-15 NB, Legacy Pkwy, State Street", "direction": "northbound"}
    )
    assert {record.identifier for record in filters.select((near, far, camera, scenic))} == {"2", "1", "21"}
