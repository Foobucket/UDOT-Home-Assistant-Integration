# Copyright 2026 - Foobucket
"""Pure notification policy. No network, Home Assistant services or system clock."""

from __future__ import annotations

import re
from dataclasses import dataclass, fields
from datetime import datetime
from functools import cache
from hashlib import sha256
from math import isfinite
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..records import TrafficRecord, read_number
from ..reports import get_source_flag

TRIGGERS = (
    "closure",
    "change",
    "removed",
    "scheduled",
    "window",
    "expired",
    "alert",
    "weather",
    "forecast",
    "plow",
    "health",
    "sign",
)
KINDS = (
    "added",
    "updated",
    "removed",
    "left_scope",
    "closure_reported",
    "closure_escalated",
    "closure_updated",
    "closure_withdrawn",
    "schedule_changed",
    "window_started",
    "window_ended",
    "starting_soon",
    "priority_raised",
    "priority_lowered",
    "stale",
    "feed_failed",
    "feed_recovered",
)
FIELDS = ("road", "direction", "location", "window", "age", "impact")
OPTIONAL_FIELDS = ("lanes", "forecast_reason")
PERSISTENT = "persistent_notification.create"
_DAY = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d", re.ASCII)
_ID = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
_DEFAULT = "00:00"


@cache
def schedule_zone(name: str) -> ZoneInfo:
    """Keep the validated zone in memory so later clock ticks cannot reopen files."""
    return ZoneInfo(name)


def _require(valid: bool) -> None:
    """A rejected draft must never echo user data back into a WebSocket error."""
    if not valid:
        raise ValueError("Invalid notification setting")


