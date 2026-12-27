<!-- Copyright 2026 - Foobucket -->

# Traffic cameras

[Overview](../README.md) · [Choose a route](routes.md) · **Cameras** · [Camera wall](dashboards.md#build-a-camera-wall)

Open a camera entity to see a larger still. Home Assistant checks for a new image about every 30 seconds while the view is open. A road camera can publish the same photo for several minutes. Check the time printed on the image, when present, before using it to judge current conditions.

## Keep the same views

Edit the **UDOT Utah** dashboard card. Enable **Camera gallery** and choose **Favorite cameras first**. The card loads images on request by default. Select **Load visible views** to start. Choose **Pause** for one view or **Pause all** for the gallery. Select **Resume** or **Resume all** when you want updates again.

Set **Refresh stills every (seconds)** from 30 to 600. Try 120 seconds for a wall display. Select **Full screen** to check the location and time. Card preferences apply to this display. Pin a view in the route editor to keep its camera entity on a trip.

If you open **UDOT Utah → Cameras** during startup, leave the tab open. The list fills in as Home Assistant loads your visible cameras. If it stays empty, check the selected trip, its camera limit and your access to the camera entities.

In **UDOT Utah → Routes**, expand **Traffic cameras → Favorites**. Search by title or ID and choose **Find records**. Select **More results** to continue through the list. Choose the views you want and select **Pin selection**. Preview and save. A camera with two views can create two entities but takes one favorite slot. The camera’s direction describes where it points.

Where a weather station supplies a camera reference, the picker can associate the station with a camera using the agency and source ID together. Duplicate or incomplete references do not identify a camera. Look through nearby locations manually in that case.

## Restore a missing favorite

If UDOT changes the views at one location, a saved view can disappear even though its location still matches. After two complete camera lists show the same missing, disabled or unsupported favorite, check **Settings → System → Repairs**.

1. Open **UDOT Utah → Routes**, choose the trip and select **Preview changes**.
2. Check whether the camera is outside your filters, the view is missing or disabled, or the address is unsupported. If the camera list is unavailable, wait for a complete update.
3. To wait for the original view, leave the pin in place. Its slot stays reserved. A different view at the same location cannot take its place.
4. To switch views, find the location in **Traffic cameras → Favorites**, select the replacement and choose **Pin selection**. Review the preview and save the trip.

The repair clears when the original view returns or you remove or replace the affected pin. A single failed image request does not create a repair.

## Read image health

In **Settings → Tools → States**, look up the camera’s `image_status` attribute. Home Assistant can hide attributes of unavailable entities.

| Value | Meaning |
| --- | --- |
| `not_requested` | Home Assistant has not retrieved this view yet. Open it to request a still. |
| `retrieved` | A request returned an approved image. |
| `repeated` | Two separate downloads returned identical image bytes. A cache hit alone does not count. |
| `failed` | The last attempt did not supply a usable image. A dashboard may still show the previous still. |
| `unavailable` | The view has no usable address, has been disabled or has left your current selection. |

**Last retrieved** (`last_retrieved`) shows the most recent successful download. **Last failure** (`last_failed`) records the most recent unsuccessful attempt. Opening the same cached image leaves the download time unchanged. After a failure, a retained still may be older than conditions on the road. Check the time in the photo if one is visible. Home Assistant does not know when the camera captured it.

If UDOT changes the image address, the integration clears the old view’s times and ends the old stream. Reopen the camera to request the new view. Check **Traffic cameras → Feed available** separately for the health of the location list.

## Network and privacy

Camera traffic has its own HTTP session without your developer key. Only approved UDOT HTTPS addresses are supported. Every redirect must pass the same checks. Home Assistant shares concurrent downloads and a short memory cache across trips on this instance. There are at most four concurrent downloads, 32 cache entries and 12 MiB of cached images. An individual image is limited to 4 MiB and 16 million pixels.

Loading a still contacts UDOT and can disclose which camera you chose. The integration keeps no image archive. Notification profiles use text and authenticated navigation. Check your dashboard and camera permissions before sharing a tablet. [Security and privacy](security.md)
