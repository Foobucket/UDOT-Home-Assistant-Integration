# Copyright 2026 - Foobucket
"""Keep expiring fingerprints of unsent reports without writing the reports to disk."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256

from ..records import TrafficRecord
from .policy import Fact


def _ordered(value: object) -> object:
    """JSON objects have no significant order. Paths and forecast sequences do."""
    if isinstance(value, Mapping):
        return {key: _ordered(value[key]) for key in sorted(value)}
    if isinstance(value, tuple):
        return tuple(map(_ordered, value))
    return value


def _fingerprint(record: TrafficRecord) -> str:
    """Require the same report body after restart, ignoring transport heartbeats."""
    attributes = {
        key: value
        for key, value in record.attributes.items()
        if key not in {"last_updated", "last_update", "last_updated_time", "reported"}
    }
    material = (
        record.source,
        record.identifier,
        record.title,
        record.latitude,
        record.longitude,
        record.geometry,
        record.roadway,
        record.direction,
        _ordered(attributes),
        _ordered(record.measurement_units),
    )
    return sha256(repr(material).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Pending:
    """Match a held event to the next complete snapshot for the same profile revision."""

    scope: str
    source: str
    kind: str
    revision: int
    identifier: str
    fingerprint: str
    expires: float
    interval: tuple[float, float] | None = None

    @classmethod
    def capture(cls, f: Fact, revision: int, expires: float) -> Pending | None:
        """Only positive record matches can be independently verified after a restart."""
        if f.record is None or f.kind in {"removed", "left_scope", "stale", "window_ended"}:
            return None
        return cls(
            f.scope,
            f.source,
            f.kind,
            revision,
            sha256(f.record.identifier.encode()).hexdigest(),
            _fingerprint(f.record),
            expires,
            (f.window[0].timestamp(), f.window[1].timestamp()) if f.window else None,
        )


def match_pending(records: tuple[TrafficRecord, ...], waiting: dict[str, Pending]) -> dict[str, Fact]:
    """Scan a feed once in a worker. Hash the entire report only for known identifiers."""
    wanted = {row.identifier for row in waiting.values()}
    matches = {
        key: record for record in records if (key := sha256(record.identifier.encode()).hexdigest()) in wanted
    }
    return {
        key: Fact(
            row.scope,
            row.source,
            record,
            row.kind,
            after_gap=True,
            window=(
                datetime.fromtimestamp(row.interval[0], UTC),
                datetime.fromtimestamp(row.interval[1], UTC),
            )
            if row.interval
            else None,
        )
        for key, row in waiting.items()
        if (record := matches.get(row.identifier)) and _fingerprint(record) == row.fingerprint
    }
