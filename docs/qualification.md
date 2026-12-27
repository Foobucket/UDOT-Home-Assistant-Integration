<!-- Copyright 2026 - Foobucket -->

# Test a release candidate

[Development](development.md) · [Upgrade and restore](upgrading.md) · **Qualification** · [Release steps](releasing.md)

Use a disposable Home Assistant system and your own authorized account. Keep keys, screenshots of personal routes, notification recipients, coordinates and backups private. A candidate is for testing. Verify the version in the downloaded manifest before starting.

## What to test

The automated suite uses temporary Home Assistant data. It creates an encrypted Core backup, restores it into a new empty directory and compares the integration files, device and entity registries, notification store, config entries and a database test row. It also loads the earlier registry fixture and checks existing entity IDs. A system restore on a separate host is still useful for checking your own apps, hardware and network configuration. Keep the restored copy offline until you have disabled duplicate delivery.

| Scenario | Pass condition |
| --- | --- |
| Clean install | Install the candidate’s entire component folder, restart, and open the integration in Devices & services. Verify the panel, dashboard card and one saved trip. Restart again and check for duplicate resources. |
| Existing system | [Back up and upgrade](upgrading.md). Confirm saved names, disabled entities, selected units, keys, scripts and automations still work. No profile should begin sending messages after an upgrade. |
| Restore | Restore the complete pre-upgrade backup on the test host with the matching integration version. Confirm the previous scope still loads. Disable the panel and delivery independently on a second candidate install. |
| Live UDOT | Request each feed with an authorized key through setup. Compare the source health, fresh and stale timestamps, counts, a known road, one camera and published conditions with UDOT. Record only feed names, broad outcomes and times. Avoid copying live responses. |
| First use | Give five new users a working account and ask each to set up a local trip without coaching. At least four should finish in five minutes. All five should explain the difference between an unavailable feed and zero events. |
| Phone delivery | On a real iPhone and Android phone, check consent, private lock-screen text, links, signed-in identity, quiet hours, a digest, expiry and mute. Send only explicitly authorized test messages. Confirm that another account cannot modify a rule. |
| Accessibility | Try keyboard-only setup, a screen reader, a narrow viewport, reduced motion and both languages. Verify that the list can replace the diagram and labels retain units and qualifiers. |
| Performance | Repeat the workload below on a desktop and a constrained host. Capture idle and active loop lag, memory, CPU, metadata starts, history writes, eight concurrent camera requests, and errors during reload and recovery. |

Keep a record per trial of the component commit, Core version, host or device class, date, result, any defect and the successful rerun after a fix. Record optional field trials separately from automated checks and mark any that were skipped. Verify the stable archive before publishing and [check the catalog afterward](releasing.md#verify-the-marketplace-update).

## Repeatable workloads

The [standard checks](development.md#tests-and-release-checks) run the benchmark
and remove their environment on exit. The longer tests in `tests/qualification.py`
are opt-in. From the repository root on a disposable Linux runner, use a separate
environment for these checks. The subshell removes only the directory it creates.

```bash
(
  set -eu
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  export TMPDIR="$work" PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
  python3.14 -m venv "$work/venv"
  py="$work/venv/bin/python"
  "$py" -m pip install --only-binary=:all: --require-hashes -r tools/requirements.txt
  "$py" -m pip install --group test
  "$py" -m tools.benchmark --check
  UDOT_SOAK_SECONDS=600 "$py" -m pytest -p no:cacheprovider -s -q tests/qualification.py
)
```

Omit `UDOT_SOAK_SECONDS=600` for a quick rehearsal. Only the longer run
exercises the ten-minute endurance target.

The benchmark reads synthetic reports and a 201-position corridor, warms each operation, then reports wall-clock milliseconds for 50 and 2,000 records. The five-scope loop probe samples a 5 ms heartbeat during repeated projections in a worker. To compare an earlier checkout with the same harness, set `UDOT_BENCH_ROOT` to its root. Run each version separately. Keep the same test environment and record other activity on the host.

The endurance tests compare actual writes in a temporary SQLite Recorder database and replay a simulated day at one-minute intervals. They also reload one entry 100 times, check registry identities and camera ownership, and exercise eight simultaneous requests, outages and recoveries for a configurable elapsed duration. These tests deliberately use a synthetic transport and accelerate quota timing. Use the independent request-budget tests to verify spacing and throttling.

### Interpreting the numbers

The **Tests** workflow runs `python -m tools.benchmark --check`. Both workloads must return every in-range report and reuse the previous selection for an unchanged feed. At the 95th percentile a cached trip summary must take less than 250 ms and a cached preview less than 500 ms. Repeat a failed measurement on an idle host before investigating the slow step.

For five scopes the target is a 95th percentile loop delay under 20 ms with no single delay reaching 100 ms. A breach raises a warning so you can compare it with the idle control. Run the full benchmark without `--check` for the 20-scope workload. Investigate post-warmup memory growth above 10%. Check Recorder separately.

To review history, take a Recorder backup and inspect a quiet interval with the same reports before and after a refresh. Separate changes in successful download times from unchanged ordinary sensor states. If you need to reduce long-term history, exclude only the high-frequency entities you do not graph. [Recorder configuration](https://www.home-assistant.io/integrations/recorder/)

## Departure and outage checks

Use a drive starting before a scheduled interval and ending inside it. Repeat with an interval ending exactly at departure, two overlapping intervals on one incident, an unknown closure flag, an incomplete event feed and a delayed download. Include the daylight-saving gap and both occurrences of a repeated hour. The action, panel, condition and watch must agree on known intersections. An inactive condition is never an all-clear.

The [qualification suite](../tests/qualification.py) tests a 32-profile burst, 1,000 weather reports, 210 closures, queue pressure, eight simultaneous camera requests and a sibling feed deliberately held open. Measure from the moment a response is **verified** to publication, entity state and notification decision separately. This excludes provider delay, poll intervals and delivery to a phone.

| Workload | Goal |
| --- | --- |
| Four trips and three departures, 2,000 synthetic reports with 6,000 windows | 95th percentile below 500 ms on the reference host. Verify counts on every route. |
| Events verified while a slower source is pending | Publish before the slow feed completes. Investigate 95th-percentile verified-to-publication times over one second. |
| Inactive reports and stable scopes | Retain identifiers, avoid repeating calendar calculations and check that normal sensor history remains quiet. |
| A full notification queue | Preserve capacity, individual deadlines, ownership and cancellation. Check loop delay alongside garbage collection and the idle control. |

The disposable 2.2 development run used synthetic data on Windows and Python 3.14.11. One 2,000-report check measured 5.9 ms for a cached summary, 39.7 ms for a preview and 66.4 ms for four trips with three departures at the 95th percentile. A separate 25-cycle test published verified reports within 1.3 ms at the 95th percentile. These are sample measurements and will vary by hardware. Under the full synthetic storm, a roughly 249 ms loop pause coincided with a full garbage collection. Retest peak pauses separately on constrained hardware. Do not disable garbage collection in Home Assistant.

The geometry cases include neighboring roads, divided lanes and a winding route. Stricter filters reduce unrelated reports but can exclude a relevant report with missing direction data. Inspect the route preview before tightening them. The tests cannot establish lane-level accuracy.
