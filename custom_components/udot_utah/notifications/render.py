# Copyright 2026 - Foobucket
"""Render safe plain text from verified traffic facts in either supported language."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from ..definitions import FEEDS
from ..records import TrafficRecord
from ..reports import (
    get_public_value,
    get_report_instant,
    get_report_windows,
    get_source_flag,
    public_readings,
)
from .policy import PERSISTENT, Fact, Profile

_TITLES = {
    "closure_reported": ("Full closure reported", "Cierre total reportado"),
    "closure_escalated": ("Now flagged as a full closure", "Ahora se indica un cierre total"),
    "closure_updated": ("Full closure updated", "Cierre total actualizado"),
    "closure_withdrawn": ("Full closure flag withdrawn", "Se retiró el indicador de cierre total"),
    "priority_raised": ("Alert priority increased", "Aumentó la prioridad del aviso"),
    "priority_lowered": ("Alert priority decreased", "Bajó la prioridad del aviso"),
    "removed": ("Report removed by UDOT", "UDOT retiró el aviso"),
    "left_scope": ("Report left this route", "El aviso ya no corresponde a la ruta"),
    "schedule_changed": ("Posted schedule changed", "Cambió el horario anunciado"),
    "window_started": ("Published window started", "Comenzó el periodo anunciado"),
    "window_ended": ("Published window ended", "Terminó el periodo anunciado"),
    "starting_soon": ("Scheduled work or alert approaching", "Se acerca un aviso o trabajo programado"),
    "stale": ("Reading is out of date", "El dato está desactualizado"),
    "feed_failed": ("Traffic data unavailable", "Datos de tráfico no disponibles"),
    "feed_recovered": ("Traffic data restored", "Datos de tráfico restablecidos"),
    "overflow": ("More changes than can be listed", "Hay más cambios de los que se pueden mostrar"),
    "digest": ("Trip summary", "Resumen del viaje"),
    "alert": ("Public alert", "Aviso público"),
    "sign": ("Sign message changed", "Cambió el mensaje del panel"),
    "weather": ("Weather threshold reached", "Se alcanzó el umbral meteorológico"),
    "forecast": ("Road forecast changed", "Cambió el pronóstico vial"),
    "plow": ("Plow position reported", "Se informó la posición del quitanieves"),
    "change": ("Road report changed", "Cambió el informe vial"),
}
_PHASES = {
    "scheduled": ("Scheduled", "Programado"),
    "within_published_window": ("Within the posted window", "Dentro del periodo anunciado"),
    "past_published_window": ("Posted window has passed", "El periodo anunciado terminó"),
}
_TEXT = re.compile(
    r"(?i)\b(?:[a-z][a-z0-9+.-]*://|www\.)\S+|\S*[?&]\S*=\S*|[<>{}*\x00-\x1f\u202a-\u202e\u2066-\u2069]"
)


def _plain(value: Any) -> str:
    """Never send markup, query parameters, controls or dynamic action URIs."""
    return " ".join(_TEXT.sub(" ", get_public_value(str(value or ""))).split())[:72]


type ScopeRows = list[tuple[str, tuple[TrafficRecord, ...] | None]]


def ordered_changes(changes: tuple[Fact, ...]) -> list[Fact]:
    """Keep the panel and notification in the same priority order across grouped trips."""
    distinct = {(f.source, f.kind, f.record.identifier if f.record else "", f.window): f for f in changes}
    return sorted(distinct.values(), key=lambda f: (not f.priority, f.kind != "schedule_changed"))


def digest_text(
    profile: Profile,
    rows: ScopeRows,
    count: int,
    overflow: bool,
    changes: tuple[Fact, ...] = (),
    ages: tuple[int | None, ...] = (),
    now: datetime | None = None,
) -> str:
    """Count only explicit closures. A partial feed or unknown flag cannot signal an all-clear."""
    es = profile.language == "es"
    ordered = ordered_changes(changes)
    if changes:
        count = len(ordered)
    lines = [f"{count} cambios" if es else f"{count} changes"]
    if count == 1:
        lines[0] = "1 cambio" if es else "1 change"
    elif not count and not overflow:
        lines[0] = "Sin cambios pendientes" if es else "No pending changes"
    if overflow:
        lines[0] += " +"
    for fact in ordered[:3]:
        headline = _TITLES.get(fact.kind, _TITLES.get(fact.category, _TITLES["change"]))[es]
        road = _plain(fact.record.roadway) if fact.record and "road" in profile.fields else ""
        warning = " · Tras una interrupción" if es else " · After a data gap"
        if fact.kind == "closure_withdrawn" or (
            fact.kind in {"removed", "left_scope", "window_ended"} and fact.is_closed
        ):
            headline += " · No confirma la reapertura" if es else " · Reopening unconfirmed"
        timing = _interval(fact, now) if now and "window" in profile.fields else ""
        lines.append(" · ".join(filter(None, (headline, road, timing))) + (warning if fact.after_gap else ""))
    if (extra := len(ordered) - 3) > 0:
        lines.append(f"+{extra} · Ver en Home Assistant" if es else f"+{extra} · Review in Home Assistant")
    for index, (label, records) in enumerate(rows[:6], start=1):
        prefix = _plain(label) if profile.trip_names else ""
        prefix = prefix or (f"Viaje {index}" if es else f"Trip {index}")
        if records is None:
            lines.append(f"{prefix} · " + ("sin datos" if es else "unavailable"))
            continue
        flags = [get_source_flag(r.attributes.get("is_full_closure")) for r in records]
        closed = flags.count(True)
        counts = (
            f"Eventos {len(records)} · Cierres reportados {closed}"
            if es
            else f"Events {len(records)} · Reported closures {closed}"
        )
        if None in flags:
            counts += " · Sin confirmar" if es else " · Some flags unknown"
        if ages:
            age = ages[index - 1]
            if age is None:
                counts += " · Antigüedad desconocida" if es else " · Age unknown"
            else:
                counts += f" · Hace {age // 60} min" if es else f" · {age // 60} min old"
                if age > FEEDS["events"].interval:
                    counts += " · Datos retrasados" if es else " · Feed late"
        lines.append(f"{prefix} · {counts}")
    if len(rows) > 6:
        lines.append(f"+{len(rows) - 6} " + ("viajes" if es else "trips"))
    return "\n".join(lines)


def _interval(fact: Fact, now: datetime) -> str:
    """Show only the interval that generated a boundary notice, including after a hold."""
    selected = fact.window
    if not selected and fact.record:
        windows = get_report_windows(fact.record)
        if fact.kind == "window_ended":
            candidate = max((w for w in windows if w.end <= now), key=lambda w: w.end, default=None)
        else:
            candidate = next((w for w in windows if w.end > now), None)
        if candidate:
            selected = candidate.start, candidate.end
    if not selected:
        return ""
    start, end = (instant.astimezone(now.tzinfo) for instant in selected)
    return f"{start:%Y-%m-%d %H:%M %Z} – {end:%Y-%m-%d %H:%M %Z}"


def _details(profile: Profile, fact: Fact, now: datetime, metric: bool) -> str:
    """Keep qualifiers even when longer details do not fit on the device."""
    rec = fact.record
    if rec is None:
        return fact.source
    es = profile.language == "es"
    parts = []
    if fact.kind == "closure_withdrawn" or (
        fact.kind in {"removed", "left_scope", "window_ended"} and fact.is_closed
    ):
        parts.append("No confirma la reapertura" if es else "Reopening unconfirmed")
    elif fact.is_closed:
        parts.append(_PHASES.get(fact.phase, ("Timing uncertain", "Horario incierto"))[es])
    if fact.after_gap:
        parts.append("Tras una interrupción" if es else "After a data gap")
    if "road" in profile.fields:
        parts.append(_plain(rec.roadway))
    if "direction" in profile.fields:
        parts.append(_plain(rec.direction))
    if profile.style in {"rich", "voice"}:
        if "window" in profile.fields:
            parts.append(_interval(fact, now))
        if "lanes" in profile.fields:
            parts.append(_plain(rec.attributes.get("lanes_affected")))
        if "forecast_reason" in profile.fields and fact.category == "forecast":
            for period in rec.attributes.get("forecast_info") or ():
                if isinstance(period, Mapping) and period.get("condition_reason"):
                    parts.append(_plain(period["condition_reason"]))
                    break
        if "location" in profile.fields:
            parts.append(_plain(rec.attributes.get("location")))
        if "impact" in profile.fields:
            if fact.category == "weather":
                readings, units = public_readings(rec, metric=metric)
                for key, names in (
                    ("surface_temp", ("Pavement", "Pavimento")),
                    ("wind_speed_gust", ("Gust", "Ráfaga")),
                    ("wind_gust", ("Gust", "Ráfaga")),
                    ("visibility", ("Visibility", "Visibilidad")),
                ):
                    if key in units and readings.get(key) is not None:
                        parts.append(f"{names[es]} {readings[key]:.1f} {units[key]}")
            else:
                parts.append(_plain(rec.attributes.get("lanes_affected") or rec.title))
        if (
            "age" in profile.fields
            and (stamp := get_report_instant(rec.attributes.get("last_updated")))
            and stamp <= now
        ):
            age = int((now - stamp).total_seconds() / 60)
            parts.append(f"Hace {age} min" if es else f"Updated {age} min ago")
    return " · ".join(dict.fromkeys(filter(None, parts)))[:480] or "UDOT"


def render(
    profile: Profile, fact: Fact, now: datetime, metric: bool = False, count: int = 1
) -> dict[str, str]:
    """Build messages locally. Private profiles never compute sensitive details."""
    es = profile.language == "es"
    prompt = "Abre Home Assistant para ver los detalles." if es else "Open Home Assistant to review."
    if profile.style == "private" or profile.destination == PERSISTENT:
        return {"title": "Actualización de tráfico" if es else "Traffic update", "message": prompt}
    title = _TITLES.get(fact.kind, _TITLES.get(fact.category, _TITLES["change"]))[es]
    if alias := _plain(profile.alias):
        title = f"{alias} · {title}"
    message = _details(profile, fact, now, metric)
    if count > 1:
        message += f" · {count} " + ("cambios en total" if es else "changes in total")
    if profile.style == "voice":
        message = f"{title}. {message.replace(' · ', '. ')}."
    return {"title": title, "message": message}


def sample(scenario: str, now: datetime | None = None) -> Fact:
    """Test delivery and previews use only invented reports."""
    if scenario in {"lost", "recovered"}:
        return Fact("", "events", None, "feed_failed" if scenario == "lost" else "feed_recovered")
    road = "I-80" if scenario == "second" else "I-15"
    record = TrafficRecord(
        "events",
        "example-2" if scenario == "second" else "example",
        "UDOT",
        None,
        None,
        road,
        "NB",
        (),
        {
            "is_full_closure": True,
            "location": "Exit 282" if road == "I-15" else "Exit 122",
            "lanes_affected": "All lanes",
        },
    )
    sources = {
        "weather": "weatherstations",
        "stale": "weatherstations",
        "plow": "snowplows",
        "forecast": "forecast",
        "sign": "messagesigns",
        "alert": "alerts",
        "priority": "alerts",
    }
    kind = {
        "edited": "updated",
        "removed": "removed",
        "schedule": "schedule_changed",
        "start": "window_started",
        "end": "window_ended",
        "soon": "starting_soon",
        "stale": "stale",
        "priority": "priority_raised",
    }.get(scenario, "updated" if scenario in sources else "closure_reported")
    source = sources.get(scenario, "events")
    values: dict[str, Any] = dict(record.attributes)
    units = {}
    interval = None
    phase = "scheduled"
    if source != "events" or scenario == "edited":
        values = {}
    if scenario in {"weather", "stale"}:
        values["surface_temp"] = 29
        units = {"surface_temp": "°F"}
    if scenario == "forecast":
        values["forecast_info"] = [{"condition_reason": "Snow"}]
    if now:
        values["last_updated"] = (now - timedelta(minutes=1 if scenario != "stale" else 1440)).timestamp()
        if scenario in {"start", "end", "soon", "schedule"}:
            start = now + timedelta(minutes={"start": 0, "end": -60}.get(scenario, 30))
            stop = start + timedelta(hours=1)
            values.update(start_date=start.timestamp(), end_date=stop.timestamp())
            interval = (start, stop)
            phase = {"start": "within_published_window", "end": "past_published_window"}.get(scenario, phase)
    return Fact(
        "",
        source,
        replace(record, source=source, attributes=values, measurement_units=units),
        kind,
        phase,
        window=interval,
    )
