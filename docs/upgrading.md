<!-- Copyright 2026 - Foobucket -->

# Upgrade to UDOT Utah 2.2

[Overview](../README.md) · [Install](installation.md) · [What changed](../CHANGELOG.md) · [Restore a backup](#restore-a-backup)

**Requires Home Assistant 2026.12.3 or newer.** Keep your existing UDOT Utah entries. The integration can read version 1.4, 2.0 and 2.1 settings directly. Your API key stays in Home Assistant. Removing and recreating a scope gives it a new identity and can break references to its entities.

| Coming from | After the update |
| --- | --- |
| 2.1 | Existing trip actions keep their original instant check. Set a drive duration in the editor and try [comparing departures](departures.md). Try one notification simulation before changing delivery. Review any unresolved camera views and refresh older tabs. |
| 2.0 | Refresh any open dashboard. Review existing profiles under **UDOT Utah → Notifications**. Enabled rules stay enabled. Departure reminders, presence conditions and recovery of held reports start off. |
| 1.4 | Check existing entities first. Turn on **Trip summaries** in the options for each scope where you want additional sensors. Your automations continue to run independently of new notification profiles. |

For a rollback, restore the configuration and integration together. Older versions cannot read every new profile field. Replacing just the integration folder with an older copy can prevent notifications from loading.

## Before updating

1. Confirm your Home Assistant version in **Settings → System → Repairs → ⋮ → System information**. If you also need to update Home Assistant, back up before that update and verify your existing UDOT scopes afterward.
2. Open **Settings → System → Backups** and choose **Backup now**. If prompted, finish backup setup. Create a manual backup that includes Home Assistant settings. Select every available component for a full system backup. Name it **Before UDOT Utah 2.2** and wait for it to finish.
3. Open **Show all backups**, check the backup’s date and contents, and save a copy off the Home Assistant host. Keep the emergency kit for the encryption key in a separate secure location. Downloads may contain decrypted credentials and private locations. [Home Assistant backup instructions](https://www.home-assistant.io/common-tasks/general/backups/)
4. Save copies of any blueprints or dashboards you edited. Note one familiar entity ID, its display units and the scope name. These make good checks after restarting.

## Install the update

| How you installed UDOT Utah | What to do |
| --- | --- |
| Marketplace | Open **Settings → Updates**, select UDOT Utah, check the offered version and install the update. Follow the restart prompt. |
| Earlier HACS installation | Use the existing installation’s update control if available. Check which manager owns the installation before adding another copy. |
| Manual | Download the [release archive](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/releases), replace the complete `custom_components/udot_utah` directory, including `www`, and restart Home Assistant. [Check the installation path](installation.md#manual-installation) |

Refresh the browser after restarting. Reopen the Companion app if it still shows the previous interface. Give each enabled feed time to receive its first complete update.

### I still see the previous version

Check the [latest stable release](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/releases/latest) and [check the catalog entry](releasing.md#verify-the-marketplace-update). If the catalog still lists the previous release, wait for the next catalog update. If it lists the new release, allow your installer to refresh and check **Settings → Updates** or your existing HACS installation again. Confirm your Core version meets the release requirement. Keep your existing entry and use the same installer throughout.

## Check your existing setup

- Open **Settings → Devices & services → UDOT Utah**. Confirm your scope names, selected feeds and coverage. Check **Feed available** and **Last successful update** on one device.
- Check a dashboard and an automation using the entity ID you saved. Custom entity and device names, area assignments, disabled entities, explicit units and precision settings stay with the existing registry entries.
- Scopes set to **Follow Home Assistant** continue to use the home’s units. An older entry without a stored unit choice retains US customary units. A sensor’s own unit override takes precedence for that sensor.
- **Trip summaries** keeps your existing choice. Enable it for additional schedule and winter entities. The [trip actions](actions.md#get-a-trip-summary) work independently.
- Personal notifications are opt-in. Existing automations still run. Review overlapping rules before enabling a profile to avoid duplicate messages. [Notification settings](notifications.md)
- To keep only the standard Home Assistant interface, turn off **Use the UDOT Utah panel and dashboard card** in every scope and refresh the browser. Shared controls remain registered while any scope uses them.

## Templates and copied automations

Existing calls to `get_briefing`, `get_report` and `get_geojson` retain their input fields. The original `udot_utah_report_changed` event keeps its four change values. Automations that refer to entity IDs can continue using them. Update any template that searches by display name or assumes every report has a known closure flag.

| Existing example | Recommended check |
| --- | --- |
| Full closure notification | Re-import the blueprint to use details from every matching closure. The trigger still fires when the aggregate flag goes from off to on. |
| Traffic event and alert changes | Keep this for the original change event. To catch an additional closure while the first remains reported, use the [individual change automation](automations.md#catch-the-second-closure). |
| Copied YAML or dashboards | Compare your copy with the published example and merge the changes you need. Check the entity IDs and response variables before enabling the automation. |

Re-importing a blueprint can replace your edits. Save them first. A blueprint update cannot rewrite a standalone YAML automation. [Blueprint and voice recipes](automations.md) · [Entity inventory](reference.md)

## Restore a backup

> [!WARNING]
> Restoring a backup replaces the selected configuration and can undo unrelated work. Save any changes you want to keep separately before restoring.

1. If only the new panel is affected, try a browser refresh or turn off the panel option. If one feed is unavailable, check **Settings → System → Repairs** and the [troubleshooting guide](user-guide.md#troubleshooting) first.
2. To return to the previous installation, open **Settings → System → Backups → Show all backups**. Select the backup made before the update. If the backup is on your computer, use **⋮ → Upload backup** first.
3. Check the date and select what to restore. Include Home Assistant settings to restore the integration files, stored entries, registry and automations together. For a full rollback, select the complete backup. Supply the corresponding encryption key when prompted and confirm the restore.
4. Allow the restore and restart to finish. Sign in, refresh the browser and verify the installed version, scope names, selected entity and automations. Check that notification destinations still match your intentions.
5. If the original host cannot start, follow [Home Assistant’s restore instructions](https://www.home-assistant.io/common-tasks/general/backups/) during onboarding on the replacement installation.

Use a backup for rollback. Installing older files over the new configuration can leave newer settings or resources behind. [Marketplace version guidance](https://www.home-assistant.io/integrations/marketplace/)
