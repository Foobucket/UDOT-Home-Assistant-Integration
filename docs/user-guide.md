<!-- Copyright 2026 - Foobucket -->

# Use UDOT Utah

[Overview](../README.md) · [Install](installation.md) · **User guide** · [Entity reference](entities.md) · [Compare](utah-comparison.md) · [Action reference](actions.md)

A scope is a place or route you follow in Home Assistant. Use one scope for roads near home, another for your commute, and a statewide scope if you want an overview of Utah.

[Choose a scope](#choose-what-to-monitor) · [Units](#choose-your-units) · [Read conditions](#read-the-states) · [Build a dashboard or automation](#build-a-dashboard-or-automation) · [Troubleshooting](#troubleshooting)

[Route editor](routes.md) · [Dashboards](dashboards.md) · [Personal alerts](notifications.md) · [Winter travel](winter.md) · [Cameras](cameras.md) · [Automations](automations.md)

## Choose what to monitor

| Geographic coverage | What to set |
| --- | --- |
| **Radius around a location** | Place the **Location** pin near home, work, or a destination. Enter the radius in the units shown. A new US customary scope starts at 30 miles. |
| **Route corridor** | Paste a line along your commute or canyon road into **Corridor GeoJSON**. Enter the buffer on each side of the line. A new US customary corridor starts at 1 mile on each side. |
| **Statewide** | Keep all of Utah in scope. Set **Location** to rank reports by distance. It defaults to your Home Assistant home location. |

For a first scope, name it `Local roads` and place a 6-mile radius around a familiar stretch of I‑15. New scopes start with **Traffic events**, **Public alerts**, **Current road conditions**, and **Traffic cameras**. Change **Enabled feeds** or add filters in scope options after reviewing the results.

- **Road filter** accepts comma-separated route numbers and road names such as `I-15, Legacy Parkway`. **Direction filter** applies to traffic events and overhead message signs. A record with missing road or applicable direction information can still match the other filters. Clear the road filter and choose **All directions** to remove both filters.
- **Include records without location** lets reports with no usable point or line, such as some public alerts, pass the geographic filter. Turn it off if you want geographically located reports only.
- **Records per feed** starts at five. Radius and statewide scopes rank individual reports by distance to the chosen location. A corridor ranks them by their nearest distance to the full route. A reported road segment can match when its line crosses the scope. Matching counts, calendars, and actions can include records beyond the individual entity limit.

### Set up a route corridor

Paste a GeoJSON `LineString`, `MultiLineString`, or a `Feature` or `FeatureCollection` containing lines. Use `[longitude, latitude]` pairs and keep the input to at most 5,000 positions, 50 lines, and 200,000 characters. This approximate Salt Lake Valley line shows the format. Replace its coordinates with points along your route.

```json
{
  "type": "LineString",
  "coordinates": [[-111.909, 40.762], [-111.901, 40.698], [-111.900, 40.637]]
}
```

![Salt Lake Valley roads within a 6-mile radius of I-15 at 3300 South and within a 1-mile buffer along the sample route](assets/scope-atlas.svg)

Road centerlines from the U.S. Census Bureau. [2024 TIGER/Line roads](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html)

To follow a second route, go to **Settings → Devices & services → Add integration** and add **UDOT Utah** again. To edit a scope, open its entry’s options, choose the coverage type, and select **Next**. Each scope uses its own filters and publishes its own states. Scopes that use the same key share downloads on the same Home Assistant instance.

## Choose your units

In **Settings → Devices & services → UDOT Utah**, open the scope’s options. Pick a **Unit system**, continue to the coverage form, and save.

| Choice | What the scope uses |
| --- | --- |
| **Follow Home Assistant** | The unit system under **Settings → System → General**. New scopes start here. If you change the home setting later, the scope follows it. US customary is the fallback when the setting is unavailable. |
| **US customary** | Miles for distances and visibility, feet for elevation and clearance, °F for temperature, and mph for wind and speed limits. |
| **Metric** | Kilometers for distances and visibility, meters for elevation and clearance, °C for temperature, and km/h for wind and speed limits. |

US customary radii accept 0.05 to 625 miles. Corridor buffers accept 0.05 to 65 miles on each side. An existing 6-mile radius still covers the same roads after a unit change. The options form shows the converted distance. To change which roads are included, edit the distance itself. Newly created metric scopes start at a 50 km radius or a 2 km corridor buffer. Scopes created before 1.3 keep US customary units until you choose another setting. [Home Assistant home settings](https://www.home-assistant.io/docs/configuration/basic/)

## Read the states

Start with **Feed available** and **Last successful update** on the device for your chosen feed and scope. Then check the count and individual reports. Count names reflect the feed, such as **Matching events**, **Matching cameras**, and **Matching stations**. [All devices and entities](entities.md)

| State or report | What it tells you |
| --- | --- |
| **Full closure reported** | At least one matching traffic event has UDOT’s explicit full-closure flag. Check the event’s date window and lane details before using the flag to make a travel decision. |
| **High-importance alert reported** | At least one matching public alert carries UDOT’s high-importance flag. |
| **Events in scope** | At least one traffic event matches. A report can describe a delay or roadwork without a full closure. |
| **Matching events** is `0` | A complete traffic events feed has no matches for your scope and filters. |
| **Feed available** is off | Home Assistant lacks a complete usable result for this feed. Treat current counts and flags as unknown. |
| A dated roadwork or alert report | **Roadwork and restrictions** and **Alert schedule** show the explicit date ranges UDOT supplies. A future window can appear before the work or alert begins. |
| A listed camera | UDOT published a camera record. Each view’s still image depends on UDOT making that view available. |

**Last successful update** is when Home Assistant last received a complete feed. Use a report’s own observation or update timestamp to tell when UDOT recorded it. Weather readings come from individual stations. Forecasts describe expected conditions and may include a reason. A plow marker shows its latest reported position. Rest-area stall counts describe capacity.

Map markers measure distance from your Home Assistant home. Station sensors and report details use the scope’s units. For example, a station reporting **32 °F** appears as **0 °C** in a metric scope. If you set a unit directly on an individual sensor, Home Assistant keeps that choice for the sensor. Relative humidity stays in percent. UDOT reports mountain-pass elevation in feet and visibility in miles. A metric scope converts these to meters and kilometers. The integration also recognizes UDOT’s units for dew point and subsurface temperature. If a field has no documented unit, the integration preserves its value. Written advisories and posted mile markers keep their original wording. [Units in action responses](actions.md#get-a-traffic-briefing)

> [!NOTE]
> A partially readable feed can leave a previously selected text report visible with `data_status: incomplete`. Current counts, closure flags, calendars, and report-change notifications require a complete feed. A transport outage makes current reports unavailable. Compare trip-critical reports with the provider’s current information. [UDOT Traffic map](https://www.udottraffic.utah.gov/map)

## Build a dashboard or automation

### Show your commute on a dashboard

1. Add an **Entities** card and select **Matching events**, **Feed available**, and **Full closure reported** from your scope’s Traffic events device.
2. Add a **Picture entity** card and select a camera view along the route. The card fetches a still image on demand. Open the camera for a larger view that checks for a new snapshot about every 30 seconds while it is open. These are periodic photos. If a download is delayed or fails, the last photo can stay visible. Check the timestamp on the image before relying on it.
3. Add a **Calendar** card and select **Roadwork and restrictions** or **Alert schedule** for dated reports. Enable any additional map markers or optional readings from the relevant feed device’s entity list.

To put reported locations on a map, add the configuration below. This map includes marker entities from every UDOT Utah scope. Traffic event markers are enabled by default. To focus on one trip, add individual entities from its scope to your other cards. [Home Assistant Map card](https://www.home-assistant.io/dashboards/map/)

```yaml
type: map
geo_location_sources:
  - udot_utah
```

### Get a notification when UDOT reports a closure

Use the [full closure notification blueprint](../blueprints/automation/udot_utah/closure-notification.yaml) ([setup steps](#use-the-included-examples)) and select **Full closure reported** from your scope’s Traffic events device. It sends a Home Assistant notification when the flag changes from off to on and the current Traffic events briefing confirms a healthy feed and the closure flag. Recovery from an unavailable state alone does not trigger the notification.

For your own automation, set the state trigger’s **From** to off and **To** to on. Check **Feed available** on the same device before notifying. If an automation reads a traffic count aloud, give it a separate message for an unavailable feed. [Home Assistant state changed trigger](https://www.home-assistant.io/triggers/state/)

## Get a briefing or export geometry

1. In **Settings → Tools → Actions**, choose **Get traffic briefing** and select a **Scope**.
2. Use **Enabled feeds** to limit the response to particular enabled feeds, or leave the field blank for all enabled feeds. Set **Records per feed** to control how many report details are returned.
3. Select **Perform action**. In the response, check each feed’s availability and matching count before using its reports. [Home Assistant action tools](https://www.home-assistant.io/docs/tools/dev-tools/#performing-an-action)

For a script or automation, replace the example entity ID with an entity from your scope. Later steps can read `traffic_briefing.sources`.

```yaml
action: udot_utah.get_briefing
data:
  config_entry_id: "{{ config_entry_id('binary_sensor.commute_full_closure_reported') }}"
  sources:
    - events
    - roadconditions
  limit: 10
response_variable: traffic_briefing
```

Choose **Get road reports as GeoJSON** to export matching points and road lines. **Maximum map features** sets the total limit across all selected feeds. Add the optional plow trails or detours if your map needs them. The actions can read all matching reports from the scope’s cache. [Action permissions, response fields, and limits](actions.md)

### Look up a changed report

The [record changes blueprint](../blueprints/automation/udot_utah/record-changes.yaml) lets you choose a scope, the Traffic events or Public alerts feed, and a change. For a custom automation, subscribe to `udot_utah_report_changed` and filter by your scope’s `config_entry_id`. Use the event’s `source` and `record_id` with **Get traffic report** for added or updated reports. Read the event itself for the last known details of a report that left. [Record change meanings and lookup example](actions.md#record-change-events)

## Data updates

The scope becomes available when the first enabled feed loads. The remaining feeds load in the background. Give them a minute or two on a first setup. **Feed available** may show **Waiting for the first UDOT update** in the meantime.

| Feeds | Local cache interval |
| --- | --- |
| Traffic events and public alerts | 2 minutes |
| Overhead message signs and snowplow locations | 3 minutes |
| Current road conditions and road weather stations | 5 minutes |
| Forecast road conditions and mountain passes | 10 minutes |
| Traffic camera listings | 15 minutes |
| Rest areas | 24 hours |

These intervals apply to Home Assistant downloads. UDOT publishes its reports on its own schedule. **Refresh traffic feeds** reuses a result fetched in the past 30 seconds, and all keys on one Home Assistant instance share a paced request queue. The queue rotates across active keys. UDOT can pause it with a retry delay, including delays longer than 15 minutes. The defensive ceiling is seven days. Multiple keys and retries can lengthen the intervals above.

## Troubleshooting

Start with the [step-by-step checks](recipes.md#find-the-problem). If you download diagnostics, `gateway.sources` includes per-feed HTTP starts and cache hits for the current shared connection. `last_body_bytes` and `last_download_ms` refer to the last full response body received. A fast download can still contain an old observation. Check the source timestamp separately.

When a departure reminder is approaching, due closure, alert, weather and road feeds can move ahead of camera metadata and other less urgent requests. A reminder never forces an early download or bypasses a provider pause.

- **Missing sidebar or card.** Enable the panel in the scope’s options, then refresh the browser. The sidebar is for administrators. [Fix a missing card](dashboards.md#when-a-card-is-missing)
- **Cannot save a trip.** Refresh the editor after someone else saves changes. Check that the favorite count fits the record limit and numeric mileposts specify a single road. [Route editor](routes.md)
- **Zone unavailable.** Check **Settings → System → Repairs**. Restore the zone or edit the scope and choose a working zone or a fixed center. Reload the entry.
- **Missed alert.** Start with the profile’s recent decisions. Check the schedule, permission to send to the destination and source health. [Notification checks](notifications.md#check-a-missing-notification)
- **Slow updates.** Download diagnostics for the scope. A positive `provider_pause_remaining_s` means UDOT has asked for a delay. A nonzero `waiting_requests` means local work is queued. Scopes can share a key. Five distinct keys with all feeds enabled exceed the nominal request budget.

| Symptom | What to check |
| --- | --- |
| **UDOT Utah doesn’t appear under Add integration** | Verify that `custom_components/udot_utah/manifest.json` is in the active configuration directory, then restart Home Assistant. [Installation](installation.md) |
| **UDOT rejected the API key** | Follow the repair prompt once to update every scope sharing the rejected key. To give only one scope another valid key, open **Reconfigure** and leave **Also update other scopes that use the current key** off. |
| **Home Assistant couldn’t verify the key** | Check the Home Assistant server’s internet connection and whether UDOT Traffic is reachable. Retry once the connection recovers. |
| **A road or event is missing** | Check **Feed available** and compare with UDOT’s map. Try widening the radius or corridor buffer or clearing a road or direction filter. If the match count is higher than the number of entities, raise **Records per feed** or use a briefing. |
| **A report matches, but it has no marker** | Check whether the record has a usable location and whether its marker entity is enabled on the feed device. |
| **A camera has no image** | Open a second camera and check the original view on UDOT’s website. Image availability varies by view. |
| **Home Assistant reports request throttling** | Give the queue time to recover. Check whether other integrations, scripts, or Home Assistant instances use the same key. |

When reporting an issue, include your Home Assistant and UDOT Utah versions, the affected feed or entity, and what happened. Remove developer keys and private locations from anything you share. [Security and reporting guidance](../SECURITY.md)

## Use the included examples

If you copied a dashboard or blueprint from a previous version, update your copy to pick up the new labels and outage handling. Back up any edits you made first.

**Dashboard.** Create a dedicated Home Assistant dashboard and paste the [Utah Traffic dashboard configuration](../dashboards/utah-traffic.yaml) into its raw configuration editor. The **Trip overview** shows flags, counts, and a map across loaded scopes. If a feed fails, its row shows **Unavailable**. **Selected** counts records chosen for individual display. A single selected station can supply several readings.

**Automations.** Copy the [full closure notification](../blueprints/automation/udot_utah/closure-notification.yaml) or [record changes](../blueprints/automation/udot_utah/record-changes.yaml) YAML into `blueprints/automation/udot_utah/` under your Home Assistant configuration directory. Reload automations, then go to **Settings → Automations & scenes → Blueprints** and create an automation. For closure notifications, select your scope’s **Full closure reported** summary. For record changes, select the scope, feed, and change, then set what should happen under **Actions**. [Home Assistant blueprints](https://www.home-assistant.io/docs/automation/using_blueprints/)
