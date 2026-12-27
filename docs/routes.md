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

To add a bend with the keyboard, select a line and point number, enter the new longitude and latitude and choose **Insert after point**. Check the shaded buffer and use **Undo** or **Redo** if needed. The diagram cannot distinguish traffic lanes.

Enter a typical **Drive duration in minutes** from 1 to 720 if you want to compare a whole drive against posted work hours. Leave the field blank to check only the moment of departure. You can override the saved duration for a [single comparison](dashboards.md#compare-departure-times).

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

### Find a missing report

1. Choose **Preview changes**. Open **Why these reports match** for examples or **Why reports are missing** for counts by the first reason each report was excluded. A matched record can still miss out on an individual entity because of a limit or a reserved favorite.
2. Expand the feed and choose **Favorites → Find records**. Search by title or ID and use **More results** to continue. Check the reason next to the record before widening the area or changing the limit.
3. If a pinned camera view disappears, select **Review favorite**. A disabled or unsupported view cannot load. Leave the pin in place for a possible return or select a replacement and choose **Pin selection**. Confirm which unavailable views to replace. Preview the changes before saving. An empty view selection means all available views.

## Copy a trip

Use **Duplicate** to create a separately named trip in the same Home Assistant instance. It uses the same connection. Notification profiles stay separate.

Choose **Create return trip** to save a duplicate and open a return draft. The draft reverses the order of corridor lines and their points. For a compass direction you can also reverse the trip's direction. Check each feed override separately. A camera can face the opposite way from traffic. Choose **Preview changes**, then **Save trip** to apply the return draft. If you discard the draft, the saved duplicate remains.

- **Export preset** copies shareable settings such as the feed list, display units and limits. Your road names, coordinates, favorites and local references stay behind.
- **Export private route** also includes geometry and feed filters. A linked zone becomes a fixed center. This file can identify home, work or a daily routine. Store it privately.
- **Import draft** opens settings for review on the selected trip. A preset keeps your local geography. A private route replaces it. Check the map, then choose **Preview changes** to compare feeds, coverage, units, favorites and estimated entity counts before saving.

Neither format contains the developer key, notification destinations or active subscriptions. [Set up personal notifications](notifications.md)
