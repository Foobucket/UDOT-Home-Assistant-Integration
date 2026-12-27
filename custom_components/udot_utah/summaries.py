# Copyright 2026 - Foobucket

"""Compute bounded trip summaries from complete matches, independently of entity selection."""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from heapq import nsmallest
from typing import Any

from homeassistant.const import UnitOfLength

from .coordinator import ScopeFeed
from .records import TrafficRecord, read_flag
from .reports import (
    ReportWindow,
    display_measurement,
    get_aggregate_flag,
    get_public_value,
    get_report_instant,
    get_report_phase,
    get_report_windows,
)
from .scope import Scope

# These windows are user policy for recently updated evidence, not provider promises.
FRESHNESS = {"weatherstations": 30, "mountainpasses": 60, "snowplows": 15}
_PHASES = ("within_published_window", "unknown", "scheduled", "past_published_window")
_MAX_CLOSURES = 12
# Even escaped astral characters in every ID and text field must fit in 1 MiB.
_MAX_SEGMENTS = 50
_MAX_PERIODS = 200

type Details = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Trip:
    """Capture one coordinator revision before starting work outside the event loop."""

    feeds: Mapping[str, ScopeFeed]
    scope: Scope
    options: Mapping[str, Any]
    metric: bool


def _stamp(value: datetime | None) -> str | None:
    """Keep timestamps timezone-aware and absent times null."""
    return value.isoformat() if value else None


def short(value: object, length: int = 100) -> str | None:
    """Only admit bounded, sanitized scalar text into a summary."""
    if isinstance(value, str):
        return " ".join(str(get_public_value(value)).split())[:length] or None
    return None


def updated(record: TrafficRecord) -> datetime | None:
    """Use the time on the source record, never the time of the fetch."""
    return get_report_instant(record.attributes.get("last_updated"))


def _age_limit(record: TrafficRecord, options: Mapping[str, Any]) -> int:
    """Return the configured maximum age in minutes for a supported source."""
    return int(options.get("freshness_minutes", {}).get(record.source, FRESHNESS[record.source]))


def is_recent(record: TrafficRecord, now: datetime, options: Mapping[str, Any]) -> bool:
    """Exclude missing, future and stale readings, with an exclusive expiry boundary."""
    when = updated(record)
    return (
        record.source in FRESHNESS
        and when is not None
        and timedelta() <= now - when < timedelta(minutes=_age_limit(record, options))
    )


def next_age_change(record: TrafficRecord, now: datetime, options: Mapping[str, Any]) -> datetime | None:
    """Re-evaluate when the reading starts or ceases to count, without fetching anything."""
    if when := updated(record):
        if when > now:
            return when
        if is_recent(record, now, options):
            return when + timedelta(minutes=_age_limit(record, options))
    return None


def closures(
    records: Sequence[TrafficRecord],
    instant: datetime,
    *,
    schedule: Callable[[TrafficRecord], tuple[ReportWindow, ...]] = get_report_windows,
) -> Details:
    """Rank confirmed closure reports before applying the detail cap. Count each report once."""
    counts = dict.fromkeys(_PHASES, 0)
    next_start: datetime | None = None
    next_id = None
    missing = 0
    ranked = []
    for record in records:
        flag = read_flag(record.attributes.get("is_full_closure"))
        if flag is not True:
            missing += int(flag is None)
            continue
        windows = schedule(record)
        phase = get_report_phase(record, instant, windows=windows)
        counts[phase] += 1
        window = next((w for w in windows if w.end > instant), windows[-1] if windows else None)
        for w in windows:
            if w.start > instant and (next_start is None or w.start < next_start):
                next_start = w.start
                next_id = record.identifier
        ranked.append(
            (_PHASES.index(phase), window.start if window else instant, record.identifier, record, window)
        )
    rows = []
    for index, _, _, record, window in nsmallest(_MAX_CLOSURES, ranked, key=lambda row: row[:3]):
        fields = record.attributes
        rows.append(
            {
                "id": record.identifier,
                "roadway": short(record.roadway),
                "direction": short(record.direction, 32),
                "location": short(fields.get("location")) or short(record.title),
                "phase": _PHASES[index],
                "start": _stamp(window.start) if window else None,
                "end": _stamp(window.end) if window else None,
                "next_boundary": _stamp(window.start if instant < window.start else window.end)
                if window and instant < window.end
                else None,
                "restriction": short(window.description) if window else None,
                "lanes_affected": short(fields.get("lanes_affected")),
                "updated_at": _stamp(updated(record)),
            }
        )
    return {
        **counts,
        "total": len(ranked),
        "unknown_flags": missing,
        "next_start": _stamp(next_start),
        "next_record_id": next_id,
        "records": rows,
        "omitted_details": len(ranked) - len(rows),
    }


