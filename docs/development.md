<!-- Copyright 2026 - Foobucket -->

# Development and verification

UDOT Utah targets Python 3.14.2 or newer in the 3.14 series and Home Assistant
Core 2026.12.3 or newer. The integration uses packages supplied by Home Assistant.

[Source map](#source-map) · [Tests and release checks](#tests-and-release-checks) · [Credential checks](#credential-checks) · [Maintenance](#maintenance) · [Repository file limit](#repository-file-limit)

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
| Departure comparisons and timed watches | [Interval matching and evidence](../custom_components/udot_utah/planner.py), [trigger platform](../custom_components/udot_utah/trigger.py), [condition platform](../custom_components/udot_utah/condition.py) |
| Trip summaries and change events | [Summaries](../custom_components/udot_utah/summaries.py), [time boundaries and transitions](../custom_components/udot_utah/changes.py) |
| Route drafts and selection | [Settings validation](../custom_components/udot_utah/options.py), [panel commands](../custom_components/udot_utah/studio.py), [entity counts](../custom_components/udot_utah/inventory.py) |
| Notification rules and privacy | [Profile policy](../custom_components/udot_utah/notifications/policy.py), [delivery](../custom_components/udot_utah/notifications/engine.py), [formatting](../custom_components/udot_utah/notifications/render.py) |
| Sidebar and dashboard card | [Frontend build](../frontend/README.md), [TypeScript](../frontend/src), [served assets](../custom_components/udot_utah/www) |

## How a refresh works

1. Each entry holds a lease to shared statewide data for one developer key. A single Home Assistant request queue covers every key, including validation, forced refreshes and retries. A credential gets one turn before rotating to the back. Within a credential, older work can outrank a newer, faster feed. A provider pause prevents new requests.
2. The gateway limits response bytes, decodes and validates source rows in a worker, and compares the immutable result to the previous generation. An incomplete observation overlays the last complete one. Only complete observations can establish a zero count or withdrawal.
3. On a running entry the gateway can publish completed feeds while unrelated responses are still pending. Existing entities and change listeners update right away. Additions and removals in the entity registry wait for the settled batch to prevent transient identities. A worker filters and ranks records for each scope. It builds a shared per-report interval index, calendar boundaries, labels and the last complete change baseline. A fresh timestamp with identical records can reuse the previous selection. Entities read these views without network access.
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

For a local check, use Python 3.14.2 or newer in the 3.14 series with `venv`
support, Node.js 24 and the [pinned pnpm version](../frontend/package.json).
From the repository root on Linux, run both the Core and Chromium suites.

```bash
python3.14 tools/check.py
```

Append `python` or `frontend` to run just one suite. Stage new frontend files
first so the browser checks include them. The [check script](../tools/check.py)
uses the working contents of tracked files, including edits you haven't staged.
It builds the frontend in a separate folder and compares it with the shipped JavaScript.

For the [Tests workflow](../.github/workflows/tests.yml), use a clean Ubuntu 24.04
runner. Core runs on Python 3.14.2. Keep the standalone frontend and catalog
commands compatible with Ubuntu’s system Python 3.12. Run the following in Bash
with Node.js 24 and the pinned pnpm on the path. The last command can install
system packages, so use a disposable runner for it.

```bash
set -eu
sh .github/hooks/pre-commit
python3.14 -B tools/distribution.py
python3.14 -B tools/check.py python
env -u CHROME_PATH -u PLAIN CI=true python3 -B tools/check.py frontend --with-deps
```

The hook and distribution checks read the Git index. Review `git diff --cached`
and check for unstaged edits before comparing the result with a hosted run.
The [qualification workloads](qualification.md#repeatable-workloads) run separately.

The Python checks verify the [pinned pip wheel](../tools/requirements.txt) against
its SHA-256 hash before installing the test group in the temporary environment.
This leaves the system installer and Home Assistant installation untouched.
Each run downloads its own dependencies and removes its temporary environment,
package store, test output and coverage data on exit, including failed checks
and Ctrl+C. Existing virtual environments and manual frontend builds stay intact.
After a power loss, the next check can reclaim a marked `udot-check-` folder in
the system temporary directory once its marker is 24 hours old. The cleaner skips
active locks, links and unrecognized folders.

The final line reports the largest workspace size sampled every five seconds
and at exit. It counts logical file sizes, so a package stored under two hard
links counts twice. Short-lived files may fall between samples. A reading over
3 GiB triggers a warning to review dependency growth.

| Check | Coverage |
| --- | --- |
| Ruff | Check formatting and lint the integration and tests. |
| mypy | Strict checking of every Python module under `custom_components/udot_utah`, including the entity platforms, configuration flows, and service handlers. |
| pytest | Home Assistant 2026.12.3 with synthetic UDOT responses, including config flows, registries, service permissions, entity platforms, restore and failure behavior. The full suite requires 100% statement and branch coverage in `custom_components/udot_utah`. |
| Browser tests | Rebuild and compare the shipped modules, exercise Chromium with a 90% branch minimum in CI and repeat five key journeys in Firefox and WebKit. [Build options](../frontend/README.md#build-and-test) |
| Benchmark | Test 50 and 2,000 reports. Verify corridor membership, reuse of unchanged results and the [response time budgets](qualification.md#interpreting-the-numbers). |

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

## Credential checks

The [pre-commit check](../.github/hooks/pre-commit) scans staged text for likely
UDOT keys, GitHub tokens, private key headers and bearer tokens. It lists
affected paths without printing the matched text. **Tests** runs the same
check after checkout. A server-side check runs after a push, so enable the
local check before working on a branch.

First check `git config --get core.hooksPath` and look for an existing
`.git/hooks/pre-commit`. If you already use hooks, call
`sh .github/hooks/pre-commit` from your existing pre-commit script.
For a checkout without other hooks, run the following once.

```sh
git config --local core.hooksPath .github/hooks
```

This enables the repository's hooks in this checkout only. To undo that setting,
run `git config --local --unset core.hooksPath`. Review staged files yourself,
including images and screenshots. A pattern check cannot recognize every secret.
Follow the [security guide](../SECURITY.md) if a real key was exposed.

## Time and delivery contracts

- Keep UTC-aware instants for comparison. A published start is inclusive and the end exclusive. Deduplicate intervals on one report only. Keep observation age tied to the report timestamp. The duration is supplied by the driver.
- Capture each participating trip once before starting a comparison. Preserve optional action fields and the original all-event counts. Consume no metadata slots for simulations, previews or actions.
- Reject edits based on obsolete revisions. Recovery may require a reservation before delivery. Core can log a failed storage write without raising it to the caller. Test the notification store's write acknowledgment whenever upgrading Home Assistant.
- A card must remain usable with the states a non-administrator can read. Do not proxy a privileged action through the card. Keep vehicle inputs and comparison markers local.

## Maintenance

The [Maintenance workflow](../.github/workflows/maintenance.yml) checks the
shared Marketplace and HACS catalog daily and on publication. A notice shows
the currently listed version while the catalog catches up. A mismatch after
48 hours produces a warning. Review the [catalog entry](https://github.com/hacs/default)
and the latest stable release before changing a tag.

Once a week and on publication the workflow also checks dependencies and reruns
the Python tests against the newest stable Core installable with the runner's
Python version. A push to a release branch runs both jobs. To rerun them,
choose **Actions → Maintenance → Run workflow**. To reproduce just the dependency
and compatibility checks on Linux, run `python3.14 tools/check.py maintenance`.

The disposable test environment submits public package names, versions and
ecosystems to [OSV](https://osv.dev/) for the pinned Python environment and the
frontend lockfile. Look up each reported advisory, check affected usage and
track upstream Core fixes. The warnings do not change any pins. A failed package query or compatibility test fails the job. The optional second lookup joins advisory aliases for the same package version. An unavailable alias record leaves the original identifier visible. [Dependabot](../.github/dependabot.yml)
checks GitHub Actions references and the test installer weekly and proposes updates for review.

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
The [distribution check](../tools/distribution.py) applies smaller project budgets
to the entire staged tree. Allow at most 5,000,000 bytes of source, 3,000,000
bytes for its ZIP, and 500 archive entries including folders. It checks an
in-memory archive and rejects nested archives, duplicate images and unlinked
documentation assets, dashboards or blueprints. Link new examples from a guide.
The [release smoke test](releasing.md#check-the-release-archive) checks the
actual archive delivered by GitHub.

## Dependency review for the 2.2 support floor

The pinned test environment reported five distinct advisories in December 2026. Keep verifying the installed release with the maintenance job. The integration parses metadata with the standard library and uses Home Assistant's own serialization for its public interfaces. It does not install a competing copy of the Core serializer.

- **orjson 3.13.0** is a Core dependency. Review the [object key](https://github.com/advisories/GHSA-8w9h-qcf8-jg86), [string and number serialization](https://github.com/advisories/GHSA-gxwc-9pfr-x84p), [nested array](https://github.com/advisories/GHSA-x24x-6cph-g679) and [memoryview](https://github.com/advisories/GHSA-xx49-6mph-j9xm) advisories when testing newer Core versions. Bounded responses and input checks do not fix the upstream package.
- **Pillow 13.0.0** has an [ImageMath advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9). The camera implementation does not evaluate ImageMath expressions. Review that assumption before introducing image manipulation.

Apply compatible Home Assistant updates and repeat tests on the minimum version and current supported Core. Keep the OSV result visible if an upgrade has not resolved the underlying advisory.
