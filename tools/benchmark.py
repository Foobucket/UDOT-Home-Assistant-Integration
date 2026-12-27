# Copyright 2026 - Foobucket
"""Repeatable, network-free traffic workloads. Run with python -m tools.benchmark."""

import argparse
import asyncio
import gc
import json
import os
import platform
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter, process_time

import psutil

if location := os.environ.get("UDOT_BENCH_ROOT"):
    sys.path.insert(0, str(Path(location).resolve()))

from custom_components.udot_utah import coordinator, gateway, records, scope

VERSION = json.loads(Path(scope.__file__).with_name("manifest.json").read_text(encoding="utf-8"))["version"]
if VERSION.startswith("2."):
    from custom_components.udot_utah import changes, studio, summaries

HAS_PLANNER = Path(scope.__file__).with_name("planner.py").is_file()
if HAS_PLANNER:
    from custom_components.udot_utah import planner


def times(samples):
    """Summarize wall time in milliseconds without treating a mean as a percentile."""
    ordered = sorted(samples)
    return {
        "n": len(ordered),
        **{
            f"p{p}": round(ordered[min(len(ordered) - 1, len(ordered) * p // 100)] * 1000, 3)
            for p in (50, 95, 99, 100)
        },
        "sd": round(statistics.pstdev(ordered) * 1000, 3),
    }


async def measure(func, runs):
    """Collect samples outside the event loop, including thread handoff."""
    results = []
    await asyncio.to_thread(func)
    for _ in range(runs):
        start = perf_counter()
        await asyncio.to_thread(func)
        results.append(perf_counter() - start)
    return times(results)


async def scenario(size, check=False):
    """Use a repeatable route with events on and off its centerline."""
    now = datetime.now(UTC)
    start = int(now.timestamp())
    payload = [
        {
            "ID": i,
            "Description": "Shoulder work",
            "Latitude": 40.7 + (i % 100) * 0.001,
            "Longitude": -111.9 + ((i % 7) - 3) * 0.003,
            "RoadwayName": "I-15",
            "IsFullClosure": i % 13 == 0,
            "TrafficRestrictions": [
                {
                    "StartDate": start + delay + (i % 60) * 60,
                    "EndDate": start + delay + (i % 60 + 30) * 60,
                    "Description": "Overnight paving",
                }
                for delay in (-1200, 3600, 86400)
            ],
        }
        for i in range(size)
    ]
    normalized = records.normalize_records("events", payload)
    assert len(normalized) == size
    snapshots = {"events": gateway.FeedSnapshot(normalized, True, now)}
    settings = {
        "mode": "corridor",
        "corridor": {"type": "LineString", "coordinates": [[-111.9, 40.7 + i / 2000] for i in range(201)]},
        "buffer_mi": 0.5,
        "sources": ["events"],
        "record_limit": 10,
    }
    selection = scope.Scope.create(settings)

    def project():
        return coordinator._project(selection, snapshots, {})

    view = project()
    if check:
        # Never accept a fast empty result or repeated projection of an unchanged feed.
        if len(view["events"].matches) != size:
            raise SystemExit("Synthetic corridor dropped an in-range event.")
        if coordinator._project(selection, snapshots, view)["events"] is not view["events"]:
            raise SystemExit("Unchanged feed was projected again.")
    runs = 50 if size <= 100 else 25
    lag = []
    collections = []
    collecting = 0.0

    def trace_gc(phase, info):
        nonlocal collecting
        if phase == "start":
            collecting = perf_counter()
        else:
            collections.append((info["generation"], perf_counter() - collecting))

    async def heartbeat():
        while True:
            start = perf_counter()
            await asyncio.sleep(0.005)
            lag.append(max(0, perf_counter() - start - 0.005))

    pulse = asyncio.create_task(heartbeat())
    await asyncio.sleep(0.5)
    report = {"size": size, "matches": len(view["events"].matches), "control": times(lag)}
    lag.clear()
    gc.callbacks.append(trace_gc)
    try:
        report["normalize"] = await measure(lambda: records.normalize_records("events", payload), runs)
        report["projection"] = await measure(project, runs)
        report["reuse"] = await measure(lambda: coordinator._project(selection, snapshots, view), runs)
        for count in (1, 5) if check else (1, 5, 20):

            def batch(n=count):
                return [project() for _ in range(n)]

            lag.clear()
            collections.clear()
            report[f"scopes_{count}"] = await measure(batch, 10)
            report[f"gc_peak_{count}_ms"] = {
                str(level): round(
                    max((duration for gen, duration in collections if gen == level), default=0) * 1000, 3
                )
                for level in range(3)
            }
            if count == 5:
                if not lag:
                    await asyncio.sleep(0.01)
                report["lag_5"] = times(lag)
        if VERSION.startswith("2."):
            trip = summaries.Trip(view, selection, settings, False)
            report["trip"] = await measure(lambda: summaries.trip_summary(trip, now, now, "en"), runs)
            report["preview"] = await measure(lambda: studio.preview(settings, snapshots), runs)
            state, _ = changes._evaluate(trip, changes._State(), now)
            report["windows"] = len(view["events"].windows)
            report["idle_changes"] = await measure(lambda: changes._evaluate(trip, state, now), runs)
            if HAS_PLANNER:
                trips = {str(i): trip for i in range(4)}

                def compare():
                    return planner.plan_trips(trips, now, now, "en", 35, (0, 15, 30))

                report["compare_4x3"] = await measure(compare, runs)
                result = await asyncio.to_thread(compare)
                assert len(result["trips"]) == 4
                assert all(len(t["plan"]["choices"]) == 3 for t in result["trips"].values())
                assert result["shared_events"] == size
    finally:
        gc.callbacks.remove(trace_gc)
        pulse.cancel()
        await asyncio.gather(pulse, return_exceptions=True)
    return report


def enforce(scenarios):
    """Gate repeatable request budgets and flag scheduling jitter for investigation."""
    for result in scenarios:
        size = result["size"]
        for operation, limit in (("trip", 250), ("preview", 500)):
            elapsed = result[operation]["p95"]
            if elapsed >= limit:
                raise SystemExit(f"{size} records: {operation} p95 was {elapsed} ms (budget {limit} ms).")
        lag = result["lag_5"]
        if lag["p95"] >= 20 or lag["p100"] >= 100:
            print(f"::warning::Check five-scope scheduling delay for {size} records against idle delay.")
        if result.get("compare_4x3", {}).get("p95", 0) >= 500:
            print(f"::warning::Review four-trip comparison performance for {size} scheduled reports.")


async def main(check=False):
    """Report both workloads before evaluating the release budgets."""
    cpu = process_time()
    result = {
        "version": VERSION,
        "os": platform.system(),
        "python": platform.python_version(),
        "scenarios": [await scenario(size, check) for size in (50, 2000)],
    }
    result.update(
        cpu_seconds=round(process_time() - cpu, 2),
        resident_mib=round(psutil.Process().memory_info().rss / 1024**2, 2),
    )
    print(json.dumps(result, indent=2))
    if check:
        enforce(result["scenarios"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check current release performance budgets")
    asyncio.run(main(parser.parse_args().check))
