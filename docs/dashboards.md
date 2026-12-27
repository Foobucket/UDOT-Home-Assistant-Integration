<!-- Copyright 2026 - Foobucket -->

# Dashboards and trip briefings

[Overview](../README.md) · [Install](installation.md) · [User guide](user-guide.md) · **Dashboards** · [Notifications](notifications.md)

Use the **UDOT Utah** card to follow one trip on a shared tablet. Choose a [dashboard recipe](#six-native-dashboards) to compare trips with built-in cards. Administrators can also open **UDOT Utah** in the sidebar for [trip briefings, maps and route editing](#check-a-departure).

![A dashboard card with example closure and winter readings](assets/udot-card.png)

*This card and the briefing below use invented reports in a browser test. Check UDOT for current travel restrictions.*

## Add the UDOT Utah card

1. After [setting up a trip](installation.md), refresh the browser or reopen the Companion app.
2. Edit a dashboard. Select **Add card**, search for **UDOT Utah** and choose **One entity from the trip** in the visual editor.
3. Keep **Only trip summaries** on for a quick overview. To choose individual reports, turn it off and add the entities in travel order.
4. Save the card. Tap any row to open the Home Assistant entity dialog.

The card uses states available to the signed-in user. It needs no API key, route coordinates, JavaScript resource entry or administrator panel. Check the dashboard with the intended account before putting it on a shared screen.

| Setting | When to use it |
| --- | --- |
| `scope_entity` | Use one entity to select a trip, even if you rename the trip later. |
| `entities` | Show a list in the specified order. If you also select a trip, only matching entities appear. |
| `summary_only` | Hide individual reports. With the gallery enabled, camera tiles still appear. |
| `departure_only` | Select **Departure overview** to show just the readable closure, timing, feed availability and last download rows. This turns off the gallery on this card. |
| `gallery` | Add [camera stills](#build-a-camera-wall) and links to their entity dialogs. |
| `cameras_only` | Select **Show cameras only** to hide non-camera entities and turn on the gallery. |
| `favorite_cameras` | Choose **Favorite cameras first** to move the selected views to the front of the gallery. They must already be part of the trip or list you selected. |
| `refresh_seconds` | Choose **Refresh stills every (seconds)**. The default is 60 seconds. Choose from 30 to 600 seconds. |
| `low_data` | Require a tap before loading images. This is the default. |
| `compact` | Reduce spacing on narrow screens. |

The card shows up to 100 entities. For busy corridors, use a small list of favorites or separate cards for each feed. If you prefer YAML, substitute an entity ID from your own trip.

```yaml
type: custom:udot-utah-trip
title: Morning commute
scope_entity: sensor.my_commute_matching_events
summary_only: true
compact: true
```

For a shared screen, select **Departure overview** and one trip. Enable **Trip summaries** on that trip for the published closure count and next start. An unknown or missing time can mean that no start is currently published, the entity is disabled or the account lacks access. Check **Feed available** and the last complete download before interpreting a zero. The card uses visible entities only. It does not call the administrator comparison service.

## Six native dashboards

These YAML files use Home Assistant cards. Each one is a **complete dashboard**. They work independently of the custom card and sidebar panel.

1. In **Settings → Dashboards**, create a new empty dashboard. Leave your existing dashboards in place.
2. Open the new dashboard, start editing and select **Raw configuration editor** from the menu.
3. Paste the contents of one YAML file. Save and check the feed coverage rows.
4. To reuse one section on another dashboard, copy that section in the dashboard editor. Keep the [original trip overview](../dashboards/utah-traffic.yaml) if you already use it.

| Dashboard | What to enable | What to look for |
| --- | --- | --- |
| [Daily commute](../dashboards/daily-commute.yaml) | Traffic events, public alerts and overhead message signs | Compare a reported closure with the count inside a published window. Check the next scheduled start. |
| [Winter driving](../dashboards/winter-driving.yaml) | Road weather stations, mountain passes and snowplows | Look for recent readings, missing data and the nearest recent plow fix. Add a [history graph](#add-reading-history) for trends. |
| [Camera wall](../dashboards/camera-wall.yaml) | Traffic cameras and optional weather stations | Check the inventory, copy your camera IDs and [add the pictures you want](#build-a-camera-wall). |
| [Statewide](../dashboards/statewide.yaml) | Statewide events and public alerts | Review totals, selected records and clustered locations. Set alert regions in **Routes → Public alerts**. |
| [Mountain travel](../dashboards/mountain-travel.yaml) | Mountain passes, road conditions, forecast and snowplows | Compare posted conditions with pass readings. Add a canyon camera or use the briefing for individual forecast periods. |
| [Integration health](../dashboards/integration-health.yaml) | Any feed | Compare current availability with the last successful download, check **Settings → System → Repairs** and follow the [key instructions](installation.md) if asked to sign in again. |

Tables find entities from all configured trips by their attributes. Each table shows up to 24 rows in name order. Trips can overlap, so adding their counts can double-count a report. If an older trip has no timing or winter readings, enable **Trip summaries** in its settings. An unavailable feed cannot tell you whether a road is clear.

> [!IMPORTANT]
> The native Map card can request map tiles for the area on screen. Remove that card if you want to avoid tile requests. The sidebar diagram uses local geometry and requires no tile provider.

### Build a camera wall

In **UDOT Utah → Routes → Traffic cameras → Favorites**, search for a camera, select the public views you want and pin the selection. Preview and save. In the dashboard editor add a **Picture entity** card for each view in travel order. Use the inventory on the camera wall to find the IDs.

```yaml
type: picture-entity
entity: camera.my_canyon_east
camera_view: auto
show_name: true
show_state: true
```

For a single gallery, enable **Camera gallery** or **Show cameras only** on the UDOT Utah card. Administrators can also select a trip and open **UDOT Utah → Cameras** in the sidebar.

1. Choose **Load visible views** when you want pictures. The card requests stills through Home Assistant, skips off-screen tiles and pauses refreshes while the page is hidden.
2. Use **Pause** on a view or **Pause all** to stop requests. **Resume all** leaves any views you paused individually on hold. Pause settings last for the current card session.
3. Select **Full screen** below a loaded view. The larger photo stays still for inspection. **Next view** and **Previous view** cycle through loaded favorites when you open one of at least two loaded favorites. Otherwise they cycle through the loaded views. Press **Esc** or **Close image** to return. Tap a tile for Home Assistant's entity dialog.
4. Check the time in the picture. **Last download** shows when Home Assistant retrieved a still. UDOT can repeat an older image. After a failure, the card can retain the previous picture with a warning. Never assume that a retained still shows current conditions.

The card's favorites only change the display order. Pin a view under **Routes** if you need the integration to keep tracking that camera when new reports arrive.

A phone button can open **Cameras** or **Routes** for a specific trip. Sign in to Home Assistant with an administrator account. If the linked trip is missing, choose **Retry** to check again or **All trips** to select a different trip.

```yaml
type: custom:udot-utah-trip
title: Canyon views
entities:
  - camera.my_canyon_east
  - camera.my_canyon_summit
cameras_only: true
favorite_cameras:
  - camera.my_canyon_summit
refresh_seconds: 120
low_data: true
```

### Add reading history

For traffic counts, choose **UDOT Utah → Briefing → Event trends**. The panel asks Home Assistant History for the selected trip's **Matching events** sensor. This uses existing Recorder data and adds no database or background polling.

Each row shows one local hour, the number of days with at least one report, the number of days observed and the highest count. For example, **08:00 · 3/6 days · peak 4** means three mornings had matching events, six mornings had data, and the highest count was four. A single long closure can contribute to several mornings.

The panel samples the state at the top of each of the last 168 hours in Home Assistant's time zone. An unchanged state carries forward. **Missing hourly readings** counts samples without a known value. When an hour repeats in the fall, the panel keeps the higher count and counts the date once. Brief incidents between samples can be missed. If nothing appears, check the sensor's History and Recorder exclusions. Changes to trip coverage or filters also change what its count represents.

Choose a **History graph** card and select readings with the same units. Replace these example IDs with sensors from your own trips. The graph uses existing Recorder data. A gap can reflect a stale observation, a disabled entity or a Recorder exclusion.

```yaml
type: history-graph
title: Pavement temperatures
hours_to_show: 12
entities:
  - sensor.my_commute_lowest_pavement_temperature
  - sensor.my_canyon_lowest_pavement_temperature
```

## Check a departure

Open **Start here** and choose **Next step** for a guided tour of your first trip. **Back** returns to the previous step. The guide opens the briefing, route editor and notification editor. Only the editor's own save and confirmation controls can change settings.

### Read the map

Choose **Show map**, then open **Combine layers**. Hide the camera layer to see a work area more clearly, or select a report in the list to focus on its geometry. **Fit** brings all selected layers back into view. The example below uses invented reports. The colored lines show the supplied road and work segments. Areas without a line have no displayed geometry.

Search for a road, location, report ID or milepost. The list shows up to 25 results per page. Use **Next results** or **Previous results**, then press **Enter** on a row to center it. Select a numbered circle to list the reports in that group. Choose **Show all results** to leave the group. Clear your search and select **All layers** to remove both filters.

**Filtered out** counts features hidden by your search or layer choices. **Omitted features** exceeded an export limit. **Reports without geometry** could not be plotted. A report in either of the last two categories can still contribute to the trip summary. Check the unavailable feed list as well.

![The road layer, a shorter work segment, a pavement sensor and two camera views](assets/udot-layers.png)

### Compare departure times

![Administrator briefing with an example scheduled closure and recent readings](assets/udot-briefing.png)

1. In **UDOT Utah → Briefing → Departure and comparison**, leave the departure blank for now or choose a time in your device's time zone. Results use the Home Assistant time zone.
2. Enter **35** under **Drive minutes for this comparison** for a 35-minute trip. Leave it blank to use the duration saved under **Routes** for each trip. Zero checks only the departure instant.
3. Keep the second and third departures at **15** and **30** minutes after the first, enter different whole minutes from 1 to 720, or clear one or both. Optionally check up to three other trips.
4. Select **Show briefing**. Expand a closure count to see the published intervals, direction, location, restrictions and overlap for each listed report. A trip can include more reports than fit on screen. Check the additional report count.

Suppose UDOT lists one full closure from 7:30 to 8:00 AM. These three drives use the same report.

| Leave | Drive ends | Time overlapping the posted closure |
| --- | --- | --- |
| 7:10 AM | 7:45 AM | 15 minutes |
| 7:25 AM | 8:00 AM | 30 minutes |
| 7:40 AM | 8:15 AM | 20 minutes |

![Expanded departures showing 15, 30 and 20 minutes of overlap for the same example closure](assets/udot-departures.png)

Select **Check posted start** to inspect a 7:30 AM departure. Then select **Check posted end** to inspect an 8:00 AM departure. It has zero overlap with this interval. That tells you nothing about the time you will reach the work, the delay or whether the road has reopened. Multiple intervals for one report can overlap. The comparison counts that time once per report.

When several reports overlap, **Longest overlap** shows the longest time for one report. Expand the count to see the others. The overview leaves this value out if any matching details were omitted.

In **Road reports, signs and outlook → Scheduled and reported restrictions**, look for **Compare posted numbers**. This appears only for a published dimension or weight with a recognized unit. Enter a positive number in the unit shown. Your entry stays in the browser until the briefing refreshes. Check the direction, units and original restriction with UDOT. The comparison cannot determine clearance or legal access.

Check **Timing unknown** for reported closures without a usable schedule. **Closure flag unknown** counts reports without a confirmed yes or no. An incomplete, disabled or unavailable feed cannot provide reliable closure totals. **Review trip settings** opens the relevant route when filters or missing information could affect the comparison.

**Mark first departure for 15 min** compares the first displayed departure with later checks in this open briefing. It tracks changes to overlapping reports in memory. A coverage gap, changed settings, omitted details or leaving the briefing clears the comparison. A report can disappear simply because your new departure no longer overlaps it.

For a future drive with a duration, **Follow this departure** opens [Notifications](notifications.md). You need an enabled profile for that trip and must confirm the watch. Opening the editor sends nothing.

When clocks move forward, choose a time outside the skipped hour. When clocks move back, **Repeated hour** offers both UTC offsets for the same local time. For example, in Utah the first 1:30 AM is GMT−6 and the second is GMT−7. Clear the departure field to check the current time again.

**Shared incidents** counts reports on at least two selected trips. **Only on this trip** counts reports that appear on just that trip. When a selected trip lacks complete Traffic events coverage, both comparisons show **Unknown**. A lower count alone cannot tell you which trip will be faster.

While the briefing is open, it reads Home Assistant's cached reports once a minute. It pauses when the page is hidden, while you focus a result, or when your departure and trip choices differ from the displayed briefing. Select **Show briefing** to apply those changes. Reopen maps, forecasts and trends to update those views.

- **Canyon briefing** expands available closure, road, sign and weather details. Check **Current observations** and use **View report** to inspect an individual reading. Look at the number of excluded observations. A nearby station describes its own location. The order along a corridor is approximate, especially near curves and ramps.
- **Forecast periods** opens the published periods for each road segment when the forecast feed is enabled. A relative timeframe belongs to the published forecast. Changing your departure leaves observation times and forecast wording unchanged.
- **Feed health** shows the last complete download, pending work, cache use and how long a request may have to wait. Refreshing the page cannot bypass the shared request limit.
- **Show map** draws reported points and lines. Check **Include plow trails** or **Include detours** before drawing to request those extra layers. Review unavailable feeds and omissions above the map.
- Use **Layer** to isolate a single feed. Open **Combine layers** to choose several, such as traffic events and snowplows. Select **All layers** to restore the full map.
- Tap a location or choose a report from the list to center it. Use **+** or **−** to change scale, the arrows to pan and **Fit** to reset. Numbered circles group nearby points. The list below the map includes each item in the group. Dashed lines show detours and dotted lines show past plow fixes.

## Edit a trip

1. In **Routes**, choose the saved trip, then a radius, statewide coverage or **Draw corridor**. For a radius, choose a Home Assistant zone or enter fixed coordinates.
2. For a corridor, tap to add points or enter longitude and latitude and select **Append**. Drag a point or choose its number, edit the coordinates and select **Replace**. Use **Earlier** or **Later** to reorder it. The buffer extends to each side. Straight lines connect your points, including around curves, so use enough points to follow the road.
3. Use **New line** for a disconnected segment. **Reverse** changes the travel order. **Undo**, **Redo** and **Fit** help recover from editing mistakes. To import WGS84 lines, paste the GeoJSON and select **Use GeoJSON**. Each line needs at least two longitude–latitude pairs.
4. Review the feeds. Expand a feed for its own limit, road and direction filters, coverage and favorites. Save newly enabled feeds once before searching for favorites. For numeric event mileposts, set one road and both endpoints.
5. Select **Preview changes**. Check selected records, estimated entities, unavailable favorites and any feeds about to be removed. Saving clears the individual filters and favorites for removed feeds. **Save trip** applies the reviewed draft. Further edits require a new preview. If you change tabs or trips with an unsaved draft, cancel the confirmation to keep editing. Save before leaving Home Assistant or reloading the browser.

Under **Copy or transfer saved settings**, **Duplicate** creates a separate trip from the last saved settings. Save any edits you want to copy first. If you have an unsaved draft, duplicating or importing asks before replacing it. **Export preset** leaves local coverage out. **Export private route** can identify your home or commute. Protect that file. **Import draft** lets you review the settings before applying them. Set up [notification profiles](notifications.md) separately.

## When a card is missing

- If Home Assistant cannot find `udot-utah-trip`, confirm at least one loaded scope has **Use the UDOT Utah panel and dashboard card** enabled. Reload the browser after changing this setting or updating the integration. Keep the native dashboards available if you disable the enhancements.
- If a trip is empty, check that the anchor entity belongs to UDOT Utah and the signed-in user can see it. Check the individual entity list and turn off **Only trip summaries** if needed.
- If the sidebar is missing for a household member, use the dashboard card. Editing routes, comparing raw reports and managing notification profiles require an administrator.
- If the panel reports a conflicting edit or a version change, refresh, reopen the trip and review the latest saved settings before editing again.
