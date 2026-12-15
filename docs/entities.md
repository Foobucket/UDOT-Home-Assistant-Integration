<!-- Copyright 2026 - Foobucket -->

# Find the right UDOT Utah entity

[Overview](../README.md) · [Installation](installation.md) · [User guide](user-guide.md) · **Entity reference** · [Actions](actions.md)

For a commute alert, select **Full closure reported** on the **Traffic events** device. For the details of a single closure, choose the **Event details** sensor with the road and location in its name.

[Find a device](#find-a-device) · [All ten feeds](#all-ten-feeds) · [Weather and parking](#weather-and-parking) · [After an update](#after-an-update)

## Find a device

Go to **Settings → Devices & services → UDOT Utah** and open your scope. A scope named `Commute` gives you a **Commute** device with **Refresh traffic feeds**, plus one device for each enabled feed. Home Assistant includes the device name when showing the full entity name.

| Device | Entity on the device | Use it for |
| --- | --- | --- |
| Commute · Traffic events | **Matching events** | How many reports match the route |
| Commute · Traffic events | **Full closure reported** | A notification covering the whole route |
| Commute · Traffic events | **I-15 NB · Exit 10 · Full closure** | The closure flag for that one report |
| Commute · Traffic events | **I-15 NB · Exit 10 · Event details** | UDOT’s description, restrictions and dates |
| Commute · Traffic events | **I-15 NB · Exit 10 · Map location** | A pin and its distance from home |
| Commute · Road weather stations | **Canyon summit · Road surface temperature** | A reading at the pavement, separate from air temperature |

These locations are examples. Names follow the reports that UDOT publishes. A route can have several segments. **Segment** identifies which UDOT record describes a stretch of road. A parenthesized number such as **(#102)** distinguishes otherwise identical labels. Camera views can show a camera and view ID together, such as **(#12/1)**.

Every feed device includes two diagnostics. **Feed available** tells you whether Home Assistant has a complete result. **Last successful update** records when the integration last received one. A station may have observed the weather earlier.

## All ten feeds

The count covers every match in your scope. **Records per feed** limits how many matching records get individual entities. One station can have several sensors and one camera can have several views.

| Feed device | Count | Individual reports and other entities |
| --- | --- | --- |
| Traffic events | **Matching events** | **Events in scope**, **Full closure reported**, **Roadwork and restrictions** calendar. Each selected event has **Event details** and a **Full closure** flag. |
| Public alerts | **Matching alerts** | **High-importance alert reported**, **Alert schedule** calendar and each **Alert message** |
| Current road conditions | **Matching road segments** | **Road conditions** for a segment, using weather conditions if road conditions are missing |
| Road weather stations | **Matching stations** | **Station report** for surface status or precipitation, plus [weather readings](#weather-and-parking) |
| Traffic cameras | **Matching cameras** | One camera entity per published view. Open a view for a larger snapshot that refreshes about every 30 seconds. |
| Overhead message signs | **Matching signs** | **Sign message** combines rotating messages. An empty message list shows **No message**. |
| Snowplow locations | **Matching snowplows** | **Travel direction** shows the reported bearing. An absent bearing is unknown. The map uses the latest reported position. |
| Forecast road conditions | **Matching forecast segments** | **Road forecast** uses the first usable forecast period for each road segment. |
| Mountain passes | **Matching passes** | **Pass conditions** for surface status or forecast, plus [optional pass readings](#weather-and-parking) |
| Rest areas | **Matching rest areas** | **Location description** and reported car and truck parking capacity |

> [!IMPORTANT]
> **Events in scope** turns on for any matching event. **Full closure reported** requires an explicit full-closure flag. It can include scheduled work. Unknown means the reports do not establish an answer. An unavailable feed cannot confirm conditions. [Read the states](user-guide.md#read-the-states)

**Map location** is available when a selected report has a usable position or road line. Traffic event markers start enabled. Other feeds’ markers start disabled. A marker for a road line represents the midpoint of its longest part. For the full line, [export GeoJSON](actions.md#export-road-report-geometry).

## Weather and parking

Readings appear when UDOT supplies them. Choose a device in **Settings → Devices & services → UDOT Utah**, open its entities, and show disabled entities to enable an optional reading. On older installations, Home Assistant keeps your existing choices.

| Device | Enabled by default | Optional |
| --- | --- | --- |
| Road weather stations | Air temperature, Road surface temperature, Relative humidity, Average wind speed, Wind gust | Dew point, Subsurface temperature, Wind direction |
| Mountain passes | Pass conditions | Air temperature, Road surface temperature, Visibility, Wind speed, Wind gust, Wind direction, Maximum elevation |
| Rest areas | Car parking capacity, Truck parking capacity | — |

Use numeric station sensors for threshold automations. Optional readings can include text such as **Patchy fog**. Parking capacity is the number of spaces at the site. UDOT does not report how many are free. [Choose units](user-guide.md#choose-your-units)

## After an update

Existing entities keep their entity IDs and custom names. For example, an older **Matching records** sensor on the Traffic events device now appears as **Matching events**. **Last successful fetch** becomes **Last successful update**, and **Public alert windows** becomes **Alert schedule**.

Dashboards and automations that use existing IDs can continue using them. If a template searches for a particular display name, switch it to an entity ID or a stable attribute such as `traffic_summary`. The [included dashboard](../dashboards/utah-traffic.yaml) uses those attributes across scopes. For a new script, copy the actual ID from the entity’s settings.

A selected record can leave the scope or expire. Use the feed’s summary for a long-lived automation. For changes to individual records, use the [report change events](actions.md#record-change-events).
