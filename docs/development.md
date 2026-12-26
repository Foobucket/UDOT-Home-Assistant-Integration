<!-- Copyright 2026 - Foobucket -->

# Development and verification

UDOT Utah targets Python 3.14.2 or newer in the 3.14 series and Home Assistant
Core 2026.12.3 or newer. The integration uses packages supplied by Home Assistant.

[Source map](#source-map) · [Contribution conventions](#contribution-conventions) · [Tests and release checks](#tests-and-release-checks) · [Repository file limit](#repository-file-limit)

## Source map

| Working on | Start here |
| --- | --- |
| Feed endpoints, freshness, and request pacing | [Feed definitions](../custom_components/udot_utah/definitions.py), [gateway](../custom_components/udot_utah/gateway.py) |
| Provider fields, coordinates, and record IDs | [Record normalization](../custom_components/udot_utah/records.py) |
| Device names, entity labels, and icons | [Display labels](../custom_components/udot_utah/names.py), [entity lifecycle](../custom_components/udot_utah/entities.py), [English translations](../custom_components/udot_utah/translations/en.json), [icons](../custom_components/udot_utah/icons.json) |
| Camera snapshots and periodic refresh | [Image validation and streaming](../custom_components/udot_utah/camera.py), [transport tests](../tests/test_camera_transport.py), [HTTP tests](../tests/test_home_assistant.py) |
| Radius, route, and statewide coverage | [Scope selection](../custom_components/udot_utah/scope.py), [coordinator](../custom_components/udot_utah/coordinator.py) |
| Scope and Home Assistant unit preferences | [Unit resolution](../custom_components/udot_utah/units.py), [station sensors](../custom_components/udot_utah/sensor.py), [map markers](../custom_components/udot_utah/geo_location.py) |
| Report flags and published schedules | [Report interpretation](../custom_components/udot_utah/reports.py), [calendar](../custom_components/udot_utah/calendar.py), [binary sensors](../custom_components/udot_utah/binary_sensor.py) |
| Setup, key changes, and entity lifecycle | [Config flow](../custom_components/udot_utah/config_flow.py), [integration setup](../custom_components/udot_utah/__init__.py), [shared runtime](../custom_components/udot_utah/runtime.py), [entities](../custom_components/udot_utah/entities.py) |
| Action responses and diagnostics | [Actions](../custom_components/udot_utah/actions.py), [diagnostics](../custom_components/udot_utah/diagnostics.py) |
| Trip summaries and change events | [Summaries](../custom_components/udot_utah/summaries.py), [time boundaries and transitions](../custom_components/udot_utah/changes.py) |
| Route drafts and selection | [Settings validation](../custom_components/udot_utah/options.py), [panel commands](../custom_components/udot_utah/studio.py), [entity counts](../custom_components/udot_utah/inventory.py) |
| Notification rules and privacy | [Profile policy](../custom_components/udot_utah/notifications/policy.py), [delivery](../custom_components/udot_utah/notifications/engine.py), [formatting](../custom_components/udot_utah/notifications/render.py) |
| Sidebar and dashboard card | [Frontend build](../frontend/README.md), [TypeScript](../frontend/src), [served assets](../custom_components/udot_utah/www) |

## How a refresh works

1. Each entry holds a lease to shared statewide data for one developer key. A single Home Assistant request queue covers every key, including validation, forced refreshes and retries. A credential gets one turn before rotating to the back. Within a credential, older work can outrank a newer, faster feed. A provider pause prevents new requests.
2. The gateway limits response bytes, decodes and validates source rows in a worker, and compares the immutable result to the previous generation. An incomplete observation overlays the last complete one. Only complete observations can establish a zero count or withdrawal.
3. A worker filters and ranks records for each scope. It builds calendar boundaries, labels and the last complete change baseline. A fresh timestamp with identical records can reuse the previous selection. Entities read these views without network access.
4. A separate evaluation handles time windows and observation ages. An edit or unload invalidates pending results. The public change event has a cap of 200 per batch. Private rules consider later reports too, in small batches that yield to Home Assistant.
5. The panel uses administrator-only WebSocket commands. Display cards receive ordinary Home Assistant state. The editor validates drafts on the server and rejects stale revisions. Routes and profile delivery remain separate. [Security model](security.md)

The 2026.12.3 Core tests use real config entries, selectors, entity and device registries, Repairs, calendars, service responses and websocket command validation. Home Assistant supplies the frontend HTTP server, panel API and camera proxy. An unavailable panel can be disabled in entry options. The release smoke test alone imports Marketplace’s internal archive extractor and manifest validator. Recheck those imports whenever the Core floor changes.

## Contribution conventions

- Use UTF-8, LF line endings, four-space Python indentation, and a final newline.
  Use idiomatic Python names and preserve required framework methods and upstream
  field names. Keep the Foobucket copyright notice in project-owned files that
  support comments, and retain third-party attribution.
- Give project types and operations practical docstrings. Include units and
  bounds where they affect callers, and check the published source contract when
  changing a feed, its timing, or its units. [UDOT Traffic API documentation](https://www.udottraffic.utah.gov/developers/doc)
- Use miles, feet, °F, and mph in public examples where the quantity calls for
  them. Convert known readings for each scope after reading the shared cache so two
  scopes can use different units with the same developer key. Keep GeoJSON positions
  in longitude and latitude in decimal degrees.
- Share one metadata cache per developer key and one paced request queue per Home
  Assistant instance. Keep source timestamps separate from fetch times and preserve
  the distinction between a failed request and a healthy feed with zero matches.
- Preserve stable entity IDs and independent scopes. Use all matching reports in
  aggregates and apply the entity cap when publishing individual records.
- Use the published dates for work schedules and UDOT's explicit closure flag for
  the reported closure state.

## Change a name without breaking an automation

1. Keep the config entry, device identifiers, unique ID suffixes, and action keys
   stable. Home Assistant owns the final entity ID and any user overrides.
   Preserve the registered `object_id_base` on reload so cleanup can still
   distinguish an automatically named entity from a user rename.
2. Edit the entity’s translation and matching icon key. Home Assistant supplies
   the device prefix. Individual readings share a `{label}` placeholder for
   the site, report, or view. Use the provider’s original title in action
   responses and change events. [Home Assistant naming guidance](https://contributors.home-assistant.io/core/entities/naming/)
3. Build labels in the coordinator’s projection, once per selected record.
   Keep labels short and disambiguate duplicates within the selection.
   An unchanged feed reuses the projection. Never turn a changing measurement
   into an identity or a device name.
4. Update the [entity reference](entities.md), dashboard, and blueprints.
   Keep `traffic_summary` stable. It identifies dashboard rows even when the
   feed is unavailable and Home Assistant omits ordinary state attributes.
   Run the [registry tests](../tests/test_names.py) and
   [example checks](../tests/test_examples.py) before the full suite.

## Tests and release checks

From the repository root on Linux, run the same checks as GitHub Actions.
Use Python 3.14.2 or newer in the 3.14 series with `venv` support. The browser
checks also need Node.js 24 and the [pinned pnpm version](../frontend/package.json).

```bash
python3.14 tools/check.py
```

Append `python` or `frontend` to run just one suite. Stage new frontend files
first so the browser checks include them. The [check script](../tools/check.py)
uses the working contents of tracked files, including edits you haven't staged.
It builds the frontend in a separate folder and compares it with the shipped JavaScript.

Each run downloads its own dependencies and removes its temporary environment,
package store, test output and coverage data on exit, including failed checks
and Ctrl+C. Existing virtual environments and manual frontend builds stay intact.
If the computer loses power, a folder starting with `udot-check-` may remain
in the system temporary directory. Only remove it after confirming its run has stopped.

| Check | Coverage |
| --- | --- |
| Ruff | Lint the integration and tests. |
| mypy | Strict checking of every Python module under `custom_components/udot_utah`, including the entity platforms, configuration flows, and service handlers. |
| pytest | Home Assistant 2026.12.3 with synthetic UDOT responses, including config flows, registries, service permissions, entity platforms, and failure behavior. Every measured Python statement in `custom_components/udot_utah` must run during the full suite. |

In the **Tests** workflow's coverage table, **Miss**
counts unexecuted statements and **Missing** lists their line numbers and untested paths. A single
missed statement or branch fails the build. In an existing development environment, run a focused test
such as `python -m pytest tests/test_actions.py`, then rerun the full suite with
coverage. The package and threshold are configured in [pyproject.toml](../pyproject.toml).

The suite checks local documentation links, compares the entity and action
references with the installed labels, validates the automation blueprints,
and renders the dashboard during an outage. Camera tests use synthetic images and
cover an entity ID change, unchanged images, blocked clients, and entry unload.
The automated suite uses synthetic data and runs without a developer key. For a
live check, enter your key through Home Assistant and follow the first-results
checklist. Record the feeds that returned usable data and the camera views that
opened. Keep credentials and private scope details out of fixtures and reports.
[Check your first results](installation.md#check-your-first-results) · [Security and privacy](../SECURITY.md)

For a release, verify **hassfest** and **HACS** against the intended commit.
[Test workflow](../.github/workflows/tests.yml) · [Release checklist](releasing.md)

## GitHub Actions storage

Keep dependency caching disabled in the test workflow. The
[cache cleanup workflow](../.github/workflows/cleanup.yml) runs after **Tests**
and once a day to clear caches left by older branches or tags. It can also be
started from **Actions → Clean up Actions caches → Run workflow**. It runs
without checking out the repository. Releases, source downloads and run logs
remain available.

## Rebuild and review

- Run `python -m tools.reference` after changing entity translations, actions or public events. Inspect the [generated reference](reference.md) and run `python -m pytest tests/test_reference.py`.
- Run `python -m ruff format --check .` and `python -m ruff check .`. Keep English and Spanish placeholders aligned and refresh user-facing examples.
- Use Node.js 24 and the exact pnpm version in [package.json](../frontend/package.json). Follow the [frontend instructions](../frontend/README.md) and commit the rebuilt local modules. Browser tests use synthetic data. The compiled modules have no runtime package dependencies.
- Use `python -m pytest --cov --cov-report=term-missing` for a separate statement-only report. CI checks the raw missed statement and branch counts as well as the percentage.
- Stage the intended files before running `python tools/distribution.py`. It checks the Git index, including file sizes and the generated source archive. [Benchmark and endurance tests](qualification.md)

## Repository file limit

Every file intended for version control must be **smaller than 50,000,000 bytes**.
Check proposed assets and generated deliverables against this limit before
publishing. The release smoke test also checks the size of the complete source
archive. [Release archive checks](releasing.md#check-the-release-archive)
