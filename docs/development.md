<!-- Copyright 2026 - Foobucket -->

# Development and verification

UDOT Utah targets Python 3.14.2 or newer in the 3.14 series and Home Assistant
Core 2026.12.0 or newer. The integration uses packages supplied by Home Assistant.

[Source map](#source-map) · [Contribution conventions](#contribution-conventions) · [Tests and release checks](#tests-and-release-checks) · [Repository file limit](#repository-file-limit)

## Source map

| Working on | Start here |
| --- | --- |
| Feed endpoints, freshness, and request pacing | [Feed definitions](../custom_components/udot_utah/definitions.py), [gateway](../custom_components/udot_utah/gateway.py) |
| Provider fields, coordinates, and record IDs | [Record normalization](../custom_components/udot_utah/records.py) |
| Radius, route, and statewide coverage | [Scope selection](../custom_components/udot_utah/scope.py), [coordinator](../custom_components/udot_utah/coordinator.py) |
| Scope and Home Assistant unit preferences | [Unit resolution](../custom_components/udot_utah/units.py), [station sensors](../custom_components/udot_utah/sensor.py), [map markers](../custom_components/udot_utah/geo_location.py) |
| Report flags and published schedules | [Report interpretation](../custom_components/udot_utah/reports.py), [calendar](../custom_components/udot_utah/calendar.py), [binary sensors](../custom_components/udot_utah/binary_sensor.py) |
| Setup, key changes, and entity lifecycle | [Config flow](../custom_components/udot_utah/config_flow.py), [integration setup](../custom_components/udot_utah/__init__.py), [shared runtime](../custom_components/udot_utah/runtime.py), [entities](../custom_components/udot_utah/entities.py) |
| Action responses and diagnostics | [Actions](../custom_components/udot_utah/actions.py), [diagnostics](../custom_components/udot_utah/diagnostics.py) |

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

## Tests and release checks

From the repository root in an isolated Linux environment with Python 3.14.2 or
newer in the 3.14 series, run the same checks as GitHub Actions.

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install --group test
.venv/bin/python -m ruff check .
.venv/bin/python -m mypy
.venv/bin/python -m pytest --cov --cov-report=term-missing
```

| Check | Coverage |
| --- | --- |
| Ruff | Lint the integration and tests. |
| mypy | Strict checking of feed definitions, transport, record normalization, report conversions and windows, scope selection, and unit preferences. |
| pytest | Home Assistant 2026.12.0 with synthetic UDOT responses, including config flows, registries, service permissions, entity platforms, and failure behavior. Every measured Python statement in `custom_components/udot_utah` must run during the full suite. |

The **Tests** workflow runs the same pytest command. In its coverage table, **Miss**
counts unexecuted statements and **Missing** lists their line numbers. A single
missed statement fails the build. While developing a fix, run a focused test
such as `python -m pytest tests/test_actions.py`, then rerun the full suite with
coverage. The package and threshold are configured in [pyproject.toml](../pyproject.toml).

The automated suite uses synthetic data and runs without a developer key. For a
live check, enter your key through Home Assistant and follow the first-results
checklist. Record the feeds that returned usable data and the camera views that
opened. Keep credentials and private scope details out of fixtures and reports.
[Check your first results](installation.md#check-your-first-results) · [Security and privacy](../SECURITY.md)

For a release, verify **hassfest** and **HACS** against the intended commit.
[Test workflow](../.github/workflows/tests.yml) · [Release checklist](releasing.md)

## Repository file limit

Every file intended for version control must be **smaller than 50,000,000 bytes**.
Check proposed assets and generated deliverables against this limit before
publishing. The release smoke test also checks the size of the complete source
archive. [Release archive checks](releasing.md#check-the-release-archive)
