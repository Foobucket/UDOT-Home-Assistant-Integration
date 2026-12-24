<!-- Copyright 2026 - Foobucket -->

# Test a release candidate

[Development](development.md) · [Upgrade and restore](upgrading.md) · **Qualification** · [Release steps](releasing.md)

Use a disposable Home Assistant system and your own authorized account. Keep keys, screenshots of personal routes, notification recipients, coordinates and backups private. A candidate is for testing. Verify the version in the downloaded manifest before starting.

## What to test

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

From the repository root, use the [test environment](development.md#tests-and-release-checks).

```sh
python -m tools.benchmark
python -m pytest -s -q tests/qualification.py
UDOT_SOAK_SECONDS=600 python -m pytest -s -q tests/qualification.py
```

The benchmark reads synthetic reports and a 201-position corridor, warms each operation, then reports wall-clock milliseconds for 50 and 2,000 records. The five-scope loop probe samples a 5 ms heartbeat during repeated projections in a worker. To compare an earlier checkout with the same harness, set `UDOT_BENCH_ROOT` to its root. Run each version separately. Keep the same test environment and record other activity on the host.

The endurance tests compare actual writes in a temporary SQLite Recorder database and replay a simulated day at one-minute intervals. They also reload one entry 100 times, check registry identities and camera ownership, and exercise eight simultaneous requests, outages and recoveries for a configurable elapsed duration. These tests deliberately use a synthetic transport and accelerate quota timing. Use the independent request-budget tests to verify spacing and throttling.

### Interpreting the numbers

A cached trip summary should take less than 250 ms at the 95th percentile, a cached preview less than 500 ms. For five scopes the target is a 95th percentile loop delay under 20 ms with no single delay reaching 100 ms. Investigate post-warmup memory growth above 10%. Check Recorder separately. Activity on the runner and network time affect these measurements, so the ordinary CI gate uses deterministic counts and functional assertions.

To review history, take a Recorder backup and inspect a quiet interval with the same reports before and after a refresh. Separate changes in successful download times from unchanged ordinary sensor states. If you need to reduce long-term history, exclude only the high-frequency entities you do not graph. [Recorder configuration](https://www.home-assistant.io/integrations/recorder/)
