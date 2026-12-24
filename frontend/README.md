<!-- Copyright 2026 - Foobucket -->

# UDOT Utah frontend

The integration serves the compiled ES modules from [www](../custom_components/udot_utah/www). Home Assistant users only need to [install the integration](../docs/installation.md). See [Dashboards](../docs/dashboards.md) for the card, briefing and route editor.

## Build and test

Use Node.js 24 and the pnpm version pinned in [package.json](package.json). Run these commands from this directory.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm lint
pnpm build
pnpm exec playwright install chromium
pnpm test
```

On Linux CI, include `--with-deps` when installing Chromium. To test with an existing Chrome installation, set `CHROME_PATH` to the absolute executable path. Set `PLAIN=1` to run the same journeys without coverage instrumentation.

Edit [src](src) and commit the rebuilt JavaScript with it. The compiler emits modules with relative imports and LF line endings. No runtime packages, external fonts, network tiles or browser storage are required. On release, keep the panel version check in sync with the versioned static path in [studio.py](../custom_components/udot_utah/studio.py).

## Boundaries

| Module | Responsibility |
| --- | --- |
| [loader](src/loader.ts) | Register the card, read visible states and request selected camera stills through Home Assistant. |
| [panel](src/panel.ts) | Load the administrator workspace and request summaries, comparisons, forecasts and maps. |
| [routes](src/routes.ts) | Keep a private draft in memory, preview a snapshot and submit the reviewed revision. |
| [map](src/map.ts) | Render a local SVG diagram and edit WGS84 line geometry. The server makes matching decisions. |
| [alerts](src/alerts.ts) | Edit delivery profiles, preview synthetic messages and confirm test sends. |
| [shared](src/shared.ts) and [style](src/style.ts) | Define shared controls, request types, languages and theme rules. |

## Test evidence

The [browser journeys](test/studio.spec.mjs) load the packaged modules in Chromium. Requests are intercepted. Fixtures simulate the Home Assistant frontend and the WebSocket responses. The suite checks administrator access, isolated dashboard state, camera loading, conflicting edits, keyboard and pointer controls, language switching, notifications, explicit confirmation and mobile layouts. An axe scan checks representative screens.

Istanbul instruments the browser responses in memory. The full suite uses one worker and checks a 90% branch floor in CI. The local `test-results` directory contains missed branch line numbers and example screenshots. Manually review screenshots with synthetic data before refreshing the guide.

Also test against a disposable Home Assistant instance before release. Confirm registration on first load, a non-administrator denial for private commands, a successful route preview and apply, and cleanup after the last unload. Keep synthetic alert profiles disabled. Use the browser’s network inspector to verify that the map remains local and that stills load through the Home Assistant camera proxy.
