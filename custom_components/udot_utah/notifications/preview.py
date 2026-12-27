# Copyright 2026 - Foobucket
"""Inspect a synthetic incident using the live decision path without reserving it."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from .engine import Delivery, _crossed, next_times
from .policy import Fact, Profile
from .render import render, sample
from .timing import local_time, next_departure, wall_time


def _schedule(p: Profile, now: datetime, reason: str, priority: bool) -> dict[str, Any]:
    """Compute only clock constraints. Presence and destination state are not forecasts."""
    drive = next_departure(p, now)
    result: dict[str, Any] = {
        "next_times": next_times(p, now),
        "next_departure": drive.timestamp() if drive else None,
    }
    if reason in {"digest", "quiet_hold"}:
        due = not p.digest or (priority and p.escalation == "immediate")
        local = local_time(p, now)
        for minute in range(1, 1441):
            moment = now.replace(second=0, microsecond=0) + timedelta(minutes=minute)
            prior, local = local, local_time(p, moment)
            due = due or (p.digest_on(local) and _crossed(p.digest, prior, local))
            if not due or p.permitted(local) == "quiet_hold":
                continue
            if p.permitted(local) == "eligible" and moment < now + timedelta(days=1):
                result["until"] = moment.timestamp()
            else:
                result["reason"] = "expired"
            break
        else:
            result["reason"] = "expired"
    return result


async def preview(engine: Delivery, p: Profile, msg: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Keep examples private to this request. A test send is a separate operation."""
    chosen = msg.get("scope") or p.scopes[0]
    if chosen not in p.scopes:
        raise ValueError("Invalid sample trip")
    at = wall_time(p, msg["when"]) if msg.get("when") else now
    example = replace(sample(msg.get("scenario", "first"), at), scope=chosen)
    metric = engine.entries[chosen].runtime_data.uses_metric
    local = local_time(p, at)
    if msg["op"] == "test":
        return render(replace(p, alias=""), example, local, metric)
    blocked = p.excluded_by(example)
    hypothetical = replace(p, enabled=True)
    if at != now:
        hypothetical = replace(hypothetical, presence="", helper="")
    reason = engine.evaluate(hypothetical, example, at) if not blocked else "filtered"
    if at != now and (p.presence or p.helper) and reason in {"eligible", "digest", "queued"}:
        reason = "unknown_condition"
    if p.consecutive_weather and not blocked and example.category == "weather" and example.kind != "stale":
        reason = "awaiting_weather"
    result: dict[str, Any] = {
        **render(p, example, local, metric),
        "reason": reason,
        "filter": blocked,
        "hypothetical": not p.enabled,
        "future": at != now,
        "views": _views(p, example, local, metric),
    }
    result.update(await engine.hass.async_add_executor_job(_schedule, p, at, reason, example.priority))
    if result.get("until") and example.window and example.kind in {"starting_soon", "window_started"}:
        end = example.window[0 if example.kind == "starting_soon" else 1]
        if result["until"] >= end.timestamp():
            result["reason"] = "expired"
    if (
        result.get("until")
        and example.record
        and example.category in {"weather", "plow"}
        and example.kind != "stale"
    ):
        from ..summaries import is_recent

        later = datetime.fromtimestamp(result["until"], at.tzinfo)
        if not is_recent(example.record, later, engine.entries[chosen].options):
            result["reason"] = "expired"
    return result


def _views(p: Profile, example: Fact, now: datetime, metric: bool) -> dict[str, dict[str, str]]:
    """Never expand a private destination into detailed wording."""
    return {
        style: render(replace(p, style=style), example, now, metric)
        for style in (("private",) if p.style == "private" else ("short", "rich", "voice"))
    }
