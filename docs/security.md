<!-- Copyright 2026 - Foobucket -->

# Privacy, permissions and storage

[Overview](../README.md) · [Report a vulnerability](../SECURITY.md) · [Notifications](notifications.md) · [Actions](actions.md)

The road reports are public. Your choice of roads, saved locations, departure times and recipients can reveal a daily routine. Start with a broad area and a neutral name such as **Morning drive**. Add precise locations or a detailed notification only where they help.

[Access](#who-can-see-or-change-what) · [Data flow](#where-your-data-goes) · [Retention](#how-long-data-stays) · [Backups](#exports-and-backups) · [Support](#prepare-a-support-report)

## Who can see or change what

| Role | Access |
| --- | --- |
| Home Assistant user | Can see permitted entities, their attributes and camera views. The dashboard card uses the states visible to that user. A visible entity name, location or calendar entry can disclose the route. |
| Home Assistant administrator | Can configure scopes, use the route editor, inspect matches, duplicate scopes, export settings and call all six [traffic actions](actions.md). Administrator checks run on the server. |
| Administrator who saved a notification profile | Can view, edit, test, mute or delete that profile and see its recent decisions. Another administrator has their own profile list. The name on the profile grants no rights. |
| Automation running in system context | Can call the traffic actions. A script run with a user’s context inherits that user’s permissions. Review who can trigger an automation, read its response or receive forwarded data. |
| Notification recipient | Can read the delivered content. A Companion app button opens the panel. Acting on a decision requires the profile owner’s signed-in administrator account. |
| Someone with access to configuration files, backups or code running inside Home Assistant | May be able to read saved credentials, routes and profiles. Treat this access as trusted. The profile list only separates users in the application. |

A dashboard with fewer cards can still leave underlying entities accessible. Check the actual permissions of a shared tablet or guest account. The number of individual entities you select also leaves the full set of matching reports available to administrator actions.

## Where your data goes

| Connection | What crosses it |
| --- | --- |
| Home Assistant → UDOT Traffic | Statewide feed requests go to `https://www.udottraffic.utah.gov` using the developer key as a query parameter. Metadata requests reject redirects. Filtering by radius, corridor, zone and direction happens in Home Assistant. |
| Browser → Home Assistant | The route editor sends drafts for validation and preview. It draws the route and report map locally without an external tile service. Other maps, including Home Assistant’s own location picker, can have separate map providers. |
| Home Assistant → camera host | Opening a view can reveal which camera was requested. A separate image session uses HTTPS on port 443 and sends no developer key. It accepts `udottraffic.utah.gov` and `www.udottraffic.utah.gov` and rechecks up to three redirects. |
| Home Assistant → selected notification destination | The destination receives the rendered title and message. Companion devices can also receive an opaque thread tag and a link back to the panel. A script, phone service or cloud speech provider can forward or retain the content. |

### What to check before sharing a device

- **Maps and actions.** A briefing can include incidents that have no individual entity. A GeoJSON response can include report coordinates, detours and historical plow trails. Review any dashboard, script or voice assistant that publishes a response.
- **Cameras.** Treat Home Assistant image URLs as private. A link can include a camera access token. The gallery can wait for you to request visible views. Keep that setting on for a shared or metered device. A retrieval time says when the image arrived. UDOT can repeat an older frame.
- **Notifications.** Delivery starts disabled. **Private** uses generic text in both the title and body. Persistent notifications always use this format because other users may see them. A detailed message can appear on lock screens and in logs. No image is attached.
- **Scripts and speakers.** A script whose ID starts with `script.udot_` can be selected as a destination. Review what the script does and where its output goes. Keep its inputs separate from executable commands. An explicit **Send test** runs the selected destination, even while delivery is disabled or quiet hours are active.

### When something goes wrong

UDOT responses and imported files are treated as untrusted input. Metadata downloads are limited to 16 MiB. The image handler checks the hostname, file type, raster headers, size and dimensions. It rejects images above 4 MiB or 16 million pixels. A missing or rejected image leaves the view without a new frame.

An unavailable feed cannot confirm a clear road. Check the latest successful update before relying on an old report. If a linked zone becomes unavailable, check the repair in Home Assistant. Restore the zone or deliberately choose a different location.

An inactive owner, lost administrator access or a missing target can stop automatic delivery. There is no automatic forwarding to a different destination. A timed-out call can still have delivered a message, so the integration skips automatic retries. **Accepted** means Home Assistant accepted the action. Check the device for receipt.

## How long data stays

| Data | Location and lifetime |
| --- | --- |
| API key and scope | Home Assistant keeps the key, saved coordinates or corridor, filters and preferences with the configuration entry until changed or removed. Each entry using the same key has its own copy. |
| Traffic cache | In memory, shared by scopes with the same key. The cache can keep the most recent complete data through a failed refresh. After the last consumer releases a key, the integration schedules eviction in 120 seconds. Reuse cancels that timer. |
| Camera stills | Shared memory cache of up to 32 entries and 12 MiB of image data. A successful still can be reused for 30 seconds. A failed request can delay another attempt for five seconds. Expired entries leave on the next lookup, eviction or final camera unload. |
| Notification profiles | Up to 32 per installation in `.storage/udot_utah.notifications`. Profiles retain owner and destination references, preferences and scope IDs. Disabling keeps the profile. Deleting it clears its local history. Removing a scope permanently deletes every profile that includes it. |
| Recent decisions | Up to 200 across the installation. Each includes a time, profile ID, opaque incident reference, change type, result and temporary action identifier. Entries older than 48 hours are pruned on load and during active minute checks. Complete messages and raw reports are excluded. |
| Delivery controls | Decision buttons expire after 30 minutes and are single-use. Snooze for 30 minutes or until the next eligible departure. **Skip next departure** skips one scheduled departure. **Pause through Friday** ends at midnight at the start of Saturday in the profile’s time zone. Acknowledgment and a regular profile mute last 24 hours. |
| Digest review and limits | The owner’s digest review token, scope IDs and change types for that review stay in memory for up to 30 minutes. Burst accounting covers ten minutes. Reading fingerprints and daily digest markers expire after 48 hours. |
| Held messages | Up to 256 pending items. Recovery is off by default. When enabled, the integration stores expiring fingerprints and matching metadata for eligible reports, including scope, source, change type, profile revision and expiry. It checks current data again before delivery. Treat fingerprints as private. They are not anonymous. |

Expiry controls whether the integration can use data. An older copy can remain in the notification file until the next write. Deleting a profile does not recall messages or clear prior backups, screenshots, exported files, script traces or device histories.

Sharing a phone notification can expose trip names, presence patterns or the time you normally leave. Start with **Private**, leave trip names off and use a neutral profile name. Mobile controls open Home Assistant for review. A link alone cannot change a rule. Confirm the action while signed in to the administrator account that owns the rule.

**Event trends** requests one trip’s matching event count from Home Assistant History. The chart is assembled in the browser. Camera retrieval times and the trip reading attributes `updated_at` and `oldest_update` remain available in live states but are excluded from new Recorder attributes. This does not purge existing history.

If you install an older release that cannot read your notification settings, delivery stays off and the newer file is left in place. Restore a compatible release or a matching backup, then restart Home Assistant and review the rules.

Home Assistant also manages its own history. For example, `udot_utah_report_changed` events can contain a title, road and direction. Even a `udot_utah_traffic_change` event with just IDs and times can identify a trip when combined with other data. Review [Recorder filters and retention](https://www.home-assistant.io/integrations/recorder/) if you want to limit which entities or events are stored.

## Exports and backups

**Export preset** is the starting point for sharing settings. It includes choices such as feeds, units, record limits and freshness thresholds. It excludes route geometry, road filters, favorites, aliases, destination settings and credentials. Review the file before sharing.

**Export private route** can include precise coordinates, route lines, per-feed settings and selected cameras. Keep it private. Neither export carries a developer key, a local zone binding or notification rules. Import creates an editable draft. Check the coverage and feeds in preview before saving.

A Home Assistant backup can contain the developer key, routes, profiles and history. Check encryption at each backup location and keep the recovery key separate. After restoring, check for old credentials, enabled rules and outdated device names. Keep only one copy of a restored installation delivering notices. [Home Assistant backup and recovery guide](https://www.home-assistant.io/common-tasks/general/backups/)

## Prepare a support report

1. Record the Home Assistant and UDOT Utah versions, the affected feed, approximate time and time zone. Describe the expected result and what happened.
2. Check **Feed available**, **Last successful update** and the matching count. For a missed message, note the reason under **Recent decisions**. For a camera, note the image status and retrieval time.
3. Review the integration diagnostics before attaching them. The integration includes configuration mode, distance, unit settings, feed names, counts, timing, error categories and whether a zone is linked. It omits the developer key, route, coordinates, raw reports and notification profiles.
4. Remove names, device and account IDs, route labels, precise locations and full URLs from other evidence. Crop maps and notification previews. Share a small example using a public landmark if the problem depends on geography.

Use [GitHub Issues](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/issues) for ordinary bugs. If someone could access another person’s information or perform an unauthorized action, use the [private reporting process](../SECURITY.md#report-a-vulnerability).

If a report changes before delivery, Home Assistant drops the superseded message and releases its delivery slot. Check recent decisions before testing again.

## Departure comparisons and previews

- The panel requests cached reports for selected trips. A comparison marker lives in the open panel and expires after 15 minutes. Vehicle numbers entered alongside posted limits stay in the browser. These inputs do not trigger external routing or geocoding.
- A temporary departure watch belongs to one enabled profile and can look ahead up to 24 hours. It ends when the notice is dispatched, at departure, on cancellation or when the integration restarts. It does not enable general notification recovery. A simulation never calls a recipient. A separate test send requires confirmation.
- Treat a notification queue, its deadlines and its destination as personal data. The profile owner can review or cancel eligible work. Editing a profile invalidates old controls. Restore a test backup offline until duplicate delivery has been disabled.
- A shared card displays only entities accessible to the signed-in user. Detailed departure comparisons remain in the administrator panel. Review who can edit or trigger scripts that use system permissions, especially scripts linked to shared speakers.
