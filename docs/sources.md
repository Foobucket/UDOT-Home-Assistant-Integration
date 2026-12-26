<!-- Copyright 2026 - Foobucket -->

# UDOT data sources

[Overview](../README.md) · [Install and request a key](installation.md) · [Entity reference](entities.md) · [Action and event fields](reference.md)

**Provider:** Utah Department of Transportation · **Contract review:** December 23, 2026 · [API documentation](https://udottraffic.utah.gov/developers/doc) · [Traffic map](https://udottraffic.utah.gov/)

## Use and attribution

Use a developer key issued for your intended use. Review the terms shown during registration and any conditions attached to your approval. UDOT documents a limit of ten API calls per 60 seconds. The integration spaces metadata requests and reuses cached results when scopes share a key. Other applications or installations using that key can still consume the allowance.

The [MIT license](../LICENSE) covers the integration code. UDOT supplies the reports and camera imagery. The reviewed API pages describe access to these resources. They do not establish a general right to archive, redistribute, sell or relicense them. Keep the provider attribution visible. Check with [UDOT](https://connect.udot.utah.gov/public/) before publishing a dashboard, forwarding images outside the household or using the data commercially. The sample records below are invented.

## Feed register

The integration reads JSON over HTTPS from `www.udottraffic.utah.gov`. The interval is the normal local cache lifetime. An outage, provider pause or another pending feed can delay a request. The source update time can be much older than the most recent download.

During a departure reminder window, due event, alert, road condition, weather, pass and forecast requests can start ahead of other feeds on the same key. The normal intervals and shared request limit still apply. A duplicate field in a JSON object makes that response unusable because one value could silently replace another. Check **Feed available** before interpreting a count.

| Provider documentation | Key and request path | Cache | Fields and limitations |
| --- | --- | --- | --- |
| [Events](https://udottraffic.utah.gov/help/endpoint/event) | `events`<br>`/api/v2/get/event` | 2 min | `IsFullClosure` is separate from lanes, severity and posted times. Explicit dated traffic restrictions take priority. Unresolved recurrence stays unknown. `MPStart` and `MPEnd` are posted references. |
| [Alerts](https://udottraffic.utah.gov/help/endpoint/alerts) | `alerts`<br>`/api/v2/get/alerts` | 2 min | `HighImportance`, `Regions` and `StartTime` / `EndTime` describe the notice. A region label supplies no point on a map. `SendNotification` cannot enable personal delivery. |
| [Current conditions](https://udottraffic.utah.gov/help/endpoint/roadconditions) | `roadconditions`<br>`/api/v3/get/roadconditions` | 5 min | `RoadCondition`, `WeatherCondition`, restrictions and the reported segment line. One report may cover a long stretch. |
| [Weather stations](https://udottraffic.utah.gov/help/endpoint/weatherstations) | `weatherstations`<br>`/api/v2/get/weatherstations` | 5 min | Air and surface temperature, relative humidity, average wind, gust and `LastUpdated`. Surface status and precipitation are descriptive. |
| [Cameras](https://udottraffic.utah.gov/help/endpoint/cameras) | `cameras`<br>`/api/v2/get/cameras` | 15 min | The cache covers metadata. Each selected view needs its own ID. A view may be disabled. A successful image request establishes retrieval time only. |
| [Overhead signs](https://udottraffic.utah.gov/help/endpoint/messagesigns) | `messagesigns`<br>`/api/v2/get/messagesigns` | 3 min | The sensor combines `Messages` in order and removes display tags. A valid empty list means no posted message. |
| [Snowplows](https://udottraffic.utah.gov/help/endpoint/servicevehicles) | `snowplows`<br>`/api/v2/get/servicevehicles` | 3 min | Latitude and longitude describe a fix. `Bearing` describes direction. A trail can be older. Neither establishes active plowing. |
| [Forecast conditions](https://udottraffic.utah.gov/help/endpoint/futuredrivingconditions) | `forecast`<br>`/api/v2/get/futuredrivingconditions` | 10 min | Preserve `ForecastInfo` order. Pair `Timeframe`, `Condition` and `ConditionReason` with the source update. Relative periods have no invented arrival time. |
| [Mountain passes](https://udottraffic.utah.gov/help/endpoint/mountainpasses) | `mountainpasses`<br>`/api/v2/get/mountainpasses` | 10 min | Elevation, visibility, wind, temperatures and descriptive conditions where supplied. The published table does not guarantee an update timestamp. Undated reports cannot contribute to recent extrema. |
| [Rest areas](https://udottraffic.utah.gov/help/endpoint/restareas) | `restareas`<br>`/api/v2/get/restareas` | 24 hr | `Location`, `CarStalls` and `TruckStalls` describe the site and reported capacity. Current vacancies are unknown. |

## Field names and units

- **Identity.** The parser maps `ID` and `Id` to `id`. A missing ID requires both `SourceId` and a namespace from `Source` or `Organization`. Leading zeroes in strings survive. Ambiguous duplicate identities cannot establish a removal. The source’s separate `MountainPassId` does not replace the record ID.
- **Wind.** The pass table lists `WindSpeed` and `WindGust`. The station table lists `WindSpeedAvg` and `WindSpeedGust`. Pass records accept either spelling. A valid long-form measurement wins, including zero. Otherwise the parser uses the shorter spelling. Conflicting usable readings contribute to a private count. The pass entity suffixes remain `wind_speed` and `wind_gust`.
- **Measurements.** UDOT labels station temperatures in °F and wind in mph. The [map](https://udottraffic.utah.gov/) supplies display conventions for bare pass measurements, including feet for elevation and miles for visibility. Supported explicit unit suffixes take precedence. Humidity uses percent. Bare snowfall rates and ambiguous descriptions stay as supplied. Numeric thresholds use confirmed readings. [Unit behavior](actions.md#get-a-traffic-briefing)
- **Schedules.** UDOT documents Unix seconds. The parser also handles millisecond exports. Missing or nonpositive timestamps give no usable time. Intervals require ordered endpoints. A published interval cannot prove actual lane availability.
- **Geometry.** An encoded line can describe the segment, an optional detour or a plow trail. The integration keeps these separate. An event with two distinct valid endpoints can supply a fallback segment. No comparable mileage is inferred for another feed.
- **Completeness.** A text entity can display retained details with `data_status: incomplete`. Aggregates and changes wait for complete evidence. Numeric zero and explicit false are distinct from missing values. URL, credential and encoded geometry fields are excluded from textual action details.

## Example input records

Each key below identifies the feed for one illustrative row. An actual request returns a list for a single feed. These minimal examples omit many optional fields. [See an example action response](reference.md#forecast-response).

```json
{
  "events": {"ID": "001", "RoadwayName": "I-80", "IsFullClosure": true, "MPStart": 10},
  "alerts": {"Id": 2, "Regions": ["Example valley"], "HighImportance": false},
  "roadconditions": {"Id": 3, "RoadwayName": "SR-190", "RoadCondition": "Wet"},
  "weatherstations": {"Id": 4, "StationName": "Summit", "SurfaceTemp": "31", "WindSpeedGust": "20"},
  "cameras": {"Id": 5, "Location": "Summit", "Views": [{"Id": 51, "Status": "Disabled"}]},
  "messagesigns": {"Id": 6, "Messages": ["Canyon road", "Expect delays"]},
  "snowplows": {"Id": 7, "Bearing": "NW", "LastUpdated": 1767225600},
  "forecast": {"Id": 8, "ForecastInfo": [{"Timeframe": "Morning", "Condition": "Yellow"}]},
  "mountainpasses": {"Id": 9, "WindGust": "15", "WindSpeedGust": "18", "Visibility": "1 mi"},
  "restareas": {"Id": 10, "Location": "Valley stop", "CarStalls": 25, "TruckStalls": 6}
}
```
