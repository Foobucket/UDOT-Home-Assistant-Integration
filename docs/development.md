<!-- Copyright 2026 - Foobucket -->

# Development and verification

The integration targets Python 3.14.2 or newer in the 3.14 series and Home
Assistant Core 2026.12.0 or newer. Its production manifest uses packages supplied
by Home Assistant.

| Area | Source |
| --- | --- |
| UDOT endpoint catalog and rate budget | `definitions.py`, `gateway.py` |
| Provider fields, coordinates, and identity | `records.py` |
| Radius, route, and statewide selection | `scope.py`, `coordinator.py` |
| Published flags and restriction windows | `reports.py`, `calendar.py`, `binary_sensor.py` |
| Native configuration and lifecycle | `config_flow.py`, `__init__.py`, `runtime.py` |
| Response actions and redacted diagnostics | `actions.py`, `diagnostics.py` |

## Contribution conventions

- Use UTF-8, LF line endings, four-space Python indentation, and a final
  newline. Follow idiomatic Python naming and preserve required framework
  methods and upstream field names.
- Use Foobucket copyright notices in project-owned commentable files and
  preserve third-party attribution. Document project types and operations
  with useful docstrings, including units and bounds where relevant.
- Check the published UDOT source contract before changing a feed, its
  timing, or its units. Keep source timestamps separate from fetch times and
  distinguish a failed request from a healthy feed with zero matches.
- Share one metadata cache per key and one paced request queue per instance. Keep stable
  entity IDs and independent scopes. Use every matching report in aggregates
  and apply the entity cap to individual records.
- Treat published work windows as schedules. Use UDOT's explicit closure
  flag for reported closure status.

## Tests and release checks

Use an isolated Linux environment to run the local checks on the supported
Python version. From the project root:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install --group test
.venv/bin/python -m ruff check .
.venv/bin/python -m mypy
.venv/bin/python -m pytest --cov=custom_components.udot_utah --cov-report=term-missing --cov-fail-under=75
```

The test suite uses Home Assistant 2026.12.0 with synthetic UDOT responses.
Strict type checking covers the transport, feed definitions, normalized records,
spatial filtering and report windows. Lifecycle tests use Home Assistant’s
config flows, registries, service permissions and entity platforms.
Use the supplied tests to check the Python integration, Home Assistant
lifecycle, and failure behavior without a developer key. To check a real
installation, follow the [first-results checklist](installation.md#check-your-first-results)
with the key entered in Home Assistant. Record which sources returned usable
metadata and which camera views opened. Keep credentials and private scope
data out of fixtures and reports.

Run both **hassfest** and **HACS** on the release commit before publishing.
The [release checklist](releasing.md) covers GitHub publication and the shared
Marketplace catalog.

## Repository file limit

Every file intended for version control must be **smaller than 50,000,000 bytes**.
Check all files proposed for commit, including assets and generated deliverables
that the project intentionally tracks. Resolve files at or above the limit
before publishing so each destination receives the same project content.
