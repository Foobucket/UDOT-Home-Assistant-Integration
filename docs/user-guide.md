<!-- Copyright 2026 - Foobucket -->

# Use UDOT Utah

A scope is the area or route an integration entry monitors. Give each trip or place its own scope, then pick its entities when you set up a dashboard or automation. [Install UDOT Utah](installation.md) · [Read the overview](../README.md).

## Choose what to monitor

| Geographic coverage | Use it for | What to enter |
| --- | --- | --- |
| **Radius around a location** | Roads near home, work, or a destination | Set the center on the **Location** map, then enter the **Radius (km)**. The default radius is 50 km. |
| **Route corridor** | A commute, canyon road, or trip across several areas | Paste the route into **Corridor GeoJSON** and set **Corridor buffer (km)**. The default buffer is 2 km. |
| **Statewide** | Reports across Utah | Leave the road and direction filters blank for statewide coverage, or use them to focus on a particular highway. |

For a first commute scope, name it `Local roads`, center a 10 km radius on a familiar stretch of road, and enable **Traffic events**, **Current road conditions**, and **Traffic cameras**. Once you recognize the results, add filters if you want a narrower view.

- Use **Road filter** for a comma-separated list such as `I-15, SR-190`. Use **Direction filter** for a travel direction such as `northbound`. Reports with missing road or direction labels can still match.
- Turn off **Include records without location** to require a usable position or line. Leave it on if you want reports such as alerts that lack coordinates.
- Use **Enabled feeds** to choose which sources the scope follows. **Records per feed** defaults to 25 and limits the records shown individually.

**Corridor GeoJSON** accepts a `LineString`, `MultiLineString`, or a `Feature` or `FeatureCollection` containing lines. Enter coordinates as `[longitude, latitude]`. The example below is an approximate line in the Salt Lake Valley. Replace its points with coordinates along the road you actually drive.

```json
{
  "type": "LineString",
  "coordinates": [[-111.909, 40.762], [-111.901, 40.698], [-111.900, 40.637]]
}
```

To follow a second route, add **UDOT Utah** again from **Settings → Devices & services → Add integration**. To edit an existing scope, open its entry’s options, choose the coverage type, and select **Next** to change its settings. Scopes using the same key share downloads in one Home Assistant instance. Each applies its own filters and publishes its own states.

```mermaid
flowchart LR
    U[UDOT Traffic] --> F[Shared downloads]
    F --> R[Home radius]
    F --> C[Commute corridor]
    F --> S[Statewide view]
```

## Read the states

| State or report | How to interpret it |
| --- | --- |
| **Full closure reported** | At least one matching traffic event has an explicit full-closure flag set to true. |
| **High importance alert reported** | At least one matching public alert is flagged as high importance by UDOT. |
| A scheduled event | A report or restriction has a future published window. Check **Roadwork and restrictions** for the published dates. |
| **Matching records** is `0` | The feed worked and returned no records that match this scope. |
| **Feed available** is off | Home Assistant lacks a usable result for this feed. Treat its count and closure state as unknown. |
| A listed camera | UDOT lists the camera. Its picture depends on whether that particular view supplies a reachable, supported image. |

Counts and closure flags use all matching records even if **Records per feed** limits which reports you can open individually. Read a restriction window for the published schedule and **Full closure reported** for UDOT’s explicit closure flag.

**Last successful fetch** shows when Home Assistant downloaded a usable snapshot. Use the report’s own timestamp when you need to know when UDOT observed or updated it.

