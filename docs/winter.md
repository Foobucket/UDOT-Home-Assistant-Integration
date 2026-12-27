<!-- Copyright 2026 - Foobucket -->

# Winter driving

[Overview](../README.md) · [Trip summaries](actions.md#get-a-trip-summary) · [Automations](automations.md) · [Entity reference](entities.md)

**Before a canyon drive**, check whether the latest reports cover your route. Look at pavement temperature, gusts and visibility alongside the forecast. A missing reading leaves a gap in coverage. Even a recent measurement describes conditions at a single location.

## Set up a winter trip

1. Choose your canyon or pass in a scope. Keep the route narrow enough to avoid unrelated stations on neighboring roads.
2. Enable **Road weather stations**, **Mountain passes**, **Snowplow locations** and **Forecast road conditions**. Add **Traffic events** for closure timing.
3. Enable **Trip summaries** to create the additional entities. Existing scopes can also use [Get trip summary](actions.md#get-a-trip-summary) without enabling extra entities.
4. Check the sample counts and update times before using a reading to send notifications.

## Read recent observations

| Feed | Default age limit | Summary |
| --- | --- | --- |
| Road weather stations | 30 minutes | Lowest pavement temperature, highest gust, pavement at or below 32 °F |
| Mountain passes | 60 minutes | Lowest visibility and highest pass gust |
| Snowplow locations | 15 minutes | Recently reported plows and distance to the nearest recent fix |

A record qualifies only from its reported update time until it reaches the age limit. Another download of the same reading leaves that time unchanged. Missing and future timestamps are excluded. If a pass has no usable timestamp, check the individual pass report. The trip response includes up to eight pass summaries under `sources.mountainpasses.passes`, with a separate `recent` flag, reported surface and precipitation text. Snowfall text keeps the provider’s wording.

| Field under `winter` | Example interpretation |
| --- | --- |
| `lowest_surface`, `pavement_freezing` | One recent 31 °F station can turn the flag on even when the other stations are warmer. Air temperature cannot substitute for pavement temperature. |
| `highest_gust`, `highest_pass_gust` | Check the strongest reported gust in each feed in mph. Average wind speed is a separate measurement. |
| `lowest_visibility` | Read the minimum confirmed distance in miles. A description such as “fog” stays in the report. |
| `recent_plows`, `nearest_plow` | Count recent reported positions. Distance uses a straight line to the scope center or the nearest corridor segment. Scopes without a reference can still show the count. |

Each result includes `value`, `unit`, `source`, `eligible`, `excluded`, `coverage`, `max_age_minutes`, `oldest_update` and `updated_at`. The winning report has a `record_id`. Follow the scope’s chosen units by reading the value and unit together. [Choose units](user-guide.md#choose-your-units)

A complete plow feed with no matches gives zero. If there are matches but none has a recent usable fix, the count is unknown. A reported position cannot tell you whether the blade is down or the route has been cleared.

## Read the forecast

Use an entity from your scope in the action below. Add a segment’s `record_id` to focus on one stretch of road.

```yaml
action: udot_utah.get_forecast
data:
  config_entry_id: "{{ config_entry_id('sensor.canyon_matching_events') }}"
  limit: 40
response_variable: outlook
```

Check `outlook.is_available` and the length of `outlook.segments` first. Within each segment, read `updated_at` alongside each period’s `timeframe`, `condition` and `condition_reason`. For example, “3 to 6 hours” belongs to the forecast UDOT issued. Opening the dashboard does not restart that clock. Missing timeframes stay null.

[UDOT forecast fields](https://udottraffic.utah.gov/help/endpoint/futuredrivingconditions) · [Check the UDOT Traffic map](https://udottraffic.utah.gov/)

## Read a canyon briefing

Enable **Current road conditions**, **Forecast road conditions**, **Traffic events**, **Mountain passes**, **Road weather stations** and any other feeds you need. On a winding road, add enough points to follow the bends. Turn on route order and review the [departure comparison](departures.md). Check reported road conditions, pass visibility, gusts and recent plow fixes alongside the published restrictions.

The evidence list reserves room for a highlighted report even when it is beyond the first few records. The list follows the configured order and can skip intervening segments. Nearby ramps, frontage roads and repeated sections on an out-and-back route can make that order approximate. A highlighted condition is a reason to read the report. It cannot assess the safety of the drive.

## Check posted restrictions

Where UDOT supplies limits, compare a published number to the corresponding vehicle dimension or weight in the displayed unit. The browser keeps those inputs local. A height of 12 ft 6 in is **12.5 ft**. A US short ton is 2,000 lb. A metric tonne is 1,000 kg. Mileposts remain Utah road references.

Read the report's direction, location, time and posted instructions. A missing limit, a number without a reliable unit, a number higher than your vehicle's dimension, or a missing report cannot establish clearance or legal access. The list has a display limit. Check the original [UDOT report](https://udottraffic.utah.gov/) before departure.
