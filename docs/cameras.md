<!-- Copyright 2026 - Foobucket -->

# Traffic cameras

[Overview](../README.md) · [Choose a route](routes.md) · **Cameras** · [Camera wall](dashboards.md#build-a-camera-wall)

Open a camera entity to see a larger still. Home Assistant checks for a new image about every 30 seconds while the view is open. A road camera can publish the same photo for several minutes. Check the time printed on the image, when present, before using it to judge current conditions.

## Keep the same views

In a dashboard, edit the **UDOT Utah** card. Enable **Camera gallery** and choose **Favorite cameras first** from the views on that card. Set **Refresh stills every (seconds)** from 30 to 600. Try 120 seconds for a wall display. If **Load images on request only** is selected, request images first. Select **Full screen** to check the location and time. Your card preferences apply to this display. To control which camera entities exist for a trip, pin them in the route editor.

If you open **UDOT Utah → Cameras** during startup, leave the tab open. The list fills in as Home Assistant loads your visible cameras. If it stays empty, check the selected trip, its camera limit and your access to the camera entities.

In **UDOT Utah → Routes**, expand **Traffic cameras**. Search for the location, select the views you need and choose **Pin selection**. Preview and save. A camera with two views can create two entities but takes one favorite slot. The camera’s direction describes where it points.

Where a weather station supplies a camera reference, the picker can associate the station with a camera using the agency and source ID together. Duplicate or incomplete references do not identify a camera. Look through nearby locations manually in that case.

## Read image health

In **Settings → Tools → States**, look up the camera’s `image_status` attribute. Home Assistant can hide attributes of unavailable entities.

| Value | Meaning |
| --- | --- |
| `not_requested` | Home Assistant has not retrieved this view yet. Open it to request a still. |
| `retrieved` | A request returned an approved image. |
| `repeated` | Two separate downloads returned identical image bytes. A cache hit alone does not count. |
| `failed` | The last attempt did not supply a usable image. A dashboard may still show the previous still. |
| `unavailable` | The view has no usable address, has been disabled or has left your current selection. |

**Last retrieved** (`last_retrieved`) is Home Assistant’s successful download time. The camera may have taken the picture much earlier. Check **Traffic cameras → Feed available** separately for the health of the location list.

## Network and privacy

Camera traffic has its own HTTP session without your developer key. Only approved UDOT HTTPS addresses are supported. Every redirect must pass the same checks. Home Assistant shares concurrent downloads and a short memory cache across trips on this instance. There are at most four concurrent downloads, 32 cache entries and 12 MiB of cached images. An individual image is limited to 4 MiB and 16 million pixels.

Loading a still contacts UDOT and can disclose which camera you chose. The integration keeps no image archive. Notification profiles use text and authenticated navigation. Check your dashboard and camera permissions before sharing a tablet. [Security and privacy](security.md)
