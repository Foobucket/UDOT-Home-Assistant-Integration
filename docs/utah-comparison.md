<!-- Copyright 2026 - Foobucket -->

# UDOT Utah and The 511

[Overview](../README.md) · [Install](installation.md) · [User guide](user-guide.md) · **Compare** · [Action reference](actions.md)

Both integrations use a UDOT Traffic developer key for Utah. **UDOT Utah** covers all ten of UDOT’s documented feeds and lets you follow separate routes or areas. **The 511** covers four Utah feeds and offers providers for other U.S. states and Canadian provinces.

![Four shared Utah feeds and six additional feeds in UDOT Utah](assets/utah-feeds.svg)

[Compare route and report tools](#compare-the-utah-experience) · [See every Utah feed](#udot-feed-coverage)

## Compare the Utah experience

| Capability | UDOT Utah | The 511 in Utah |
| --- | --- | --- |
| **Areas and routes** | Radius and corridor buffers in miles, or statewide scopes. Filter by road and published travel direction. | One Utah entry. Incident radius around your Home Assistant home. Closest located incidents and cameras come first. |
| **Closures and roadwork** | Published closure flags, a calendar of dated work, and briefing counts across all matching reports. | Incident binary sensors and map markers for selected records. Planned roadwork is off by default. |
| **Cameras** | Native still-image cameras for available views. | Native still-image cameras for selected locations. |
| **Map details** | Scoped GeoJSON. Snowplow fixes appear as points, with optional published trails and event detours. | Map markers for selected incidents. |
| **Current road conditions** | Uses the `v3` endpoint in UDOT’s current documentation. | The reviewed Utah provider selects `v2`. |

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

Reports and camera images depend on what UDOT publishes in the area you follow. UDOT documents ten requests per 60 seconds, so account for both integrations if you use the same developer key. [UDOT source catalog](https://www.udottraffic.utah.gov/developers/doc) · [UDOT road-conditions API](https://www.udottraffic.utah.gov/help/endpoint/roadconditions)

The 511 comparison was checked against version 0.9.8 at commit `c60f534` on December 4, 2026. [Reviewed commit](https://github.com/ihavespoken327/ha-the511/commit/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554) · [Utah provider](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/providers/utah.py) · [Provider capabilities](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/providers/base.py) · [Configuration flow](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/config_flow.py) · [Record selection](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/selection.py)

[Return to the project overview](../README.md) · [Install UDOT Utah](installation.md)