@dataclass(frozen=True, slots=True)
class Profile:
    """A delivery rule belongs to a local administrator and one destination."""

    name: str
    scopes: tuple[str, ...]
    owner: str
    id: str
    revision: int
    destination: str = PERSISTENT
    language: str = "en"
    style: str = "private"
    alias: str = ""
    enabled: bool = False
    triggers: tuple[str, ...] = ("closure",)
    kinds: tuple[str, ...] = ()
    only_changes: bool = False
    fields: tuple[str, ...] = FIELDS
    quiet_start: str = "22:00"
    quiet_end: str = "06:00"
    quiet_mode: str = "hold"
    start: str = _DEFAULT
    end: str = _DEFAULT
    days: tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6)
    helper: str = ""
    timezone: str = ""
    roads: str = ""
    direction: str = ""
    severity: str = ""
    group: bool = True
    burst: int = 3
    cooldown: int = 15
    digest: str = ""
    lead: int = 30
    temperature: float = 32
    gust: float = 45
    visibility: float = 1
    # Optional 2.1 settings retain the original behavior when loading older profiles.
    recover: bool = False
    trip_names: bool = False
    digest_day: int = 7
    departure: str = ""
    departure_lead: int = 15
    escalation: str = "normal"
    presence: str = ""
    presence_mode: str = "home"
    mobile_buttons: str = "review"
    consecutive_weather: bool = False

    def __post_init__(self) -> None:
        """Validate stored and newly submitted policies against the same limits."""
        for field in fields(self):
            value = getattr(self, field.name)
            if field.name in {"scopes", "triggers", "days", "fields", "kinds"}:
                _require(isinstance(value, (list, tuple)) and len(value) <= 32)
                _require(bool(value) or field.name == "kinds")
                if field.name == "days":
                    _require(all(type(n) is int and 0 <= n <= 6 for n in value))
                else:
                    _require(all(isinstance(s, str) and 0 < len(s) <= 128 for s in value))
                object.__setattr__(self, field.name, tuple(dict.fromkeys(value)))
            elif field.name in {
                "enabled",
                "group",
                "only_changes",
                "recover",
                "trip_names",
                "consecutive_weather",
            }:
                _require(type(value) is bool)
            elif field.name in {"temperature", "gust", "visibility"}:
                _require(type(value) in (int, float) and -1000 <= value <= 1000 and isfinite(value))
            elif field.name in {"cooldown", "lead", "burst", "revision", "digest_day", "departure_lead"}:
                _require(type(value) is int and 0 <= value <= 100000000)
            else:
                _require(isinstance(value, str) and len(value) <= 256 and value.isprintable())
        _require(bool(self.name.strip()) and len(self.name) <= 64 and len(self.alias) <= 64)
        _require(self.language in ("en", "es") and self.style in ("private", "short", "rich", "voice"))
        _require(set(self.triggers) <= set(TRIGGERS) and set(self.fields) <= set(FIELDS + OPTIONAL_FIELDS))
        _require(set(self.kinds) <= set(KINDS))
        _require(self.quiet_mode in ("hold", "suppress"))
        _require(1 <= self.burst <= 10 and self.cooldown <= 1440 and self.lead <= 1440)
        _require(self.gust >= 0 and self.visibility >= 0 and -160 <= self.temperature <= 200)
        _require(not self.helper or _ID.fullmatch(self.helper) is not None)
        _require(self.digest_day <= 7 and self.departure_lead <= 180)
        _require(self.escalation in {"normal", "immediate", "cooldown"})
        _require(self.mobile_buttons in {"review", "travel", "controls", "controls_route", "controls_camera"})
        _require(self.presence_mode in {"home", "away", "arrival", "departure"})
        _require(
            not self.presence
            or (
                self.presence.startswith(("person.", "device_tracker.", "binary_sensor.", "input_boolean."))
                and _ID.fullmatch(self.presence) is not None
            )
        )
        _require(
            self.destination == PERSISTENT
            or (
                self.destination.startswith(("notify.", "script.udot_"))
                and bool(_ID.fullmatch(self.destination))
            )
        )
        for clock in (
            self.start,
            self.end,
            self.quiet_start,
            self.quiet_end,
            self.digest or _DEFAULT,
            self.departure or _DEFAULT,
        ):
            _require(bool(_DAY.fullmatch(clock)))
        if self.timezone:
            try:
                schedule_zone(self.timezone)
            except ZoneInfoNotFoundError:
                raise ValueError("Invalid time zone") from None

    @property
    def reminder_time(self) -> str:
        """Use wall time for the reminder, including when lead time crosses midnight."""
        if not self.departure:
            return ""
        hour, minute = map(int, self.departure.split(":"))
        hour, minute = divmod((hour * 60 + minute - self.departure_lead) % 1440, 60)
        return f"{hour:02}:{minute:02}"

    def digest_on(self, now: datetime) -> bool:
        """A daily digest uses all allowed days. Weekly schedules pick one of those days."""
        return self.digest_day in (7, now.weekday())

    def permitted(self, now: datetime, *, departure: bool = False) -> str:
        """Apply quiet hours at send time, and trip reminders to the day of departure."""
        current = now.strftime("%H:%M")
        overnight = self.start > self.end and current < self.end
        next_day = departure and self.departure < self.reminder_time <= current
        day = now.weekday() + next_day if departure else now.weekday() - overnight
        if day % 7 not in self.days or (
            self.start != self.end and not _inside(current, self.start, self.end)
        ):
            return "outside_schedule"
        if _inside(current, self.quiet_start, self.quiet_end):
            return "quiet_" + self.quiet_mode
        return "eligible"

    def matches(self, fact: Fact) -> bool:
        """Local criteria can narrow a scope but can never expand one."""
        return not self.excluded_by(fact)

    def excluded_by(self, fact: Fact) -> str:
        """Return the precise filter for a dry run, using the delivery criteria."""
        if fact.scope not in self.scopes:
            return "scope"
        if fact.kind == "overflow":
            return ""
        if fact.category not in self.triggers:
            return "triggers"
        if self.kinds and fact.kind not in self.kinds:
            return "kinds"
        record = fact.record
        if record is None:
            return ""
        if self.roads and not _matches(self.roads, record.roadway):
            return "roads"
        if self.severity and not _matches(self.severity, record.attributes.get("severity") or "unknown"):
            return "severity"
        if (
            self.direction
            and self.direction.casefold() != "all"
            and record.source in ("events", "messagesigns")
        ):
            if _bearing(record.direction or "") != _bearing(self.direction):
                return "direction"
        if fact.category == "weather" and fact.kind != "stale":
            values = record.attributes
            if not any(
                (reading := read_number(values.get(key))) is not None
                and record.measurement_units.get(key) == unit
                and (reading >= limit if high else reading <= limit)
                for key, unit, limit, high in (
                    ("surface_temp", "°F", self.temperature, False),
                    ("wind_speed_gust", "mph", self.gust, True),
                    ("wind_gust", "mph", self.gust, True),
                    ("visibility", "mi", self.visibility, False),
                )
            ):
                return "threshold"
        return ""


