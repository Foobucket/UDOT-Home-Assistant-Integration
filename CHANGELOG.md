<!-- Copyright 2026 - Foobucket -->

# Changelog

[Overview](README.md) · [Installation](docs/installation.md) · [All releases](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/releases)

## 2.2.0

**Requires Home Assistant 2026.12.3 or newer.** [Back up before updating](docs/upgrading.md). Keep existing entries, custom names, dashboards and notification settings. Restart Home Assistant and refresh your browser or Companion app after installation.

### Plan the drive

- [Compare up to three departures](docs/departures.md) across one to four saved trips. Enter a drive duration and inspect overlapping full closures, shared reports, differences in coverage and the next published boundary. These times describe the published schedule. They cannot estimate traffic delay or confirm reopening.
- Review road segments, forecast reasons, reported restrictions, signs, alerts and winter readings. [Read a canyon briefing](docs/winter.md).
- Find reports in the map list, inspect a cluster, compare route edits and see why individual records or camera views are missing. [Route editor](docs/routes.md) · [Dashboard changes](docs/dashboards.md)

### Set up personal notices

- [Simulate notifications](docs/notifications.md) for a selected trip, time and scenario. Review waiting notices, pauses, thresholds, changed schedules and temporary departure watches.
- Keep a grouped alert eligible when one of two overlapping trips stops matching. Expire reminders at the intended departure and identify the correct work interval when a report has several windows.
- Reject stale profile edits from another tab. A new rule still starts disabled.

### Connect automations and keep data current

- Choose native traffic triggers and a published-overlap condition. Select trips visually in **Compare trips**, or keep existing YAML calls. [New departure blueprint](docs/automations.md) · [Action fields](docs/reference.md)
- Show completed updates while slower feeds are pending. Reuse published intervals across calculations and prioritize due work before a departure. The metadata request budget stays the same.
- Stop reusing camera images across source changes. Review a persistent missing camera view in Repairs.
- Check browser compatibility and distinguish a delayed upstream catalog refresh from a repository that needs attention. [Release checks](docs/releasing.md)

## 2.1.0

**Requires Home Assistant 2026.12.3 or newer.** Make a full backup, update the existing installation, restart Home Assistant and refresh open dashboards. Keep your scopes and entity IDs. If you need to roll back, restore the pre-update backup so the code and notification settings match. [Upgrade instructions](docs/upgrading.md)

### Before you leave

