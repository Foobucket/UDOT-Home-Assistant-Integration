<!-- Copyright 2026 - Foobucket -->

# Dashboards and trip briefings

[Overview](../README.md) · [Install](installation.md) · [User guide](user-guide.md) · **Dashboards** · [Notifications](notifications.md)

Use the **UDOT Utah** card to follow one trip on a shared tablet. Choose a [dashboard recipe](#six-native-dashboards) to compare trips with built-in cards. Administrators can also open **UDOT Utah** in the sidebar for [trip briefings, maps and route editing](#check-a-departure).

![A dashboard card with example closure and winter readings](assets/udot-card.png)

*This card and the briefing below use invented reports in a browser test. Check UDOT for current travel restrictions.*

## Add the UDOT Utah card

1. After [setting up a trip](installation.md), refresh the browser or reopen the Companion app.
2. Edit a dashboard. Select **Add card**, search for **UDOT Utah** and choose an entity from the trip.
3. Keep **Only trip summaries** on for a quick overview. To choose individual reports, turn it off and add the entities in travel order.
4. Save the card. Tap any row to open the Home Assistant entity dialog.

The card uses states available to the signed-in user. It needs no API key, route coordinates, JavaScript resource entry or administrator panel. Check the dashboard with the intended account before putting it on a shared screen.

| Setting | When to use it |
| --- | --- |
| `scope_entity` | Use one entity to select a trip, even if you rename the trip later. |
| `entities` | Show a list in the specified order. If you also select a trip, only matching entities appear. |
| `summary_only` | Hide individual reports. With the gallery enabled, camera tiles still appear. |
| `gallery` | Add [camera stills](#build-a-camera-wall) and links to their entity dialogs. |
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

For a single gallery, enable **Camera gallery** on the UDOT Utah card. Choose **Load visible views** when you want pictures. The card requests stills through Home Assistant, skips off-screen tiles and pauses refreshes while the page is hidden. A loaded image can repeat. The displayed load time tells you when the browser received it. Check any time shown inside the picture separately.

```yaml
type: custom:udot-utah-trip
title: Canyon views
entities:
  - camera.my_canyon_east
  - camera.my_canyon_summit
gallery: true
low_data: true
```

### Add reading history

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

![Administrator briefing with an example scheduled closure and recent readings](assets/udot-briefing.png)

Choose **UDOT Utah → Briefing**. Open **Departure and comparison**, choose a departure in your device’s time zone and optionally check up to three other trips. Select **Show briefing**. The results use your Home Assistant time zone. Comparing trips highlights shared incidents and missing coverage. Future departures check published windows against the current reports.

- **Forecast periods** opens the published periods for each road segment when the forecast feed is enabled.
- **Show map** draws reported points and lines. Check **Include plow trails** or **Include detours** before drawing to request those extra layers. Review unavailable feeds and omissions above the map.
- Use **Layer** to narrow the map. Choose a report from the list to center it, use **+** or **−** to change scale and choose **Fit** to reset. Numbered circles group nearby points. Dashed lines show detours and dotted lines show past plow fixes.

## Edit a trip

1. In **Routes**, choose the saved trip, then a radius, statewide coverage or **Draw corridor**. For a radius, choose a Home Assistant zone or enter fixed coordinates.
2. For a corridor, tap to add points or enter longitude and latitude and select **Append**. Drag a point or choose its number, edit the coordinates and select **Replace**. Use **Earlier** or **Later** to reorder it. The buffer extends to each side. Straight lines connect your points, including around curves, so use enough points to follow the road.
3. Use **New line** for a disconnected segment. **Reverse** changes the travel order. **Undo**, **Redo** and **Fit** help recover from editing mistakes. To import WGS84 lines, paste the GeoJSON and select **Use GeoJSON**. Each line needs at least two longitude–latitude pairs.
4. Review the feeds. Expand a feed for its own limit, road and direction filters, coverage and favorites. Save newly enabled feeds once before searching for favorites. For numeric event mileposts, set one road and both endpoints.
5. Select **Preview changes**. Check selected records, estimated entities, unavailable favorites and any feeds about to be removed. Saving clears the individual filters and favorites for removed feeds. **Save trip** applies the reviewed draft. Further edits require a new preview. Switching trips or tabs discards unsaved changes.

Under **Copy or transfer saved settings**, **Duplicate** creates a separate trip. **Export preset** leaves local coverage out. **Export private route** can identify your home or commute. Protect that file. **Import draft** lets you review the settings before applying them. Set up [notification profiles](notifications.md) separately.

## When a card is missing

- If Home Assistant cannot find `udot-utah-trip`, confirm at least one loaded scope has **Use the UDOT Utah panel and dashboard card** enabled. Reload the browser after changing this setting or updating the integration. Keep the native dashboards available if you disable the enhancements.
- If a trip is empty, check that the anchor entity belongs to UDOT Utah and the signed-in user can see it. Check the individual entity list and turn off **Only trip summaries** if needed.
- If the sidebar is missing for a household member, use the dashboard card. Editing routes, comparing raw reports and managing notification profiles require an administrator.
- If the panel reports a conflicting edit or a version change, refresh, reopen the trip and review the latest saved settings before editing again.
