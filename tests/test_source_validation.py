# Copyright 2026 - Foobucket

"""Validate user-supplied route geometry and UDOT's record formats."""

from datetime import UTC, datetime

import pytest

from custom_components.udot_utah import records, reports, scope


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("mode", "county", "choose radius"),
        ("radius_mi", True, "must be a number"),
        ("radius_mi", "six", "must be a number"),
        ("radius_mi", 0, "must be between"),
        ("roads", ["I-15"], "comma-separated list"),
        ("direction", [], "compass label"),
        ("direction", "uphill", "travel direction"),
        ("is_unlocated_included", "no", "true or false"),
        ("record_limit", 2.5, "integer"),
    ],
)
def test_invalid_scope_settings_identify_the_problem(field, value, reason):
    """Reject invalid settings before a geographic filter can select records."""
    with pytest.raises(ValueError, match=reason):
        scope.Scope.create({"mode": "statewide", field: value})


def test_replacing_an_invalid_saved_distance():
    """A valid edit can recover an entry whose old distance is unreadable."""
    setting = scope.SCOPE_DISTANCES["radius"]
    assert setting.setting(6, False, {"radius_km": "missing"}) == ("radius_mi", 6.0)


_LINE = {"type": "LineString", "coordinates": [[-111.9, 40.6], [-111.9, 40.8]]}


@pytest.mark.parametrize(
    ("route", "reason"),
    [
        ('{"type":"LineString","coordinates":[[0,0],[0,NaN]]}', "valid GeoJSON"),
        ({"type": "LineString", "crs": {}}, "standard WGS84"),
        ({"type": "Feature", "geometry": None}, "contain WGS84"),
        ({"type": "FeatureCollection", "features": []}, "collection is invalid"),
        ({"type": "FeatureCollection", "features": [_LINE]}, "contain Features"),
        ({"type": "LineString", "coordinates": [[0, 0]]}, "at least two"),
        ({"type": "LineString", "coordinates": [[0, 0], [1]]}, "longitude and latitude"),
        ({"type": "LineString", "coordinates": [[0, 0], [1, True]]}, "must be numeric"),
    ],
)
def test_invalid_corridor_identifies_the_form_field(route, reason):
    """A malformed GeoJSON route returns a translated corridor error."""
    with pytest.raises(scope.ScopeInputError, match=reason) as caught:
        scope.Scope.create({"mode": "corridor", "corridor": route})
    assert caught.value.field == "corridor"
    assert caught.value.translation_key == "invalid_corridor"


@pytest.mark.parametrize(
    "route",
    [
        " " * (scope.MAX_CORRIDOR_TEXT + 1),
        {"type": "MultiLineString", "coordinates": [_LINE["coordinates"]] * (scope.MAX_CORRIDOR_LINES + 1)},
        {
            "type": "FeatureCollection",
            "features": [{"type": "Feature", "geometry": _LINE}] * (scope.MAX_CORRIDOR_LINES + 1),
        },
        {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "MultiLineString",
                        "coordinates": [_LINE["coordinates"]] * scope.MAX_CORRIDOR_LINES,
                    },
                },
                {"type": "Feature", "geometry": _LINE},
            ],
        },
        {"type": "LineString", "coordinates": [[0, 0]] * (scope.MAX_CORRIDOR_POINTS + 1)},
    ],
    ids=("text", "lines", "features", "combined-lines", "positions"),
)
def test_oversized_corridor_has_a_size_specific_error(route):
    """Limit the entire route, including positions spread across feature boundaries."""
    with pytest.raises(scope.ScopeInputError) as caught:
        scope.Scope.create({"mode": "corridor", "corridor": route})
    assert caught.value.field == "corridor"
    assert caught.value.translation_key == "corridor_too_large"


def test_corridor_ignores_altitude_and_selects_parallel_road_segments():
    """Apply lateral clearance and a road filter to line-only UDOT records."""
    route = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[lon, lat, 4300] for lon, lat in _LINE["coordinates"]],
                },
            }
        ],
    }
    area = scope.Scope.create({"mode": "corridor", "corridor": route, "buffer_mi": 1, "roads": "I-15"})
    assert area.corridor == (((-111.9, 40.6), (-111.9, 40.8)),)
    rows = [
        {
            "Id": key,
            "RoadwayName": road,
            "Latitude": 40.64,
            "LatitudeSecondary": 40.70,
            "Longitude": lon,
            "LongitudeSecondary": lon,
        }
        for key, road, lon in ((1, "I-15", -111.89), (2, "I-15", -111.82), (3, "US-89", -111.9))
    ]
    near, far, wrong_road = records.normalize_records("events", rows)
    assert area.select([far, wrong_road, near]) == (near,)