def _reading(trip: Trip, source: str, field: str, now: datetime, *, maximum: bool = False) -> Details:
    """Compute one recent extremum or count with coverage and timestamp evidence."""
    feed = trip.feeds[source]
    best: float | None = None
    winner: TrafficRecord | None = None
    oldest: datetime | None = None
    unit: str | None = None
    count = 0
    for record in feed.matches if feed.is_available else ():
        if not is_recent(record, now, trip.options):
            continue
        if source == "snowplows":
            if record.longitude is None or record.latitude is None:
                continue
            if field == "count":
                value = 1.0
            elif (km := trip.scope.distance_km(record.longitude, record.latitude)) is None:
                continue
            else:
                value = km / 1.609344
                unit = UnitOfLength.MILES
        elif field in record.measurement_units:
            value = float(record.attributes[field])
            unit = record.measurement_units[field]
        else:
            continue
        when = updated(record)
        if oldest is None or (when is not None and when < oldest):
            oldest = when
        count += 1
        if best is None or (value > best if maximum else value < best):
            best, winner = value, record

    if field == "count":
        best = count if feed.is_available and (count or not feed.matches) else None
        winner = None
    if best is not None and unit:
        best, unit = display_measurement(best, unit, metric=trip.metric)
    return {
        "value": best,
        "unit": unit,
        "eligible": count,
        "coverage": "unavailable"
        if not feed.is_available
        else ("none" if not count else "all" if count == len(feed.matches) else "partial"),
        "excluded": len(feed.matches) - count if feed.is_available else None,
        "updated_at": _stamp(updated(winner)) if winner else _stamp(oldest),
        "oldest_update": _stamp(oldest),
        "record_id": winner.identifier if winner else None,
        "station": short(winner.title) if winner and source != "snowplows" else None,
        "source": source,
        "max_age_minutes": trip.options.get("freshness_minutes", {}).get(source, FRESHNESS[source]),
    }


def winter(trip: Trip, now: datetime) -> Details:
    """Keep a missing reading or location distinct from a valid zero."""
    result: Details = {}
    if "weatherstations" in trip.feeds:
        result["lowest_surface"] = low = _reading(trip, "weatherstations", "surface_temp", now)
        result["highest_gust"] = _reading(trip, "weatherstations", "wind_speed_gust", now, maximum=True)
        result["pavement_freezing"] = {
            **low,
            "value": low["value"] <= (0 if trip.metric else 32) if low["value"] is not None else None,
            "unit": None,
        }
    if "mountainpasses" in trip.feeds:
        result["lowest_visibility"] = _reading(trip, "mountainpasses", "visibility", now)
        result["highest_pass_gust"] = _reading(trip, "mountainpasses", "wind_gust", now, maximum=True)
    if "snowplows" in trip.feeds:
        # Use the same reference that selected the fixes. A plow feed can
        # follow a different corridor or center from the rest of the trip.
        if rule := trip.scope.rules.get("snowplows"):
            trip = replace(trip, scope=rule.coverage)
        result["recent_plows"] = _reading(trip, "snowplows", "count", now)
        result["nearest_plow"] = _reading(trip, "snowplows", "distance", now)
        result["nearest_plow"]["reference"] = "corridor" if trip.scope.mode == "corridor" else "center"
    return result


def forecast(feed: ScopeFeed, limit: int, record_id: str | None = None) -> Details:
    """Return the supplied relative periods, preserving order and unknown timeframes."""
    segments: list[Details] = []
    omitted = 0
    room = min(limit, _MAX_PERIODS)
    for record in feed.matches if feed.is_available else ():
        if record_id is not None and record.identifier != record_id:
            continue
        if len(segments) >= _MAX_SEGMENTS or not room:
            omitted += 1
            continue
        raw = record.attributes.get("forecast_info") or ()
        periods = [
            {k: short(period.get(k)) for k in ("timeframe", "condition", "condition_reason")}
            for period in raw[:room]
        ]
        # Use zero-based positions so the caller can show the original wording.
        # These are ordered labels, never extrapolated absolute timestamps.
        adverse = next(
            (
                i
                for i, period in enumerate(periods)
                if (period["condition"] or "").casefold() in {"yellow", "red"}
            ),
            None,
        )
        room -= len(periods)
        segments.append(
            {
                "id": record.identifier,
                "roadway": short(record.roadway),
                "updated_at": _stamp(updated(record)),
                "periods": periods,
                "first_yellow_or_red": adverse,
                "omitted_periods": len(raw) - len(periods),
            }
        )
    return {"is_available": feed.is_available, "segments": segments, "omitted_segments": omitted}


