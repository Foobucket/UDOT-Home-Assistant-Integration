<!-- Copyright 2026 - Foobucket -->

# UDOT Utah and The 511

If you want to watch a Utah commute, a canyon route, and conditions near home
separately, UDOT Utah lets you set up all three. It uses the same UDOT Traffic
developer key as The 511's Utah provider and adds six feeds, including plows,
road forecasts, and mountain-pass reports. The 511 also covers other U.S.
states and Canadian provinces.

The 511 comparison uses version 0.9.8 at commit `c60f534`, reviewed December 4, 2026. Live availability and coverage at a particular location depend on UDOT’s feeds. [The 511 source at `c60f534`](https://github.com/ihavespoken327/ha-the511/commit/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554)

## Compare the Utah experience

| Capability | UDOT Utah | The 511 with its Utah provider |
| --- | --- | --- |
| **Areas and routes** | Separate radius, buffered GeoJSON corridor, or statewide scopes. Each scope selects its feeds and can match road names or route numbers. The direction filter applies to published travel directions. | One entry per provider. Home-centered incident search radius and nearest-first selection for located incidents and cameras. |
| **Closures and roadwork** | Published closure flags, a calendar of dated work, and briefing counts across every matching report even when fewer records appear as entities. | Incident binary sensors and map markers for selected records. An option controls whether to show roadwork, off by default. |
| **Current road weather** | Uses the current road-conditions endpoint documented by UDOT (`v3`). | The reviewed Utah provider selects `v2` for current road conditions. |
| **Cameras** | Native Home Assistant still-image camera entities for available views. | Native still-image cameras as part of the selected Utah camera inventory. |
| **Utah geometry** | GeoJSON for scoped records. Snowplow fixes appear as points; published trails and event detours are optional lines. | The Utah provider surfaces selected incident locations as map markers. |
| **Broader geographic coverage** | Utah. | Multiple providers, with provider-specific capabilities. Some other providers offer measured travel times. |

Sources for The 511 behavior include the [Utah provider](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/providers/utah.py), [configuration flow](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/config_flow.py), [selection code](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/selection.py), and [provider matrix](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/README.md#providers). The published UDOT reference specifies the [current road-conditions endpoint](https://www.udottraffic.utah.gov/help/endpoint/roadconditions).

## UDOT feed coverage

| UDOT Traffic feed | UDOT Utah | The 511 Utah |
| --- | --- | --- |
| Traffic events | Included | Included as incidents |
| Alerts | Included | — |
| Current road conditions | Included | Included |
| Weather stations | Included | Included |
| Overhead message signs | Included | — |
| Snowplows | Included | — |
| Forecast road conditions | Included | — |
| Cameras | Included | Included |
| Mountain passes | Included | — |
| Rest areas | Included | — |

A dash marks a feed outside the reviewed Utah provider’s coverage. Results depend on what UDOT publishes and what your scope includes. [UDOT source catalog](https://www.udottraffic.utah.gov/developers/doc) · [Utah provider](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/providers/utah.py) · [The 511 provider capabilities](https://github.com/ihavespoken327/ha-the511/blob/c60f534bf0d9e0dd85d44d5a8a3c16fd1fe95554/custom_components/the511/providers/base.py)

[Return to the project overview](../README.md) · [Install UDOT Utah](installation.md)
