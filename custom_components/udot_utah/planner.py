# Copyright 2026 - Foobucket
"""Local departure comparisons using a single set of immutable trip snapshots."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from hashlib import blake2s
from heapq import nsmallest
from secrets import token_bytes

from .records import TrafficRecord, read_flag
from .reports import ReportWindow, get_public_value, get_report_windows, public_readings
from .summaries import Details, Trip, _stamp, compare_trips, short, updated

# Configuration fingerprints stay meaningful only during this process. A user
# cannot use them to guess a trip's center by hashing candidate coordinates.
_SESSION = token_bytes(32)
_DETAIL_LIMIT = 8
_EVIDENCE_LIMIT = 5


def _intersection(
    windows: Sequence[ReportWindow], start: datetime, end: datetime
) -> list[tuple[datetime, datetime]]:
    """Clip sorted windows, then union them so overlapping restrictions count once."""
    spans: list[tuple[datetime, datetime]] = []
    for window in windows:
        if window.end <= start or (window.start > start if start == end else window.start >= end):
            continue
        left, right = max(start, window.start), min(end, window.end)
        if spans and left <= spans[-1][1]:
            spans[-1] = spans[-1][0], max(spans[-1][1], right)
        else:
            spans.append((left, right))
    return spans


def overlap_signature(records: Sequence[TrafficRecord], departure: datetime, duration_minutes: int) -> str:
    """Fingerprint intersections independently of ordering and changes outside the drive."""
    start = departure.astimezone(UTC)
    end = start + timedelta(minutes=duration_minutes)
    hits = sorted(
        (record.identifier, spans)
        for record in records
        if read_flag(record.attributes.get("is_full_closure")) is True
        and (spans := _intersection(get_report_windows(record), start, end))
    )
    return blake2s(repr(hits).encode(), digest_size=16).hexdigest()


def _identity(record: TrafficRecord) -> Details:
    """Offer enough information for a reader to find a report without its geometry."""
    return {
        "id": record.identifier,
        "roadway": short(record.roadway, 60),
        "direction": short(record.direction, 24),
        "location": short(record.attributes.get("location"), 80) or short(record.title, 80),
        "updated_at": _stamp(updated(record)),
    }


def _choice(
    trip: Trip, departure: datetime, duration: int, participants: dict[str, list[str]], key: str
) -> Details:
    """Count every explicit flag, even when a report has no usable interval."""
    end = departure + timedelta(minutes=duration)
    result: Details = dict(
        departure=departure.isoformat(),
        end=end.isoformat(),
        overlaps=None,
        unknown_timing=None,
        unknown_flags=None,
        next_boundary=None,
        boundary_type=None,
        omitted_details=0,
        records=[],
    )
    feed = trip.feeds.get("events")
    if not feed or not feed.is_available:
        return result

    unknown_flags = unknown_timing = 0
    next_boundary = None
    hits = []
    for record in feed.matches:
        flag = read_flag(record.attributes.get("is_full_closure"))
        if flag is not True:
            unknown_flags += int(flag is None)
            continue
        windows = feed.schedule(record)
        if not windows:
            unknown_timing += 1
            continue
        for window in windows:
            boundary = window.start if window.start > departure else window.end
            if departure < boundary and (next_boundary is None or boundary < next_boundary):
                next_boundary = boundary
                result["boundary_type"] = "start" if boundary == window.start else "end"
        if spans := _intersection(windows, departure, end):
            hits.append((spans[0][0], record.identifier, record, spans, windows))
            participants[record.identifier].append(key)

    for first, identifier, record, spans, windows in nsmallest(_DETAIL_LIMIT, hits, key=lambda row: row[:2]):
        current = next(w for w in windows if w.start <= first < w.end)
        result["records"].append(
            {
                **_identity(record),
                "start": current.start.isoformat(),
                "end": current.end.isoformat(),
                "interval_count": len(spans),
                "overlap_seconds": sum((b - a).total_seconds() for a, b in spans),
                "lanes_affected": short(record.attributes.get("lanes_affected")),
                "restriction": short(current.description),
                "trips": participants[identifier],
            }
        )
    result.update(
        overlaps=len(hits),
        unknown_timing=unknown_timing,
        unknown_flags=unknown_flags,
        next_boundary=_stamp(next_boundary),
        omitted_details=max(0, len(hits) - _DETAIL_LIMIT),
    )
    return result


def _event_details(record: TrafficRecord, metric: bool, es: bool) -> Details:
    """Keep posted labels and distinguish a numerical limit from unverified text."""
    fields, units = public_readings(record, metric=metric)
    lines = []
    for field, label in (
        ("lanes_affected", "Carriles afectados" if es else "Lanes affected"),
        ("number_of_affected_lanes", "Afectados" if es else "Affected"),
        ("number_of_total_lanes", "Total"),
        ("expected_impact", "Impacto previsto" if es else "Expected impact"),
        ("mp_start", "MP"),
        ("mp_end", "MP"),
        ("detour_instructions", "Desvío" if es else "Posted detour"),
    ):
        if isinstance(value := fields.get(field), (str, int, float)) and (text := short(str(value), 140)):
            lines.append(f"{label} · {text}")
    limits: list[Details] = []
    restrictions = fields.get("restrictions")
    rows = enumerate(restrictions) if isinstance(restrictions, list) else ((None, restrictions),)
    for index, row in rows:
        if isinstance(row, dict):
            prefix = "restrictions" if index is None else f"restrictions.{index}"
            for field, label in (
                ("speed", "Velocidad"),
                ("width", "Ancho"),
                ("height", "Altura"),
                ("weight", "Peso"),
                ("length", "Largo"),
            ):
                if (value := row.get(field)) is None:
                    continue
                unit = units.get(f"{prefix}.{field}")
                # Only quantities decoded by public_readings have a trustworthy
                # unit. Never bind an unlabelled length to a vehicle dimension.
                if unit and len(limits) < 12:
                    limits.append({"field": field, "value": value, "unit": unit})
                amount = (
                    f"{value:.6g} {unit}"
                    if unit
                    else f"{short(str(value), 40)} ({'sin verificar' if es else 'unverified'})"
                )
                lines.append(f"{label if es else field.title()} · {amount}")
    return {"details": lines[:12], "limits": limits}


def _relevant(record: TrafficRecord) -> bool:
    """Rank explicit forecast categories or reports with useful road information."""
    a = record.attributes
    if record.source == "forecast":
        return any(
            short(item.get("condition")) in {"Red", "Yellow"} for item in (a.get("forecast_info") or ())
        )
    if record.source == "roadconditions":
        return (short(a.get("road_condition")) or "").casefold() not in {
            "",
            "dry",
            "clear",
            "normal",
            "good",
            "unknown",
        }
    if record.source == "events":
        return bool(
            a.get("restrictions") or a.get("detour_instructions") or read_flag(a.get("is_full_closure"))
        )
    return read_flag(a.get("high_importance")) is True


def _lines(record: TrafficRecord) -> list[str]:
    """Preserve provider order and relative labels. Never derive a forecast timestamp."""
    a = record.attributes
    if record.source == "forecast":
        periods = a.get("forecast_info") or ()
        # Include the first highlighted period even if it lies outside the normal preview.
        selected = list(periods[:4])
        flagged = next((r for r in periods if short(r.get("condition")) in {"Red", "Yellow"}), None)
        if flagged and flagged not in selected:
            selected.append(flagged)
        return [
            " · ".join(
                filter(None, (short(r.get(f), 60) for f in ("timeframe", "condition", "condition_reason")))
            )
            for r in selected
        ]
    if record.source == "messagesigns":
        return [str(get_public_value(page))[:250] for page in (a.get("message_text") or ())[:5]]
    return [
        text
        for name in (
            "road_condition",
            "weather_condition",
            "condition",
            "headline",
            "message",
            "description",
            "comment",
        )
        if (text := short(a.get(name), 120))
    ]


def _evidence(trip: Trip, es: bool) -> Details:
    """Keep travel order, reserving room for an important record beyond the first page."""
    result: Details = {}
    for source in ("roadconditions", "forecast", "events", "alerts", "messagesigns"):
        feed = trip.feeds.get(source)
        if not feed or not feed.is_available:
            continue
        selected = list(feed.matches[:_EVIDENCE_LIMIT])
        first = next((r for r in feed.matches if _relevant(r)), None)
        if first and first not in selected:
            selected[-1] = first
        result[source] = {
            "records": [
                {
                    **_identity(r),
                    "adverse": _relevant(r),
                    **(_event_details(r, trip.metric, es) if source == "events" else {"details": _lines(r)}),
                }
                for r in selected
            ],
            "omitted_details": len(feed.matches) - len(selected),
        }
    return result


def plan_trips(
    trips: Mapping[str, Trip],
    now: datetime,
    departure: datetime,
    language: str,
    duration_minutes: int | None,
    offsets: tuple[int, ...],
    record_id: str | None = None,
) -> Details:
    """Compare at most twelve drive windows from a single snapshot per participating trip."""
    departure = departure.astimezone(UTC)
    result = compare_trips(trips, now, departure, language)
    summaries = result["trips"]
    signatures = set()
    stamps = set()
    for key, trip in trips.items():
        options = trip.options
        duration = duration_minutes if duration_minutes is not None else options.get("duration_minutes", 0)
        feed = trip.feeds.get("events")
        info = summaries[key]["sources"].get("events", {})
        # Compare restrictive filters independently from the geometry the user
        # deliberately changed. Do not return a route, home address or filter values.
        rule = options.get("feed_options", {}).get("events", {})
        signatures.add(
            repr((options.get("roads"), options.get("direction"), options.get("is_unlocated_included"), rule))
        )
        stamps.add(info.get("last_success"))
        summaries[key]["plan"] = {
            "revision": blake2s(
                repr((options, trip.scope, trip.metric)).encode(), key=_SESSION, digest_size=12
            ).hexdigest(),
            "duration_minutes": duration,
            "status": info.get("status", "disabled"),
            "last_success": info.get("last_success"),
            "route_order": bool(trip.scope.route_order and trip.scope.mode == "corridor"),
            "unknown_directions": sum(not r.direction for r in feed.matches)
            if feed and feed.is_available
            else None,
            "choices": [],
            "evidence": _evidence(trip, language == "es"),
        }

    for offset in offsets:
        participants: dict[str, list[str]] = defaultdict(list)
        for key, trip in trips.items():
            plan = summaries[key]["plan"]
            choice = _choice(
                trip, departure + timedelta(minutes=offset), plan["duration_minutes"], participants, key
            )
            if record_id is not None:
                choice["requested_overlap"] = (
                    None if choice["overlaps"] is None else key in participants.get(record_id, [])
                )
            plan["choices"].append(choice)
            if result["shared_events"] is None:
                for detail in choice["records"]:
                    detail["trips"] = None
    for summary in summaries.values():
        plan = summary["plan"]
        plan["different_filters"] = len(signatures) > 1
        plan["different_snapshots"] = len(stamps) > 1
        count = plan["choices"][0]["overlaps"]
        if count is not None:
            summary["summary"] += (
                f" Cierres con horario coincidente: {count}."
                if language == "es"
                else f" Overlapping closure reports: {count}."
            )
    return result
