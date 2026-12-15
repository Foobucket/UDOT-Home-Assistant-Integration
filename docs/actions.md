<!-- Copyright 2026 - Foobucket -->

# Traffic actions and record changes

[Overview](../README.md) · [Install](installation.md) · [User guide](user-guide.md) · [Compare](utah-comparison.md) · **Action reference**

Use a [briefing](#get-a-traffic-briefing) for counts and report details, [GeoJSON](#export-road-report-geometry) for a map, or a [report lookup](#look-up-one-traffic-report) when an [event](#record-change-events) gives you an ID.

All three actions read a loaded scope’s cached reports, including matches beyond its **Records per feed** entity setting. They require `config_entry_id`, shown as **Scope** in **Settings → Tools → Actions**. In YAML, you can get that ID from an entity in the scope. A script or automation should save the response with `response_variable`. [Get started with a briefing](user-guide.md#get-a-briefing-or-export-geometry) · [Home Assistant action responses](https://www.home-assistant.io/docs/automation/action/#action-response-data) · [Config entry ID template function](https://www.home-assistant.io/template-functions/config_entry_id/)

> [!NOTE]
> Administrators and automations running in Home Assistant’s system context can call these actions. Scripts run with a user’s context use that user’s permissions. The scope must be loaded with data, and requests can use only the feeds enabled for that scope.

## Get a traffic briefing

**Get traffic briefing** is `udot_utah.get_briefing` in YAML. Omit `sources` for all enabled feeds or list the feeds you want. `limit` accepts 1–200 report details **per feed** and defaults to 30. The response has `generated_at` in UTC and a `sources` object keyed by feed.

| Field on each feed | Meaning |
| --- | --- |
| `is_available` | Whether the feed has a complete usable result. |
| `last_success` and `error` | The time of the last complete fetch and a status message when available. |
| `matching_records` | The total number of reports that match your scope. |
| `selected_records` | The number selected for individual entities by your scope’s setting. |
| `omitted_records` | Matches whose details did not fit the request’s record or response size limits. |
| `records` | The included details, with `id`, `title`, `roadway`, `direction`, `attributes`, and `measurement_units` when applicable. |

For a healthy feed, `matching_records: 0` means no reports match. An unavailable feed returns null counts and an empty `records` list. A healthy Traffic events feed also includes `event_phases`, the counts by published schedule phase, and `is_full_closure_reported`, which may be null when the closure flag is unknown.

Individual traffic events and public alerts have `phase` and `published_windows`. Each window contains `title`, `start` and `end`. The phase can be `within_published_window`, `scheduled`, `past_published_window`, or `unknown`. Use the phase to read the reported timing and the flag or lane details to read the reported impact.

When a report contains a known measurement, `measurement_units` names the unit for its field in `attributes`. A US customary scope can return `attributes.air_temperature: 32` with `measurement_units.air_temperature: °F`. A metric scope returns the same observation as `0` and `°C`. A sensor’s individual display preference applies only to that sensor. In an automation, read the value and its unit together, especially if the scope follows Home Assistant.

Temperatures, wind speeds, visibility, elevation, and vehicle restrictions follow the scope’s unit choice. In a traffic event report, a 12-foot width limit appears under `attributes.restrictions.width`, with `"restrictions.width": "ft"` in `measurement_units`. A metric scope reports that width in meters. Weight limits use `short ton` in US customary scopes and `t` (metric tonnes) in metric scopes. Humidity stays in percent. UDOT advisories and readings without a known unit stay as reported. [Choose scope units](user-guide.md#choose-your-units) · [UDOT event fields](https://www.udottraffic.utah.gov/help/endpoint/event)

## Export road report geometry

**Get road reports as GeoJSON** is `udot_utah.get_geojson` in YAML. Omit `sources` for all enabled feeds. **Maximum map features** (`limit`) accepts 1–1,500 features **across all selected feeds** and defaults to 350. `include_plow_trails` and `include_detours` are both false by default. In the action editor, choose **Include reported plow trails** or **Include reported detours** to add those lines where UDOT supplies them for a matching report.

```yaml
action: udot_utah.get_geojson
data:
  config_entry_id: "{{ config_entry_id('binary_sensor.commute_full_closure_reported') }}"
  sources:
    - events
    - roadconditions
  limit: 150
  include_detours: true
response_variable: road_map
```

The response is a GeoJSON `FeatureCollection`. Each feature is a complete `Point`, `LineString`, or `MultiLineString` with decimal-degree coordinates in `[longitude, latitude]` order. Features carry `source`, `title`, `roadway`, and `direction` in `properties`. A plow’s latest published fix is a point with `geometry_role: reported_position`. Optional lines carry `reported_trail` or `reported_detour`.

The export takes one candidate per feed in turn, giving primary features priority over extra trail or detour lines. `omitted` counts otherwise eligible features skipped by the limits. `unavailable_feeds` lists sources without a complete usable result. Reports with no exportable geometry contribute no candidate. Each action response is bounded to 1 MiB. The geometry export has a further limit of 30,000 positions and skips a feature if the whole feature cannot fit.

## Look up one traffic report

**Get traffic report** is `udot_utah.get_report` in YAML. Supply `source` and the report’s `record_id` as a string or integer of up to 256 characters. Use the ID from a briefing or change event. Keep IDs as text to preserve leading zeros and long numbers. The report title comes from UDOT and can be longer than the [entity name](entities.md).

The response includes `source`, `record_id`, `is_available`, `found`, and `record`. Check both `is_available` and `found` before reading `record`. The record uses the same detail fields and measurement units as a briefing. A report may have left your scope since the last change event. A missing or unavailable record has `record: null`. If one report exceeds the response size limit, the result preserves its ID and title and sets `details_omitted: true`.

## Record change events

The `udot_utah_report_changed` event covers **Traffic events** and **Public alerts**. The first complete response for each feed establishes a baseline, and timestamp-only edits send no event. Filter on your scope’s `config_entry_id` and read `source`, `record_id`, `change`, `title`, `roadway`, `direction`, and the published `is_full_closure` or `high_importance` flag. A flag can be null when unknown.

| `change` | What happened |
| --- | --- |
| `added` | The report entered or re-entered the scope. |
| `updated` | The monitored report changed. |
| `left_scope` | UDOT still lists the report. Its location or contents now fall outside the scope or its filters. |
| `removed` | UDOT stopped listing a report that was still in the scope. |

For an added or updated report, use the event fields in a lookup. For `left_scope` or `removed`, use the last known details in the event.

```yaml
action: udot_utah.get_report
data:
  config_entry_id: "{{ trigger.event.data.config_entry_id }}"
  source: "{{ trigger.event.data.source }}"
  record_id: "{{ trigger.event.data.record_id }}"
response_variable: traffic_report
```

The blueprint shows **Entered the scope**, **Report changed**, **Left the scope**, and **Removed by UDOT**. The event values in YAML are the keys in the table above.

A scope emits up to 200 individual changes across both feeds per refresh. If more changes occurred, `udot_utah_report_changes_skipped` includes the `config_entry_id` and `skipped` count. Take a fresh briefing from the loaded scope to reconcile what it currently contains.

## Feed keys

| Key | Feed |
| --- | --- |
| `events` | Traffic events |
| `alerts` | Public alerts |
| `roadconditions` | Current road conditions |
| `weatherstations` | Road weather stations |
| `cameras` | Traffic cameras |
| `messagesigns` | Overhead message signs |
| `snowplows` | Snowplow locations |
| `forecast` | Forecast road conditions |
| `mountainpasses` | Mountain passes |
| `restareas` | Rest areas |