- Compare events shared by at least two routes and events unique to each route. Both results are unknown if any trip lacks complete event coverage. [Trip comparisons](docs/actions.md#compare-trips)
- Open the trip map, choose traffic layers and review a week of event counts from Recorder. Briefings refresh while open. The history view uses existing data and adds no recorder database. [Dashboard guide](docs/dashboards.md)
- Edit the dashboard card visually, select favorite camera views, set a refresh interval and enlarge a still. [Camera settings](docs/cameras.md)

### Notifications

- Choose departure reminders, daily or weekly summaries, presence conditions and escalation behavior. Add trip names to detailed messages only when the destination is private enough.
- Review a report on your phone, open routes or cameras, and confirm snooze or acknowledgment while signed in. Check the decision history when a rule stays quiet.
- Digests recheck the latest data before dispatch. Optional recovery rechecks held reports after a restart. New delivery features require configuration. [Set up personal alerts](docs/notifications.md)

### Reliability and maintenance

- Give due road reports priority before a planned departure while keeping the same shared request budget. Inspect download size, timing and cache use in diagnostics.
- Keep changing retrieval and observation timestamps visible without storing those attributes in Recorder. Reject ambiguous JSON fields and retain the previous snapshot when a feed cannot be verified.
- Exercise encrypted Core configuration restore and monitor dependency advisories, compatibility, catalog updates, build size and performance. [Development checks](docs/development.md)

## 2.0.0

**Requires Home Assistant 2026.12.3 or newer.** Make a full backup and save a copy off the host before upgrading. Keep your existing scopes, names, entity IDs and unit overrides. Enable **Trip summaries** in each existing scope where you want the new sensors. Review copied dashboards and blueprints separately. Personal notifications stay off until you enable a profile. [Upgrade and restore](docs/upgrading.md)

### Plan the drive

- Choose a setup preset, reuse a saved key and preview cached results. Follow a zone, draw a corridor or filter one road by posted mileposts. Set limits and favorites separately for each feed.
- Add a dashboard card with a camera gallery, six dashboard examples and a sidebar with trip comparisons and a local route diagram. [Dashboard guide](docs/dashboards.md)
- Request a departure briefing, compare two to four saved trips or inspect forecast periods. See reported closures beyond the individual record limit and recent winter observations. [Actions](docs/actions.md) · [Winter reports](docs/winter.md)
- See when Home Assistant last retrieved a camera still and whether consecutive downloads were identical.

### Choose when to hear from UDOT Utah

- Set up private profiles with English or Spanish messages, quiet hours, digests, conditions, snoozes and per-destination delivery limits. Preview a sample without sending it. [Personal alerts](docs/notifications.md)
- React to separate incident transitions and scheduled windows. The existing closure and report-change blueprints remain available. [Automations and voice](docs/automations.md)

### Reliability and privacy

- Rotate request starts across credentials, honor longer provider pauses and reuse a single bounded public camera cache.
- Move calendar sorting, feed comparisons and report differences to workers. Share the same selection rules between previews and saved trips.
- Reject stale edits, keep route geometry out of shareable presets and recheck the profile owner’s permissions and destination availability before delivery. [Security and privacy](docs/security.md)

### After updating

Restart Home Assistant if prompted, then refresh your browser or reopen the Companion app to load the new panel and card. Before relying on an alert, use **Preview only** to check the wording and **Send test** to check delivery to your chosen device. [Set up your first alert](docs/notifications.md#set-up-your-first-alert)

## 1.4.0

**Upgrading from 1.3.x** keeps your scopes, entity IDs, and custom names. If a template looks for a specific display name, [check the new labels](docs/entities.md#after-an-update). If you copied the dashboard or a blueprint, back up your edits and [update your copy](docs/user-guide.md#use-the-included-examples) to get the changes.

### Cameras and dashboards

- Open a camera’s **More Info** dialog to refresh its snapshot about every 30 seconds. The view stays open through repeated images and temporary delays. Disabling or unloading a camera closes stalled connections. Thanks to [HeedfulCrayon](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/pull/2) for the camera refresh.
- Find **Matching events**, **Matching cameras**, and a specific count for each of the other eight feeds. Names and icons distinguish individual reports, map locations, closures, and weather readings. [Browse all ten feeds](docs/entities.md#all-ten-feeds)
- See **Unavailable** on the example dashboard when a feed fails. The row stays visible without showing an old count.
- Choose the whole route’s **Full closure reported** sensor in the closure blueprint. Setup, filters, and actions have clearer descriptions. **Get road reports as GeoJSON** keeps the action ID `udot_utah.get_geojson`.

### Reliability and privacy

- Preserve custom sensor options when retiring feeds. Show an unknown plow heading when UDOT omits the bearing.
- Keep credentials in URL parameters out of display text and handle long numeric identifiers in responses.
- Check the size of a saved route during setup, skip malformed detour geometry, and honor UDOT’s retry instructions even when the HTTP request succeeds.
- Run strict type checks on every integration module and test the example dashboard and both automation blueprints with Home Assistant.

## 1.3.1

- Require 100% statement coverage for the integration in GitHub Actions. The development guide includes the same check for local runs.
- Expand regression tests for feed retries, camera redirects, saved scope validation, entity availability, and action responses during outages and unloads.

## 1.3.0

- Choose **Follow Home Assistant**, **US customary**, or **Metric** during setup or in an existing scope’s options. New scopes follow the home’s unit setting. Existing scopes retain their units and geographic coverage.
- Use the selected units for the radius, corridor buffer, map distances, road weather, and event restriction measurements in traffic briefings and report lookups. An individual sensor’s display override still applies.
- See Utah’s State Route 12 on the Hogback in the README and a measured Salt Lake Valley route in the user guide.

## 1.2.0

**Upgrading** preserves each saved scope’s coverage and the entities that dashboards and automations use.

- Set up a radius or corridor buffer in miles. New scopes start at 30 miles for a radius or 1 mile on each side of a corridor.
- Read map-marker distances in miles from your Home Assistant home. Road weather temperature and wind sensors default to °F and mph, with support for individual sensor unit choices.
- Briefings and report lookups include measurement units when known. Mountain-pass elevation and visibility use feet and miles when UDOT specifies units for those readings.
- Follow Utah route maps and mile-based examples in the README, installation guide, and user guide.

## 1.1.1

This documentation release adds an illustrated Utah road atlas to the README and guides.

- Choose a radius, corridor, or statewide scope using illustrated examples, then follow the installation guide from developer-key request to first road report.
- Compare all ten Utah feeds, find the included dashboard and notification blueprints, and look up action inputs and responses in a dedicated reference.
- Find reporting instructions, diagnostics guidance, and release checks through the security and contributor guides.

## 1.1.0

**Upgrading from 1.0.0:** Saved scopes and entity identities carry forward. The three response actions now require an administrator when a user runs them. Check scripts used by restricted dashboard accounts. Automations running in system context can continue to call the actions.

- Start a new scope with four feeds and five individual records per feed. Rank statewide results from a chosen location and corridor results from the closest point along the route.
- Replace a rejected key once for all scopes that share it. All scopes on the instance share request pacing. Warm entries reuse fresh downloads, and repeated refresh presses and failed camera requests are coalesced.
- Keep individual reports and camera views stable through temporary feed gaps. Partial or failed responses cannot clear closure flags or announce removals. Downloadable diagnostics include completeness, timing, and retry counts.
- Use separate calendars for public alerts and roadwork. Read a forecast’s reason, view road-segment markers near the middle of the segment, and use the distance units configured in Home Assistant.
- React to `left_scope` independently from `removed`. Change events include the road, title, direction, and applicable closure or importance flag.
- Export map features across all requested feeds, with optional plow trails and detours. Report lookup accepts numeric and text IDs.

## 1.0.0

First stable version. Requires Home Assistant 2026.12.0 or newer and a UDOT Traffic developer key.

- Follow Utah traffic events, alerts, current and forecast road conditions, weather stations, signs, plows, cameras, passes, and rest areas.
- Create independent radius, corridor, and statewide scopes. Narrow them by road or direction when the source identifies those fields.
- Track feed availability and the last successful fetch. Feed counts use all matching records, and closure summaries and calendar windows use all matching events.
- View native traffic camera stills and map markers, and use the briefing, report lookup, and GeoJSON actions in scripts.
- Start with a native dashboard and blueprints for closure notifications and report changes. Follow the installation guide for the Marketplace and manual routes.
