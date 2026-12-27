<!-- Copyright 2026 - Foobucket -->

# Traffic actions and record changes

[Overview](../README.md) · [Install](installation.md) · [User guide](user-guide.md) · [Compare](utah-comparison.md) · **Action reference**

Use a [briefing](#get-a-traffic-briefing) for counts and report details, [GeoJSON](#export-road-report-geometry) for a map, or a [report lookup](#look-up-one-traffic-report) when an [event](#record-change-events) gives you an ID.

For a quick departure check, use [Get trip summary](#get-a-trip-summary). You can also [compare trips](#compare-trips) and [read the road forecast](#get-a-road-forecast).

All six actions use cached data from loaded scopes. They include matches beyond **Records per feed**. Select **Scope** in **Settings → Tools → Actions** or supply `config_entry_id` in YAML. **Compare trips** accepts two to four trip pickers or a list of IDs. Save results with `response_variable` in a script or automation. [Action responses](https://www.home-assistant.io/docs/automation/action/#action-response-data) · [Config entry ID template function](https://www.home-assistant.io/template-functions/config_entry_id/)

> [!NOTE]
> Administrators and automations running in Home Assistant’s system context can call these actions. Scripts run with a user’s context use that user’s permissions. The scope must be loaded with data, and requests can use only the feeds enabled for that scope.

## Get a trip summary

**Get trip summary** (`udot_utah.get_trip_summary`) returns a short spoken `summary`, a `sources` section with counts and schedules, and a [winter](winter.md) section for recent observations. Replace the example entity with one from your scope.

```yaml
action: udot_utah.get_trip_summary
data:
  config_entry_id: "{{ config_entry_id('binary_sensor.commute_full_closure_reported') }}"
  sources: [events, alerts, weatherstations]
  language: en
  departure: "{{ (now() + timedelta(minutes=30)).isoformat() }}"
response_variable: trip
```

Omit `sources` for every enabled feed. The summary language is `en` by default or `es` for Spanish. Omit `departure` to check now. For a scheduled drive, include a UTC offset so a time during a clock change is unambiguous. The response gives `generated_at` for the request and `evaluated_at` for the schedule check. Weather describes recent reports at request time.

Check each feed’s `status` before using its counts. Only `complete` has an authoritative `matching_records` value. Both `incomplete` and `unavailable` return a null count. For **Traffic events**, read `trip.sources.events.full_closures` on a complete response.

| Field | How to use it |
| --- | --- |
| `total` | Count explicit full-closure reports across every match. A report with several windows counts once. |
| `within_published_window`, `scheduled`, `past_published_window`, `unknown` | Break the total down by timing. A window includes its start and excludes its end. |
| `unknown_flags` | Count events without a confirmed true or false closure flag. These are outside the total. |
| `next_start`, `next_record_id` | Find the soonest known future start, even for a report with another window in progress. |
| `records` | Read up to 12 closure details. Current windows come first, then uncertain timing, future starts and elapsed windows. |
| `omitted_details` | See how many more closures contributed to the totals. |

Each detail includes a report ID, road, direction, location, lane and restriction text when supplied, timing, next boundary and update time. Use **Get traffic report** for more detail. A scheduled end, a withdrawn flag or a missing report cannot confirm that the road reopened.

## Compare departure windows

Add `duration_minutes` or `offsets` to request a `plan` alongside a summary. On **Get trip summary**, `record_id` alone also requests a plan. It checks the specified report at the base departure using the trip’s saved duration, or a single instant if no duration is set. Omit all three fields to keep the original single-instant response without a plan. [Worked example](departures.md)

```yaml
action: udot_utah.get_trip_summary
data:
  config_entry_id: "{{ config_entry_id('sensor.commute_matching_events') }}"
  duration_minutes: 35
  offsets: [0, 15, 30]
response_variable: drive
```

| Input | Meaning |
| --- | --- |
| `duration_minutes` | A whole number from 1 to 720, or 0 for an instant. If you pass only offsets, each trip uses its saved duration or 0. |
| `offsets` | One to three distinct whole minutes from 0 to 720 after the base departure. Use 0 to include the base time. Defaults to just the base when a duration is supplied. |
| `record_id` | Optional on a single trip. Check one event against all choices even if the detail list is full. Keep leading zeros in quoted IDs. |

Check `drive.plan.status` first. Only `complete` supports a count. Other states are `disabled`, `incomplete` and `unavailable`. Each item in `drive.plan.choices` contains the departure, end, overlapping full-closure count (`overlaps`), `unknown_timing`, `unknown_flags`, the next boundary and its type, up to eight `records` and `omitted_details`. If you requested an ID, `requested_overlap` indicates whether it has a known overlap. A negative result cannot rule out a report with unknown timing.

Each record identifies the first relevant posted window. Its `overlap_seconds` covers all intersecting intervals on that report, with duplicates and overlapping minutes counted once. For a zero-minute check the report can match with zero seconds. `trips` lists participating entry IDs, or null if any participating trip lacks complete event coverage. The adjacent `evidence` section includes up to five selected reports per supported feed. Use `get_report` for full detail. No extra downloads occur.

## Compare trips

**Compare trips** (`udot_utah.compare_trips`) checks two to four distinct saved scopes at the same time. In the action editor, choose **Trip 1** and **Trip 2**, then any additional trips. Leave **Scopes** blank when using the pickers. YAML can still use `config_entry_ids`. Use one method per call. The optional language, departure, duration and offsets apply to all selected trips. Each plan is under `comparison.trips[entry_id].plan`.

```yaml
action: udot_utah.compare_trips
data:
  config_entry_ids:
    - "{{ config_entry_id('sensor.canyon_matching_events') }}"
    - "{{ config_entry_id('sensor.valley_matching_events') }}"
response_variable: comparison
```

Read `comparison.trips[entry_id]` for each summary. Each scope keeps its own units. `shared_events` counts each event ID found on at least two trips once. `unique_events[entry_id]` counts IDs found only on that trip. Both fields are null when any trip lacks complete **Traffic events** coverage.

If two trips share a construction report and only the first trip has a crash, the shared count is one. The unique counts are one for the first trip and zero for the second. With three or four trips, a shared event can affect just two of them. Compare the reports themselves before choosing a route. The integration does not estimate travel time or rank route safety. [Automation example](recipes.md#compare-routes-in-an-automation)

## Get a road forecast

**Get road forecast** (`udot_utah.get_forecast`) returns `is_available`, `segments` and `omitted_segments`. Choose a scope with **Forecast road conditions** enabled. To inspect one segment, also set `record_id`. The default `limit` is 100 periods across all segments. You can request 1–200 periods, with up to 50 segments per response.

Each segment includes its ID, roadway, reported update time, ordered `periods` and `omitted_periods`. `first_yellow_or_red` is the zero-based index of the first such condition in the returned periods, or null. [Read a forecast in an automation](winter.md#read-the-forecast).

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

The response includes `unmapped` for matches without usable primary geometry. `omitted` counts eligible features held back by size or count limits. A point and its detour are separate features.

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

## Traffic changes

Use `udot_utah_traffic_change` for changes to individual closures, reports, clocks and feed health. This event works alongside the original [record change event](#record-change-events). [Use a blueprint or build an automation](automations.md).

| `kind` | Meaning |
| --- | --- |
| `closure_reported`, `closure_escalated` | A new closure report arrived, or a matched report gained a true full-closure flag. |
| `closure_updated`, `closure_withdrawn` | A closure report changed, or its flag explicitly changed to false. |
| `schedule_changed`, `window_started`, `window_ended` | An event or alert’s dates changed, or the clock crossed a published boundary. |
| `priority_raised`, `priority_lowered` | An existing alert gained or lost a high-importance designation. |
| `added`, `updated`, `stale` | Other report arrivals, edits and observations that cease to qualify as recent. |
| `removed`, `left_scope` | An event or alert disappeared from the statewide data or moved outside your filters. |
| `feed_failed`, `feed_recovered` | The feed lost or regained complete coverage. |
| `overflow` | More than 200 changes occurred in one evaluation. Read `skipped` and request a new summary. |

The first complete snapshot is silent. After an outage, `after_gap` identifies changes detected on recovery. Times indicate when Home Assistant evaluated the evidence. The event includes `schema_version`, `config_entry_id`, `source`, `record_id`, `kind`, `phase`, `previous_flag`, `current_flag`, `evaluated_at`, `updated_at` and `skipped`. Flags apply to full closures for events and high importance for alerts. A null field means the value was unavailable or inapplicable.

One change per report takes precedence in each evaluation. New closures, escalations and raised priorities go first. Feed health covers all feeds. Record changes cover events, alerts, road conditions, signs, forecasts, stations, passes and plows. A feed change or overflow can have no record ID.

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
