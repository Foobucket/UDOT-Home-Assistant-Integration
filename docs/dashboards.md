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
2. Select **Full screen** below a loaded view. The larger photo stays still for inspection. Choose **Close image** or press **Esc** to resume the gallery. Select the camera tile itself for Home Assistant's entity dialog.
3. Check any timestamp in the picture. The displayed load time tells you when the browser received the image. The camera can return the same image more than once.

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

The panel samples the state at the top of each of the last 168 hours in Home Assistant's time zone. An unchanged state carries forward. Unknown and unavailable readings are omitted. When an hour repeats in the fall, the panel keeps the higher count and counts the date once. Brief incidents between samples can be missed. If nothing appears, check the sensor's History and Recorder exclusions. Changes to trip coverage or filters also change what its count represents.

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

![The road layer, a shorter work segment, a pavement sensor and two camera views](assets/udot-layers.png)

### Compare departure times

![Administrator briefing with an example scheduled closure and recent readings](assets/udot-briefing.png)

Open **UDOT Utah → Start here** for a walkthrough of the first trip, route preview and notification settings.

Choose **Briefing → Departure and comparison**, choose a departure in your device’s time zone and optionally check up to three other trips. Select **Show briefing**. The results use your Home Assistant time zone. Future departures check published windows against the current reports.

When clocks move forward, choose a time outside the skipped hour. When clocks move back, **Repeated hour** offers both UTC offsets for the same local time. For example, in Utah the first 1:30 AM is GMT−6 and the second is GMT−7. Clear the departure field to check the current time again.

**Shared incidents** counts reports on at least two selected trips. **Only on this trip** counts reports that appear on just that trip. When a selected trip lacks complete Traffic events coverage, both comparisons show **Unknown**. A lower count alone cannot tell you which trip will be faster.

While the briefing is open, it reads Home Assistant's cached reports once a minute. It pauses when the page is hidden, while you focus a result, or when your departure and trip choices differ from the displayed briefing. Select **Show briefing** to apply those changes. Reopen maps, forecasts and trends to update those views.

- **Forecast periods** opens the published periods for each road segment when the forecast feed is enabled.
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