@pytest.mark.parametrize(
    ("feed", "bad_row"),
    [
        ("events", "bad row"),
        ("events", {"Id": 1, "Latitude": -91}),
        ("events", {"Id": 1, "Longitude": 181}),
        ("events", {"Id": 1, "Speed": float("inf")}),
        ("events", {"Id": 1, "Restriction": {"\udc00": 5}}),
        ("events", {"Id": 1, "LastUpdated": 5, "last_updated": 4}),
        ("cameras", {"Id": 1, "Views": "unavailable"}),
        ("forecast", {"Id": 1, "ForecastInfo": [None]}),
        ("messagesigns", {"Id": 1, "Messages": ["road closed", None]}),
        ("roadconditions", {"Id": 1, "EncodedPolyline": 42}),
        ("roadconditions", {"Id": 1, "EncodedPolyline": "!"}),
        ("roadconditions", {"Id": 1, "EncodedPolyline": "_"}),
        ("roadconditions", {"Id": 1, "EncodedPolyline": "~~~~~B?"}),
        ("roadconditions", {"Id": 1, "EncodedPolyline": "??" * (records.MAX_POINTS_PER_RECORD + 1)}),
    ],
    ids=(
        "row-type",
        "latitude",
        "longitude",
        "infinite",
        "field-name",
        "field-collision",
        "views",
        "forecast",
        "sign-text",
        "line-type",
        "line-symbol",
        "line-truncation",
        "line-coordinate",
        "line-budget",
    ),
)
def test_one_malformed_row_keeps_sound_neighbors(feed, bad_row):
    """Discard only the bad row in a sufficiently large feed and preserve the rejection count."""
    good_ids = range(2, 22)
    parsed = records.normalize_feed(feed, [bad_row, *({"Id": key} for key in good_ids)])
    assert parsed.row_count == 21
    assert parsed.rejected_rows == 1
    assert [record.identifier for record in parsed.records] == list(map(str, good_ids))


def test_ambiguous_id_cannot_displace_good_records():
    """A malformed row that identifies two IDs must not withdraw either valid row."""
    parsed = records.normalize_feed("events", [{"ID": 1, "Id": 2}, *({"Id": key} for key in range(1, 21))])
    assert parsed.rejected_rows == 1
    assert [record.identifier for record in parsed.records] == list(map(str, range(1, 21)))


def test_provider_and_public_limits_on_nested_details():
    """Keep deep report details bounded independently during parsing and publication."""
    detail = "roadwork"
    for _ in range(records.MAX_FIELD_DEPTH + 1):
        detail = {"more": detail}
    with pytest.raises(records.MalformedFeed) as caught:
        records.normalize_feed("events", [{"Id": 1, "Detail": detail}])
    assert caught.value.rejected_rows == caught.value.row_count == 1

    projected = reports.get_public_value(detail)
    for _ in range(reports.DETAIL_NESTING_LIMIT):
        projected = projected["more"]
    assert projected is None


def test_container_errors_are_distinct_from_a_complete_empty_feed():
    """Reject an unknown source, non-array payload, and feed over the row limit."""
    with pytest.raises(ValueError, match="Unknown UDOT feed"):
        records.normalize_feed("unknown", [])
    with pytest.raises(records.MalformedFeed, match="feed array"):
        records.normalize_feed("events", {})
    count = records.MAX_RECORDS + 1
    with pytest.raises(records.MalformedFeed, match="too many feed rows") as caught:
        records.normalize_feed("events", [None] * count)
    assert caught.value.row_count == caught.value.rejected_rows == count


def test_record_variants_retain_provider_details():
    """Read scalar camera/sign variants, distinct road segments, and event detours."""
    [camera] = records.normalize_records("cameras", [{"Id": 1, "Views": {"View": {"Id": 2}}}])
    assert [view["id"] for view in camera.attributes["views"]] == ["2"]
    [sign] = records.normalize_records("messagesigns", [{"Id": 1, "Messages": "<msg>Left<br>lane</msg>"}])
    assert sign.attributes["message_text"] == ("Left\nlane",)
    [forecast] = records.normalize_records("forecast", [{"Id": 42, "Roadway": "I-15"}])
    assert forecast.title == "I-15 (42)"
    [event] = records.normalize_records("events", [{"Id": 1, "DetourPolyline": "??AA", "IsFullClosure": 1}])
    assert event.attributes["is_full_closure"] is True
    assert event.attributes["detour_geometry"] == (((0, 0), (0.00001, 0.00001)),)


def test_grouped_measurements_preserve_invalid_provider_text():
    """Publish well-formed thousands separators and keep unrecognized readings unlabeled."""
    valid, bad = records.normalize_records(
        "mountainpasses", [{"Id": 1, "MaxElevation": "10,759"}, {"Id": 2, "MaxElevation": "10,75 ft"}]
    )
    assert valid.attributes["max_elevation"] == 10759
    assert valid.measurement_units["max_elevation"] == "ft"
    assert bad.attributes["max_elevation"] == "10,75 ft"
    assert "max_elevation" not in bad.measurement_units
    [event] = records.normalize_records("events", [{"Id": 1, "Restrictions": {"Axles": "3"}}])
    attributes, units = reports.public_readings(event, metric=True)
    assert attributes["restrictions"] == {"axles": "3"}
    assert units == {}


def test_alert_fallback_intervals_and_unsupported_schedules():
    """Use dated alert bounds unless recurrence or invalid timestamps make them ambiguous."""
    row = {"Id": 1, "StartTime": 1700000000, "EndTime": 1700003600, "TrafficRestrictions": [None]}
    [alert] = records.normalize_records("alerts", [row])
    [window] = reports.get_report_windows(alert)
    assert window.start == datetime.fromtimestamp(row["StartTime"], UTC)
    assert window.end == datetime.fromtimestamp(row["EndTime"], UTC)
    for overrides in ({"Recurrence": "daily"}, {"EndTime": 1e100}):
        [alert] = records.normalize_records("alerts", [{**row, **overrides}])
        assert reports.get_report_windows(alert) == ()
