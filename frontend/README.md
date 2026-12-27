<!-- Copyright 2026 - Foobucket -->

# UDOT Utah frontend

The integration serves the compiled ES modules from [www](../custom_components/udot_utah/www). Home Assistant users only need to [install the integration](../docs/installation.md). See [Dashboards](../docs/dashboards.md) for the card, briefing and route editor.

## Build and test

Use Node.js 24 and the pnpm version pinned in [package.json](package.json).
For a one-time Chromium check, run this from the repository root with Python 3.14.

```sh
python tools/check.py frontend
```

The check builds a temporary copy, compares the JavaScript with the files in
`www`, and runs the browser tests. Stage any new source files first. The copy,
dependencies, downloaded browser and screenshots are removed when the check exits.
Set `CHROME_PATH` to an existing Chrome executable to skip the browser download.

To reproduce the Linux browser job on a disposable Ubuntu 24.04 runner, use
the system Python and allow installation of the browsers’ system packages.

```sh
env -u CHROME_PATH -u PLAIN CI=true python3 -B tools/check.py frontend --with-deps
```

With `CHROME_PATH` unset, `--with-deps` installs Chromium, Firefox and WebKit.
Chromium runs the full suite. Firefox and WebKit each repeat five journeys
covering the household card, mobile briefing, notification preview, permission
changes in Spanish and first use. `CI=true` with `PLAIN` unset enforces the
90% Chromium branch minimum. Setting `CHROME_PATH` skips both extra engines.

### Rebuild the shipped files

To update the packaged JavaScript or keep screenshots for review, run these
commands from this directory. This manual build keeps `node_modules` and
`test-results` until you remove them.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm lint
pnpm build
pnpm exec playwright install chromium
pnpm test
```

Set `PLAIN=1` to run the same journeys without coverage instrumentation.

Edit [src](src) and commit the rebuilt JavaScript with it. The compiler emits modules with relative imports and LF line endings. No runtime packages, external fonts, network tiles or browser storage are required. On release, keep the panel version check in sync with the versioned static path in [studio.py](../custom_components/udot_utah/studio.py).

## Boundaries

| Module | Responsibility |
| --- | --- |
| [loader](src/loader.ts) | Register the native card form and card, filter visible states and request selected camera stills through Home Assistant. The enlarged view reuses a loaded image. |
| [panel](src/panel.ts) | Load the administrator workspace and request summaries, comparisons, forecasts and maps. Stop the briefing timer when the view closes. |
| [plan](src/plan.ts) and [evidence](src/evidence.ts) | Present overlapping intervals and road reports. Keep comparisons and vehicle dimensions in the open view. |
| [review](src/review.ts) | Explain route edits, per-feed matching and favorites. |
| [history](src/history.ts) | Sample an existing visible count sensor by local hour on request. Skip unavailable readings and avoid duplicate hours across clock changes. |
| [routes](src/routes.ts) | Keep a private draft in memory, preview a snapshot and submit the reviewed revision. |
| [map](src/map.ts) | Render selectable GeoJSON layers and edit WGS84 line geometry locally. The server makes matching decisions. |
| [alerts](src/alerts.ts) | Edit delivery profiles, preview synthetic messages and confirm test sends. |
| [shared](src/shared.ts) and [style](src/style.ts) | Define shared controls, request types, languages and theme rules. |

## Test evidence

The [browser journeys](test/studio.spec.mjs) load the packaged modules in Chromium. Requests are intercepted. Fixtures simulate the Home Assistant frontend and the WebSocket responses. The Linux frontend check also repeats selected journeys in Firefox and WebKit. The suite checks administrator access, isolated dashboard state, camera loading, conflicting edits, keyboard and pointer controls, language switching, notifications, explicit confirmation and mobile layouts. An axe scan checks representative screens.

Istanbul instruments the browser responses in memory. The full suite uses one worker and checks a 90% branch floor in CI. After a manual build, `test-results` contains missed branch line numbers and example screenshots. Review screenshots with synthetic data before refreshing the guide.

Also test against a disposable Home Assistant instance before release. Confirm registration on first load, a non-administrator denial for private commands, a successful route preview and apply, and cleanup after the last unload. Keep synthetic alert profiles disabled. Use the browser’s network inspector to verify that the map remains local and that stills load through the Home Assistant camera proxy.
