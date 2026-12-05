<!-- Copyright 2026 - Foobucket -->

# UDOT Utah

Bring ten Utah Department of Transportation feeds into Home Assistant. Follow closures on I-15, snowplow positions in the canyons, and camera views along your own route.

![A red car follows State Route 12 around a bend on the Hogback near Boulder, Utah](docs/assets/sr-12-hogsback.jpg)

*State Route 12 on the Hogback near Boulder. Photograph by A. E. Crane, public domain.* [Federal Highway Administration](https://fhwaapps.fhwa.dot.gov/bywaysp/Photos?bywayId=2020#:~:text=The%20hogsback%20of%20Scenic%20Byway%2012)

**Home Assistant 2026.12.0 or newer** · **Personal UDOT Traffic developer key**

<!-- ha-marketplace:exclude-start -->

[![Open UDOT Utah in your Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Foobucket&repository=UDOT-Home-Assistant-Integration&category=integration)

<!-- ha-marketplace:exclude-end -->

[Installation guide](docs/installation.md) · [User guide](docs/user-guide.md) · [Compare with The 511](docs/utah-comparison.md) · [Action reference](docs/actions.md)

## Start with one route

1. **Get a key.** Sign in to UDOT Traffic and request a personal developer key. The guide includes sample wording for the request. [Get a developer key](docs/installation.md#get-a-udot-traffic-developer-key)
2. **Install UDOT Utah.** Open the repository in Marketplace, select **Install**, then add **UDOT Utah** under **Settings → Devices & services**. [Marketplace and manual installation](docs/installation.md#install-through-marketplace)
3. **Choose a familiar road.** Try a 6-mile radius around your usual I-15 exit. Open the Traffic events device and check **Feed available** and **Matching records**. Add a canyon corridor later using the same key. [Set up your first scope](docs/installation.md#add-your-first-scope)

## What you can do

| For this trip | Put this on your dashboard |
| --- | --- |
| **An I-15 commute** | A **Full closure reported** sensor, a camera still near your exit, and a calendar of published roadwork. |
| **A canyon drive** | A route corridor with current and forecast road conditions, mountain-pass reports, and the latest reported plow positions. |
| **A trip across Utah** | A statewide view of public alerts, overhead signs, and rest areas. Choose a location to put nearby individual records first. |

Each monitored area is a **scope**. Give home, work, and a weekend route their own feeds and filters. A new scope follows your Home Assistant unit system. Choose **US customary** in setup to keep distances in miles, temperatures in °F, and wind speeds in mph. You can also choose **Metric**. New scopes start with four feeds and show up to five individual records per feed. Counts and calendars include every matching record. [Choose a radius, corridor, or statewide scope](docs/user-guide.md#choose-what-to-monitor) · [Change a scope’s units](docs/user-guide.md#choose-your-units)

When **Feed available** is on, a count of **zero** means UDOT returned a complete feed with no reports matching your scope. When the feed is unavailable, treat the closure status and count as unknown. [Read the states](docs/user-guide.md#read-the-states)

## Why use it in Utah?

UDOT Utah reads **ten official Utah feeds**. The 511’s Utah provider covers traffic incidents, cameras, current road conditions, and weather stations. UDOT Utah also covers **public alerts, overhead signs, snowplows, forecast road conditions, mountain passes, and rest areas**.

For a canyon trip, that means you can check a plow’s reported location and a pass report alongside a camera still. The 511 also serves other states and Canadian provinces if your routes cross state lines. [Compare all ten feeds and route tools](docs/utah-comparison.md)

## Make it useful at home

| Build | Start here |
| --- | --- |
| **A traffic dashboard** | Add the included dashboard for closure flags, high-importance alerts, matching counts, and a map. [Dashboard YAML](dashboards/utah-traffic.yaml) · [Use the dashboard](docs/user-guide.md#show-your-commute-on-a-dashboard) |
| **A closure notification** | Pick your scope’s closure sensor in the supplied blueprint. A separate blueprint reacts when an event or public alert changes. [Closure blueprint](blueprints/automation/udot_utah/closure-notification.yaml) · [Record-change blueprint](blueprints/automation/udot_utah/record-changes.yaml) |
| **A briefing or a road map** | Get report details for a scope or export GeoJSON with optional plow trails and event detours. User calls require an administrator. Automations in system context can also call the actions. [Action inputs and examples](docs/actions.md) |

## Help

If a feed disappears or a camera stops updating, start with the source device’s **Feed available** and **Last successful fetch**. [Troubleshooting](docs/user-guide.md#troubleshooting) · [Report an issue](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/issues)

UDOT Utah is a community integration. The Utah Department of Transportation supplies the traveler information. [UDOT Traffic map](https://www.udottraffic.utah.gov/map)

[Changelog](CHANGELOG.md) · [Security and privacy](SECURITY.md) · [Development](docs/development.md) · [Release guide](docs/releasing.md) · [MIT license](LICENSE)
