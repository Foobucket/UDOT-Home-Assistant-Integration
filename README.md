<!-- Copyright 2026 - Foobucket -->

<img src="custom_components/udot_utah/brand/icon.png" alt="A winding road through red-rock country" width="80">

# UDOT Utah

See the road reports, weather, and traffic cameras that matter to your trip in Home Assistant. Keep an I-15 commute, a canyon road, and a statewide overview on separate dashboards, or send yourself a notification when UDOT reports a closure near your route.

**Home Assistant 2026.12.0 or newer · UDOT Traffic developer key required**

<!-- ha-marketplace:exclude-start -->

[![Open UDOT Utah in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Foobucket&repository=UDOT-Home-Assistant-Integration&category=integration)

Default catalog inclusion is pending. The button adds UDOT Utah from its GitHub repository. Already installed? [Start setting up UDOT Utah](https://my.home-assistant.io/redirect/config_flow_start/?domain=udot_utah).

<!-- ha-marketplace:exclude-end -->

[Get a developer key](docs/installation.md#get-a-udot-traffic-developer-key) · [Install](docs/installation.md) · [Set up a route](docs/user-guide.md#choose-what-to-monitor)

## What you can do

| Before you leave | In Home Assistant |
| --- | --- |
| Check a regular drive | Follow a radius around a place, a buffered GeoJSON corridor, or all of Utah. Give each scope its own feeds and road filters, and choose a travel direction for reports that publish one. |
| Find closures and upcoming roadwork | Use UDOT’s reported closure flags and dated calendar windows. Limit individual entities while keeping counts across every matching report. |
| Check winter conditions | Put road observations, forecasts, weather stations, snowplow locations, and camera stills on the same dashboard. |
| Know when data is missing | Check the health and last successful download of each feed. A healthy zero means no matching reports. An unavailable source needs a separate check. |

The 511’s Utah provider covers cameras, incidents, current road conditions, and weather stations. UDOT Utah also brings in alerts, overhead signs, snowplows, forecast road conditions, mountain passes, and rest areas. The 511 covers more regions if you follow roads outside Utah. [Feed and scope comparison](docs/utah-comparison.md)

## Start with one route

1. Sign in to UDOT Traffic and [request your developer key](docs/installation.md#get-a-udot-traffic-developer-key).
2. [Install UDOT Utah](docs/installation.md#install-through-marketplace), then open **Settings → Devices & services → Add integration** and select **UDOT Utah**.
3. Start with a radius around a road you recognize. Enable **Traffic events** and **Current road conditions**. The first feed appears as soon as it loads, and the rest fill in automatically. [First checks](docs/installation.md#check-your-first-results)

## Make it useful at home

- **Dashboard.** Start with the [Utah Traffic dashboard](dashboards/utah-traffic.yaml). Add a camera view for a road you use and the calendar for upcoming work. Camera entities show still images.
- **Notifications.** Use the [full closure blueprint](blueprints/automation/udot_utah/closure-notification.yaml) to get a Home Assistant notification for a newly reported closure from a healthy feed. Use the [record-change blueprint](blueprints/automation/udot_utah/record-changes.yaml) for events or public alerts in a scope.
- **Briefings and maps.** Administrators and Home Assistant automations running in system context can request scoped briefings, individual reports, and GeoJSON with optional published detours and plow trails. [Dashboard, automation, and action examples](docs/user-guide.md)

## Help

UDOT Utah is a community integration for the public data available through UDOT Traffic. Feed coverage and camera availability depend on what UDOT publishes for each area.

[Troubleshooting](docs/user-guide.md#troubleshooting) · [Report an issue](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/issues) · [Development](docs/development.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [MIT License](LICENSE)
