<!-- Copyright 2026 - Foobucket -->

# UDOT Utah

See which posted closures overlap your next drive, compare two canyon routes, or try a private roadwork alert before you enable it. UDOT Utah brings ten Utah Department of Transportation feeds into Home Assistant.

![A red car follows State Route 12 around a bend on the Hogback near Boulder, Utah](docs/assets/sr-12-hogsback.jpg)

*State Route 12 on the Hogback near Boulder. Photograph by A. E. Crane, public domain.* [Federal Highway Administration](https://fhwaapps.fhwa.dot.gov/bywaysp/Photos?bywayId=2020#:~:text=The%20hogsback%20of%20Scenic%20Byway%2012)

**Home Assistant 2026.12.3 or newer** · **Personal UDOT Traffic developer key**

<!-- ha-marketplace:exclude-start -->

[![Open UDOT Utah in your Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Foobucket&repository=UDOT-Home-Assistant-Integration&category=integration)

<!-- ha-marketplace:exclude-end -->

[Quick start](docs/installation.md) · [Español](docs/es.md) · [Routes](docs/routes.md) · [Personal alerts](docs/notifications.md) · [Dashboards](docs/dashboards.md) · [Compare with The 511](docs/utah-comparison.md)

> [!IMPORTANT]
> **Upgrading to 2.2.0?** Back up Home Assistant first. Keep your existing scopes, entity IDs and alert profiles. Refresh the browser after restarting. Review your saved rules before enabling new delivery options. [Upgrade and restore](docs/upgrading.md) · [What’s new in 2.2](CHANGELOG.md#220)

## What changes if I leave later?

Open **UDOT Utah → Briefing** and enter your usual drive time. Compare departures now, in 15 minutes and in 30 minutes. Pick a closure to see the published times and affected routes. A 35-minute drive can overlap construction that hasn't started yet.

[Compare departures](docs/departures.md) · [Plan a canyon trip](docs/winter.md) · [Test a notification](docs/notifications.md)

| In 2.2 | Try it |
| --- | --- |
| **Find the cause** | Search map reports by road or milepost. In the route editor, review why a report matched and which favorites need attention. [Route guide](docs/routes.md) |
| **Check the source** | Review posted limits, forecast reasons, recent readings and the time Home Assistant last retrieved a camera image. [Camera guide](docs/cameras.md) |
| **Try a rule** | Simulate a closure, a forecast change or a cold pavement reading. See which settings would hold or suppress the message. [Personal alerts](docs/notifications.md) |
| **Automate a drive** | Choose a traffic trigger in the automation editor or import a blueprint that checks whether a changed closure overlaps your drive. [Automations](docs/automations.md) |

## Start with one route

1. **Get a key.** Sign in to UDOT Traffic and request a personal developer key. The guide includes sample wording for the request. [Get a developer key](docs/installation.md#get-a-udot-traffic-developer-key)
2. **Install UDOT Utah.** As an administrator, open **Settings → Marketplace**, search for **UDOT Utah**, and install it. Follow the restart or setup prompt. [Marketplace and manual installation](docs/installation.md#install-through-marketplace)
3. **Choose a familiar road.** Try a 6-mile radius around your usual I-15 exit. Open the Traffic events device and check **Feed available** and **Matching events**. Add a canyon corridor later using the same key. [Set up your first scope](docs/installation.md#add-your-first-scope)

## Check the drive before you leave

![An example trip briefing with road conditions, closures and a departure time](docs/assets/udot-briefing.png)

*Example reports from a test system. Open [UDOT Traffic](https://www.udottraffic.utah.gov/map) for current conditions.*

Give each trip its own coverage, filters and favorites. Draw a route, follow a zone or enter a milepost range on one road. **Preview changes** shows how many reports match before you save. [Edit a trip](docs/routes.md)

| For this trip | Put this on your dashboard |
| --- | --- |
| **An I-15 commute** | A **Full closure reported** sensor, a camera still near your exit, and a calendar of published roadwork. |
| **A canyon drive** | A route corridor with current and forecast road conditions, mountain-pass reports, and the latest reported plow positions. |
| **A trip across Utah** | A statewide view of public alerts, overhead signs, and rest areas. Choose a location to put nearby individual records first. |

Each monitored area is a **scope**. Give home, work, and a weekend route their own feeds and filters. A new scope follows your Home Assistant unit system. Choose **US customary** in setup to keep distances in miles, temperatures in °F, and wind speeds in mph. You can also choose **Metric**. The **Near home** preset starts with four feeds and a limit of five individual records per feed. Counts include every match. Calendars include published time windows from all matching records. [Choose a radius, corridor, or statewide scope](docs/user-guide.md#choose-what-to-monitor) · [Change a scope’s units](docs/user-guide.md#choose-your-units)

When **Feed available** is on, a count of **zero** means UDOT returned a complete feed with no reports matching your scope. When the feed is unavailable, treat the closure status and count as unknown. [Read the states](docs/user-guide.md#read-the-states)

### Find the right entity

For a scope named `Commute`, open **Commute · Traffic events** for the whole route’s **Full closure reported** flag. A name like **I-15 NB · Exit 10 · Full closure** belongs to one report. Open a camera view to see a larger photo that refreshes about every 30 seconds. [Browse the sensors, cameras, maps, and calendars](docs/entities.md)

## Why use it in Utah?

UDOT Utah reads **ten official Utah feeds**. [The 511’s Utah provider](docs/utah-comparison.md) covers traffic incidents, cameras, current road conditions, and weather stations. UDOT Utah also covers **public alerts, overhead signs, snowplows, forecast road conditions, mountain passes, and rest areas**.

For a canyon trip, that means you can check a plow’s reported location and a pass report alongside a camera still. The 511 also serves other states and Canadian provinces if your routes cross state lines. [Compare all ten feeds and route tools](docs/utah-comparison.md)

## Choose who hears about a change

Use **UDOT Utah → Notifications** to set up a morning alert, a Spanish digest or a private prompt on a shared screen. Pick the trips, destination, schedule and changes that matter. Preview a sample before turning delivery on. Profiles start disabled.

[Set up a first alert](docs/notifications.md#set-up-your-first-alert) · [Two people, one road](docs/notifications.md#two-people-one-road) · [Automations and voice](docs/automations.md)

## Make it useful at home

[Weekday commute](docs/recipes.md#weekday-commute) · [Two drivers](docs/recipes.md#two-drivers) · [Winter driving](docs/winter.md) · [Advanced automations](docs/recipes.md#compare-routes-in-an-automation) · [Troubleshooting](docs/recipes.md#find-the-problem)

| Build | Start here |
| --- | --- |
| **A traffic dashboard** | Add the **UDOT Utah** card or choose from [six dashboard recipes](docs/dashboards.md#six-native-dashboards), including a camera wall and a winter view. |
| **A closure notification** | Pick your scope’s closure sensor in the supplied blueprint. A separate blueprint reacts when an event or public alert changes. [Closure blueprint](blueprints/automation/udot_utah/closure-notification.yaml) · [Record-change blueprint](blueprints/automation/udot_utah/record-changes.yaml) |
| **A briefing or a road map** | Get report details for a scope or export GeoJSON with optional plow trails and event detours. User calls require an administrator. Automations in system context can also call the actions. [Action inputs and examples](docs/actions.md) |

## Guides and reference

| Plan a trip | Set up Home Assistant | Check the details |
| --- | --- | --- |
| [Winter driving](docs/winter.md) | [Setup and units](docs/user-guide.md) | [Devices and entities](docs/entities.md) |
| [Camera views](docs/cameras.md) | [Use a dashboard](docs/dashboards.md) | [Actions and events](docs/actions.md) |
| [Compare two trips](docs/actions.md#compare-trips) | [Upgrade or restore](docs/upgrading.md) | [UDOT sources](docs/sources.md) · [Full reference](docs/reference.md) |

## Help

If a feed disappears or a camera stops updating, start with the source device’s **Feed available** and **Last successful update**. [Troubleshooting](docs/user-guide.md#troubleshooting) · [Report an issue](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/issues)

UDOT Utah is a community integration. The Utah Department of Transportation supplies the traveler information. [UDOT Traffic map](https://www.udottraffic.utah.gov/map)

[Changelog](CHANGELOG.md) · [Security and privacy](SECURITY.md) · [Development](docs/development.md) · [Release guide](docs/releasing.md) · [MIT license](LICENSE)