def _inside(current: str, start: str, end: str) -> bool:
    """Intervals are half-open, with equal times disabling the interval."""
    return start <= current < end if start <= end else current >= start or current < end


def _matches(options: str, value: Any) -> bool:
    """Filter whole provider labels. Never treat a user string as a regex."""
    return isinstance(value, str) and value.strip().casefold() in {
        item.strip().casefold() for item in options.split(",") if item.strip()
    }


def _bearing(text: str) -> str:
    """Accept common compass forms without matching unrelated free text."""
    label = text.strip().casefold()
    for name in ("north", "south", "east", "west"):
        if label in {name, name + "bound", name[0], name[0] + "b"}:
            return name
    return label


@dataclass(frozen=True, slots=True)
class Fact:
    """An in-memory event, never serialized into the delivery history."""

    scope: str
    source: str
    record: TrafficRecord | None
    kind: str
    phase: str = "unknown"
    after_gap: bool = False
    # A summary stays structured until authorization finishes and every fact is rechecked.
    changes: tuple[Fact, ...] = ()
    overflow: bool = False
    window: tuple[datetime, datetime] | None = None
    deadline: float = 0

    @property
    def category(self) -> str:
        """Notification categories are independent of Home Assistant event names."""
        if self.kind in {"feed_failed", "feed_recovered"}:
            return "health"
        if self.kind in {"removed", "left_scope", "closure_withdrawn"}:
            return "removed"
        if self.kind in {"window_started", "window_ended", "starting_soon", "schedule_changed"}:
            return {"window_started": "window", "window_ended": "expired"}.get(self.kind, "scheduled")
        if self.kind.startswith("closure_"):
            return "closure"
        return {
            "alerts": "alert",
            "weatherstations": "weather",
            "mountainpasses": "weather",
            "snowplows": "plow",
            "messagesigns": "sign",
            "forecast": "forecast",
        }.get(self.source, "change")

    def identity(self, profile: Profile) -> str:
        """Hash a structured identity so a snooze cannot cross profiles or incidents."""
        key = (
            profile.id,
            "" if profile.group else self.scope,
            self.source,
            self.record.identifier if self.record else self.kind,
        )
        # One report can have independent reminders for several posted intervals.
        material = (*key, self.window) if self.window else key
        return sha256(repr(material).encode()).hexdigest()[:32]

    def measurement(self) -> str:
        """Collapse observation heartbeats without persisting a station or plow position."""
        if self.record and self.category in {"weather", "plow"} and self.kind != "stale":
            values = self.record.attributes
            readings = tuple(
                values.get(k)
                for k in ("surface_temp", "wind_speed_gust", "wind_gust", "visibility", "surface_status")
            )
            position = self.record.latitude, self.record.longitude
            return sha256(repr((readings, position)).encode()).hexdigest()[:32]
        return ""

    @property
    def priority(self) -> bool:
        """Only a new escalation can bypass an ordinary edit cooldown."""
        return self.kind in {"closure_reported", "closure_escalated", "priority_raised"}

    @property
    def is_closed(self) -> bool:
        """Only a current explicit flag supports a closure claim."""
        return (
            self.record is not None and get_source_flag(self.record.attributes.get("is_full_closure")) is True
        )