def _text(sources: Details, readings: Details, language: str) -> str:
    """Render a concise, factual voice response without provider prose or identifiers."""
    es = language == "es"
    sentences = []
    unavailable = sum(source["status"] != "complete" for source in sources.values())
    if unavailable:
        sentences.append(
            f"Fuentes sin datos completos: {unavailable}." if es else f"Incomplete feeds: {unavailable}."
        )
    if counts := sources.get("events", {}).get("full_closures"):
        if es:
            sentences.append(
                f"Cierres totales reportados: {counts['total']}. En el horario publicado: {counts['within_published_window']}. Programados: {counts['scheduled']}."
            )
        else:
            sentences.append(
                f"Reported full closures: {counts['total']}. Within the posted window: {counts['within_published_window']}. Scheduled: {counts['scheduled']}."
            )
        if counts["unknown_flags"]:
            sentences.append("Hay informes sin confirmar." if es else "Some closure flags are unknown.")
    if sources.get("alerts", {}).get("high_importance") is True:
        sentences.append("Hay un aviso importante." if es else "A high-importance alert was reported.")
    for name, title in (
        (
            "lowest_surface",
            "Temperatura mínima del pavimento" if es else "Lowest recent pavement temperature",
        ),
        ("highest_gust", "Ráfaga máxima" if es else "Highest recent gust"),
        ("lowest_visibility", "Visibilidad mínima" if es else "Lowest recent visibility"),
    ):
        item = readings.get(name)
        if item and item["value"] is not None:
            sentences.append(f"{title}: {item['value']:.1f} {item['unit']}.")
    if not sentences:
        sentences.append("Consulta los informes del trayecto." if es else "Check individual trip reports.")
    return " ".join(sentences)


def trip_summary(trip: Trip, now: datetime, departure: datetime, language: str) -> Details:
    """Evaluate published windows at departure and observational age at the actual request time."""
    sources: Details = {}
    for source, feed in trip.feeds.items():
        payload: Details = {
            "status": "complete"
            if feed.is_available
            else ("incomplete" if feed.snapshot.rejected_rows else "unavailable"),
            "last_success": _stamp(feed.snapshot.last_success),
            "matching_records": len(feed.matches) if feed.is_available else None,
        }
        if feed.is_available:
            if source == "events":
                payload["full_closures"] = closures(feed.matches, departure, schedule=feed.schedule)
                payload["event_types"] = dict(
                    Counter(
                        kind
                        if (kind := record.attributes.get("event_type"))
                        in ("roadwork", "closures", "accidentsAndIncidents")
                        else "other"
                        for record in feed.matches
                    )
                )
            elif source == "alerts":
                payload["high_importance"] = get_aggregate_flag(feed.matches, "high_importance")
            elif source == "mountainpasses":
                payload["passes"] = [
                    {
                        "id": item.identifier,
                        "updated_at": _stamp(updated(item)),
                        "recent": is_recent(item, now, trip.options),
                        **{
                            key: short(item.attributes.get(key), 60)
                            for key in (
                                "name",
                                "surface_status",
                                "precipitation",
                                "snowfall_rate",
                                "forecasts",
                            )
                        },
                    }
                    for item in feed.matches[:8]
                ]
                payload["omitted_passes"] = max(0, len(feed.matches) - 8)
        sources[source] = payload
    readings = winter(trip, now)
    return {
        "schema_version": 1,
        "generated_at": now.isoformat(),
        "evaluated_at": departure.isoformat(),
        "sources": sources,
        "winter": readings,
        "summary": _text(sources, readings, language),
    }


def compare_trips(trips: Mapping[str, Trip], now: datetime, departure: datetime, language: str) -> Details:
    """Count distinct events shared by at least two trips at the same evaluation instant."""
    # A missing source can turn a shared incident into an apparent route-specific
    # one. Withhold both comparisons until every participating source is complete.
    shared = None
    unique = None
    if all("events" in trip.feeds and trip.feeds["events"].is_available for trip in trips.values()):
        counts = Counter(r.identifier for trip in trips.values() for r in trip.feeds["events"].matches)
        shared = sum(n > 1 for n in counts.values())
        unique = {
            key: sum(counts[r.identifier] == 1 for r in trip.feeds["events"].matches)
            for key, trip in trips.items()
        }
    return {
        "trips": {key: trip_summary(trip, now, departure, language) for key, trip in trips.items()},
        "shared_events": shared,
        "unique_events": unique,
    }
