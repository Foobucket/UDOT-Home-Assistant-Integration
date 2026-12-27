# Copyright 2026 - Foobucket
"""Convert profile wall times to UTC before accounting for delays or expiry."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from homeassistant.util import dt as dt_util

from .policy import Profile, schedule_zone


def local_time(p: Profile, now: datetime) -> datetime:
    """Zones are preloaded when the profile is validated."""
    return now.astimezone(schedule_zone(p.timezone)) if p.timezone else dt_util.as_local(now)


def wall_time(p: Profile, when: str) -> datetime:
    """Accept an exact local minute. Do not silently normalize imaginary times."""
    value = datetime.fromisoformat(when)
    if not 1971 <= value.year <= 2100 or value.isoformat(timespec="minutes") != when:
        raise ValueError("Invalid date")
    zone = local_time(p, value.replace(tzinfo=UTC)).tzinfo
    instant = value.replace(tzinfo=zone).astimezone(UTC)
    if local_time(p, instant).replace(tzinfo=None) != value:
        raise ValueError("Nonexistent local time")
    return instant


def at_clock(local: datetime, day: date, clock: str) -> datetime:
    """Choose the first occurrence of a fold or first real minute after a clock gap."""
    target = datetime.combine(day, time.fromisoformat(clock), local.tzinfo)
    instant = target.astimezone(UTC)
    if instant.astimezone(local.tzinfo) != target:
        while (instant - timedelta(minutes=1)).astimezone(local.tzinfo) >= target:
            instant -= timedelta(minutes=1)
    return instant


def departure_at(p: Profile, local: datetime) -> datetime:
    """Resolve the intended departure, including a reminder on the previous day."""
    day = local.date() + timedelta(days=int(p.departure < p.reminder_time <= local.strftime("%H:%M")))
    return at_clock(local, day, p.departure)


def release_time(p: Profile, instant: datetime, *, departure: bool = False) -> datetime | None:
    """Return the first permitted minute, respecting holds but never extending a drive."""
    local = local_time(p, instant)
    result = instant
    if p.permitted(local, departure=departure) == "quiet_hold":
        end_day = local.date() + timedelta(days=int(local.strftime("%H:%M") >= p.quiet_end))
        result = at_clock(local, end_day, p.quiet_end)
    if p.permitted(local_time(p, result), departure=departure) != "eligible":
        return None
    if departure and p.departure_lead and result >= departure_at(p, local):
        return None
    return result


def next_departure(p: Profile, now: datetime, skip_until: float = 0) -> datetime | None:
    """Find an eligible upcoming drive within one week, before dynamic conditions."""
    if not p.departure:
        return None
    local = local_time(p, now)
    for n in range(8):
        day = local.date() + timedelta(days=n)
        if day.weekday() not in p.days:
            continue
        due = at_clock(local, day, p.departure)
        before = at_clock(local, day - timedelta(days=int(p.reminder_time > p.departure)), p.reminder_time)
        if due > now and due.timestamp() > skip_until and release_time(p, before, departure=True) is not None:
            return due
    return None
