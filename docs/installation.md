<!-- Copyright 2026 - Foobucket -->

# Install UDOT Utah

[Overview](../README.md) · **Install** · [User guide](user-guide.md) · [Compare](utah-comparison.md) · [Action reference](actions.md)

Use Home Assistant **2026.12.0 or newer** and a personal UDOT Traffic developer key. The Marketplace installer adds UDOT Utah from GitHub. You can also [install it manually](#manual-installation).

[Get a key](#get-a-udot-traffic-developer-key) · [Marketplace](#install-through-marketplace) · [Manual install](#manual-installation) · [Set up a scope](#add-your-first-scope) · [Check first results](#check-your-first-results)

## Get a UDOT Traffic developer key

1. Sign in to UDOT Traffic. If you’re new, register with your email address or mobile number. [Create a My Traffic account](https://www.udottraffic.utah.gov/my511/register)
2. Open **Developer API Key** in the developer portal and request a key. The same page shows your key details. [UDOT Traffic developer portal](https://www.udottraffic.utah.gov/developers/doc)
3. If UDOT asks how you’ll use the key, describe your intended use. Use this example if it fits.

   > I would like to see alerts on my own dashboard. This key would exclusively be used for personal, non-commercial functions.

4. Copy the key for Home Assistant setup. Keep it private when sharing screenshots or logs.

UDOT allows **10 metadata requests per 60 seconds**. Scopes using the same key in one Home Assistant instance share downloads. If you use the key elsewhere, account for those requests when troubleshooting throttling. [UDOT Traffic API documentation](https://www.udottraffic.utah.gov/developers/doc)

## Install through Marketplace

1. Sign in as a Home Assistant administrator and open **Settings → Marketplace**.
2. Search for **UDOT Utah** or [open the Marketplace listing](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Foobucket&repository=UDOT-Home-Assistant-Integration&category=integration).
3. Select **Install**, review the version and any prompts, and confirm. Restart if prompted. If the setup form opens automatically, [enter your key and scope name](#add-your-first-scope).

If the listing is missing, use **Add from link** in Marketplace. Connect GitHub if prompted, enter `Foobucket/UDOT-Home-Assistant-Integration` in **GitHub link**, and choose **Integration** if asked. [Home Assistant Marketplace instructions](https://www.home-assistant.io/integrations/marketplace/#custom-repositories)

## Manual installation

1. Download the **Source code (zip)** for your chosen release and unzip it, or use an existing local source copy. [UDOT Utah releases](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/releases)
2. Copy the entire `custom_components/udot_utah` folder into `custom_components` in your Home Assistant configuration directory. Create `custom_components` if needed. [Find your configuration directory](https://www.home-assistant.io/docs/configuration/#to-find-the-configuration-directory)
3. Verify the resulting manifest path. Home Assistant OS uses this path.

   ```text
   /config/custom_components/udot_utah/manifest.json
   ```

4. Restart Home Assistant, then [add your first scope](#add-your-first-scope).

## Add your first scope

A scope is the area or route you follow. For a first check on I-15, try a **6-mile** radius around a familiar stretch.

1. In **Settings → Devices & services → Add integration**, select **UDOT Utah**. [Open the setup form in Home Assistant](https://my.home-assistant.io/redirect/config_flow_start/?domain=udot_utah)
2. Enter the **UDOT Traffic Developer API Key** and a **Scope name** such as `I-15 near home`. Set **Geographic coverage** to **Radius around a location**.
3. Under **Unit system**, keep **Follow Home Assistant** to use your home’s settings. For an I-15 scope that always uses miles, choose **US customary**. Choose **Metric** for kilometers. Continue to the coverage form.
4. Place the **Location** pin and enter the radius in the units shown. For the 6-mile example, enter `6` in **Radius (mi)**. In a metric scope, enter about `9.7` in **Radius (km)**. **Traffic events**, **Public alerts**, **Current road conditions**, and **Traffic cameras** are selected initially. Save the scope with the feeds you want.

To keep a canyon road on a separate dashboard, add UDOT Utah again and choose **Route corridor** with the same key. [Scope choices and route examples](user-guide.md#choose-what-to-monitor)

## Check your first results

> [!NOTE]
> Your scope appears when its first enabled feed loads. Give the rest a minute or two to fill in. A feed may show **Waiting for the first UDOT update** in its state attributes while it loads.

Open your scope under **Settings → Devices & services → UDOT Utah**. Open **I-15 near home · Traffic events** or the equivalent device for your scope. Check these three entities.

- **Feed available** tells you whether Home Assistant has a usable feed. When it’s off, open the entity’s attributes for the latest error.
- **Last successful update** tells you when Home Assistant last received a complete result.
- **Matching events** counts every event that matches your scope and filters. Other feeds use names such as **Matching cameras** and **Matching stations**. Zero is a valid result for a healthy feed. **Records per feed** sets how many matching records can appear individually.

If you enabled cameras, open a still image near your route. Compare a familiar road segment with the provider’s map, accounting for differences in update time and scope. [Find the right entity](entities.md) · [UDOT Traffic map](https://www.udottraffic.utah.gov/map) · [Troubleshooting](user-guide.md#troubleshooting)

## Update or remove

- **Update.** Use **Settings → Updates** for Marketplace installations and follow the restart prompt. For manual installations, back up your configuration, replace the `udot_utah` folder with the one from the new release, and restart Home Assistant.
- **After updating to 1.4.0.** Keep your existing scopes. The Traffic events count now appears as **Matching events** unless you renamed it. Automations that use entity IDs continue to work. [Check templates that use display names](entities.md#after-an-update) and [refresh any copied dashboards or blueprints](user-guide.md#use-the-included-examples).
- **Remove.** Remove each UDOT Utah entry in **Settings → Devices & services** and update any automations or cards that used its entities. Uninstall a Marketplace copy from its repository page. For a manual copy, remove `custom_components/udot_utah` and restart Home Assistant.

[Use UDOT Utah](user-guide.md) · [Compare The 511’s Utah provider](utah-comparison.md) · [Return to the overview](../README.md)
