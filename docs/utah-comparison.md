<!-- Copyright 2026 - Foobucket -->

# UDOT Utah and The 511

[Overview](../README.md) · [Install](installation.md) · [User guide](user-guide.md) · **Compare** · [Action reference](actions.md)

Both integrations use a UDOT Traffic developer key for Utah. **UDOT Utah** covers all ten of UDOT’s documented feeds. You can use one key to follow a weekday commute and a weekend canyon route with different filters. **The 511** covers four Utah feeds and offers providers for other U.S. states and Canadian provinces.

[Compare route and report tools](#compare-the-utah-experience) · [See every Utah feed](#udot-feed-coverage)

## Compare the Utah experience

| Capability | UDOT Utah | The 511 in Utah |
| --- | --- | --- |
| **Areas and routes** | Set up separate areas, route corridors, or statewide views. Draw a corridor, follow a zone, or filter a specific feed by road and reported direction. Narrow traffic events by posted mile range. | One Utah entry with an incident radius around your Home Assistant home. Nearby incidents and cameras come first. |
| **Closures and roadwork** | Check UDOT’s full-closure flag across all matches and see dated work on a calendar. | See selected incidents as binary sensors and map markers. Planned roadwork is off by default. |
| **Cameras** | Each view can have its own camera. Pin the exact views you use. Open an available view to check for a new snapshot about every 30 seconds. | One camera per selected location. The provider picks the first enabled view, falling back to the first listed view. |
| **Map details** | Export matching points and road segments as GeoJSON. Add reported plow trails and detours to the map data. | See map markers for selected incidents. |
| **Current road conditions** | Uses the `v3` endpoint in UDOT’s documentation. | The Utah provider selects `v2`. |

For a canyon commute, [compare three possible departure times](departures.md), then check the forecast segment, pass visibility and latest plow position alongside each posted closure. [Try a weather notification](notifications.md) without waiting for a storm. The 511 remains useful when your route crosses state lines.

UDOT Utah can also [compare saved routes](actions.md) and [send a personal briefing](notifications.md) on a schedule. It uses published conditions and observations. It cannot predict your arrival time.

For a Salt Lake Valley commute, give I-15 its own UDOT Utah scope for roadwork and cameras. For a Big Cottonwood Canyon drive, start with a 1-mile corridor buffer on each side and try **Mountain passes**, **Forecast road conditions**, and **Snowplow locations**. [Scope and route examples](user-guide.md#choose-what-to-monitor)

The 511’s coverage varies by provider. Some regions outside Utah include measured travel times. [The 511 provider matrix](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/README.md#providers)

## UDOT feed coverage

| UDOT Traffic feed | Utah integrations |
| --- | --- |
| Traffic events | Both. The 511 calls these incidents. |
| Current road conditions | Both |
| Weather stations | Both |
| Traffic cameras | Both |
| Public alerts | UDOT Utah |
| Overhead message signs | UDOT Utah |
| Snowplow locations | UDOT Utah |
| Forecast road conditions | UDOT Utah |
| Mountain passes | UDOT Utah |
| Rest areas | UDOT Utah |

Reports and camera images depend on what UDOT publishes in the area you follow. A camera can show the same photo across several refreshes. UDOT allows ten API calls per 60 seconds, so account for both integrations if you use the same developer key. [UDOT source catalog](https://www.udottraffic.utah.gov/developers/doc) · [UDOT road-conditions API](https://udottraffic.utah.gov/help/endpoint/roadconditions)

## Sources for The 511

Checked December 23, 2026 against [version 0.9.8](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/manifest.json) at [commit `c60f534`](https://github.com/ihavespoken327/ha-the511/commit/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554).

- [Utah feeds and road-conditions endpoint](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/providers/utah.py) · [One entry per provider](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/config_flow.py#L72)
- [Incident and camera selection](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/selection.py) · [Roadwork default](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/const.py#L33) · [Camera view selection](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/providers/travel_iq.py#L221-L230)

[Return to the project overview](../README.md) · [Install UDOT Utah](installation.md)