Weather readings come from individual stations. Plow markers show the most recent position UDOT reported, and rest-area stall counts describe capacity. To see UDOT’s traveler information directly, open the [UDOT Traffic map](https://www.udottraffic.utah.gov/map).

## Build a dashboard or automation

### Show your commute on a dashboard

1. Add an **Entities** card. In the card editor, select **Matching records**, **Feed available**, and **Full closure reported** from your scope’s Traffic events device.
2. Add a **Picture entity** card and select a camera view along the route.
3. Add a **Calendar** card and select **Roadwork and restrictions** to see explicitly dated windows for that scope.

Use this configuration to add a map with markers from all UDOT Utah scopes. [Home Assistant Map card](https://www.home-assistant.io/dashboards/map/).

```yaml
type: map
geo_location_sources:
  - udot_utah
```

### Get a notification when UDOT reports a closure

Use the [full closure notification blueprint](../blueprints/automation/udot_utah/closure-notification.yaml) to get a notification in Home Assistant. Select the **Full closure reported** summary on your scope’s Traffic events device. The blueprint runs on an off-to-on change and confirms availability and the closure flag in the current Events briefing. This avoids a duplicate notification when an outage ends and an already reported closure reappears.

If you build your own automation, set the state trigger’s **From** to off and **To** to on. Check **Feed available** for the same device before notifying. Use the published dates and lane details to interpret the reported closure. [Home Assistant state changed trigger](https://www.home-assistant.io/triggers/state/)

For an automation that reads a count aloud, check **Feed available** first and use a separate message when the source is unavailable.

## Get a briefing or export geometry

1. Open **Settings → Tools → Actions** and choose **Get traffic briefing**.
2. Select your **Scope**. Choose **Sources** to restrict the response to selected enabled feeds. Leave it unset for all enabled feeds. Set **Records per feed** if you want a shorter response.
3. Select **Perform action**. Under **Response**, check each feed’s health and match count. `omitted_records` counts the matches beyond the detail limit. [Home Assistant action tools](https://www.home-assistant.io/docs/tools/dev-tools/#performing-an-action).

In a script or automation, store the action response in a variable. Replace the example entity ID with an entity from the scope you want to query.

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

Later steps can read `traffic_briefing.sources`. To export geometry, choose **Get road report geometry** (`udot_utah.get_geojson`) and choose your scope and any source filter. It returns a GeoJSON FeatureCollection with `omitted` for features left out by the limits and `unavailable_feeds` for unavailable sources. Each response has a 1 MiB budget shared across the requested sources. Geometry is also capped at 30,000 positions in total. Both actions read the latest scoped results. [Action responses](https://www.home-assistant.io/docs/automation/action/#action-response-data) · [Config entry template function](https://www.home-assistant.io/template-functions/config_entry_id/)

### Look up a changed report

Listen for `udot_utah_report_changed` and filter on your scope’s `config_entry_id`. The payload carries `source` (`events` or `alerts`), `record_id`, and `change` (`added`, `updated`, or `removed`). The first healthy snapshot sets the starting point for comparison. A removal means a report that previously matched the scope is missing from a healthy UDOT feed.

For an added or updated report, pass the event fields to `udot_utah.get_report`. Check `is_available` and `found` before reading `record`. This lookup searches all matches, including records outside the individual entity limit.

```yaml
action: udot_utah.get_report
data:
  config_entry_id: "{{ trigger.event.data.config_entry_id }}"
  source: "{{ trigger.event.data.source }}"
  record_id: "{{ trigger.event.data.record_id }}"
response_variable: traffic_report
```

A scope emits up to 200 individual changes in one refresh. When the limit is exceeded, `udot_utah_report_changes_skipped` includes `config_entry_id` and the number `skipped`. Use a briefing to reconcile the current view if you rely on record-change automations.

## Data updates

On first setup, the scope becomes available as soon as the first enabled feed loads. Home Assistant fetches the remaining feeds in the background and can take a minute or two to populate them all. **Feed available** may show **Waiting for the first UDOT update** during this sweep. Let it finish automatically.

Home Assistant caches traffic events and alerts for two minutes and rest areas for 24 hours. Other feeds have their own cache intervals. These intervals govern requests from Home Assistant. UDOT sets the timing of its observations and reports. **Refresh traffic feeds** uses the same request budget as regular polling.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| **UDOT Utah doesn’t appear under Add integration** | Check for `custom_components/udot_utah/manifest.json` in the active configuration directory and restart Home Assistant. |
| **UDOT rejected the developer API key** | Verify the key in the UDOT Traffic account that issued it. To replace it, follow Home Assistant’s reauthentication prompt or reconfigure the existing entry. |
| **UDOT Traffic could not be reached** | Check the Home Assistant server’s network connection and see if other clients are using the same key. Then retry. |
| **An expected road or event is missing** | Check **Feed available** and compare with the UDOT Traffic map. Temporarily widen the radius or corridor buffer, or remove a road or direction filter to see what is filtering out the record. |
| **Feed available is on and Matching records is zero** | Check whether UDOT currently lists any reports for the roads in your scope. |
| **A camera has no image** | Open another camera in the scope and check whether the specific camera view is available on the UDOT website. Image availability varies by view. |
| **Home Assistant reports request throttling** | Allow a refresh cycle to recover. Check whether the same UDOT key is in use by other integrations, scripts, or Home Assistant instances. |

When reporting a problem, include your Home Assistant and UDOT Utah versions, the affected source or entity, and what you saw. Remove keys and private locations from anything you share. [Security and reporting guidance](../SECURITY.md).

## Use the included examples

**Dashboard.** Create a private dashboard in Home Assistant and paste the [Utah Traffic dashboard configuration](../dashboards/utah-traffic.yaml) into its raw configuration editor. It lists closure flags, alerts, feed counts, and reported locations for all loaded scopes. Add a camera or calendar card when a particular route needs its own view.

**Notifications.** To make an automation from either supplied blueprint, follow these steps.

1. Copy the [full closure notification](../blueprints/automation/udot_utah/closure-notification.yaml) or [record changes](../blueprints/automation/udot_utah/record-changes.yaml) YAML into `blueprints/automation/udot_utah` under your Home Assistant configuration directory.
2. Reload automations, then go to **Settings → Automations & scenes → Blueprints** and create an automation from that blueprint. [Using blueprints](https://www.home-assistant.io/docs/automation/using_blueprints/)
3. For a closure notification, select the **Full closure reported** summary. For record changes, pick your scope, feed, and change, then choose what to do under **Actions**.
