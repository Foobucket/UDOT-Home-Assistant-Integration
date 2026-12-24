<!-- Copyright 2026 - Foobucket -->

# Follow a route

[Overview](../README.md) · [Setup](installation.md) · **Routes** · [Dashboards](dashboards.md) · [Cameras](cameras.md)

Follow a stretch of road by drawing a corridor. For trips that start near a school or office, try a radius around a zone. Use separate scopes for two directions or for routes you want to compare before leaving.

## Build a morning commute

1. Add a scope named **Morning I-15**. Start with **Commute**. Choose a point near your exit, a 6-mile radius and **US customary**.
2. Open **UDOT Utah → Routes** as an administrator. Select the trip. Enter `I-15` under **Roads** and choose **Northbound**.
3. For a longer trip, choose **Draw corridor**. Place a point at each bend. Start with a 1-mile buffer on each side. You can also type coordinates, reorder points, undo edits or paste [GeoJSON](user-guide.md#set-up-a-route-corridor).
4. Expand **Traffic events**. To follow a segment with reliable mileposts, enter both endpoints and one road. For example, 288–298 also includes a report that spans 300–296. A description that merely mentions “exit 296” does not qualify.
5. Expand **Traffic cameras**. Find a location by title or ID, choose a view and select **Pin selection**. Add a second favorite near your destination.
6. Choose **Preview changes**. Review the number of matches and selected records, the estimated entity count, missing favorites and any feeds you are about to remove. Choose **Save trip**. If another tab changed this scope, reopen it before editing again.

The diagram draws straight lines between your points. Use more points on a winding canyon road. A buffer can also pick up a frontage road or ramp. Check the sample reports before relying on the filter. No external route service receives your drawing.

## Why a report matches

| Setting | What it affects |
| --- | --- |
| Radius | The distance from the center to a point or the closest part of a reported line. A linked zone supplies the center. Its occupancy and radius do not change your coverage. |
| Corridor | Reports within the buffer along any line. **Prefer route order** uses each report’s point or first line position along the drawn route. Reverse the line to reverse that order. |
| Statewide | Includes the whole state. A center, when set, puts nearer reports first. |
| Roads and direction | Road names and a known direction can exclude a record. By default, missing road or direction information is allowed. Use **Require matching road and direction data** to reject missing evidence for the filters you set. A camera’s facing direction does not describe traffic flow. |
| Reports without locations | Controls entries without usable map geometry. Many public alerts would otherwise disappear. A plow’s current position determines its location, even when it has a long trail. |
| Event type, severity and full closures | Explicit choices narrow events. An unknown severity stays unknown. A full closure requires an affirmative flag from UDOT. |
| Public alert region | Matches a selected region reported by UDOT. General alerts without a matching region drop out when you set a region. |
| Feed overrides | A feed can use its own geography, roads, direction, record limit and favorites. **Reset to trip** restores inheritance. |
| Favorites | Pinned records use slots first. Missing and out-of-scope favorites keep their slots for later. A favorite cannot override the geographic or other filters. Camera view selections use one location slot. |

The **individual records per feed** limit defaults to five. Choose from 1 to 200. A record can create several entities. Counts, calendars and closure summaries use the full matching set. The preview estimates a new registry, including optional disabled entries. Your registry can retain earlier readings and customizations. A pending feed has no reliable count. Once you save a new feed, let it load before choosing its favorites.

## Copy a trip

Use **Duplicate** to create a separately named trip in the same Home Assistant instance. It uses the same connection. Notification profiles stay separate.

- **Export preset** copies shareable settings such as the feed list, display units and limits. Your road names, coordinates, favorites and local references stay behind.
- **Export private route** also includes geometry and feed filters. A linked zone becomes a fixed center. This file can identify home, work or a daily routine. Store it privately.
- **Import draft** opens settings for review on the selected trip. A preset keeps your local geography. A private route replaces it. Check the map, preview and save.

Neither format contains the developer key, notification destinations or active subscriptions. [Set up personal notifications](notifications.md)
