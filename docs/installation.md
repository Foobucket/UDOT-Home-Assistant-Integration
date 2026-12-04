<!-- Copyright 2026 - Foobucket -->

# Install UDOT Utah

Start with a UDOT Traffic developer key and Home Assistant **2026.12.0 or newer**. Install from GitHub through Marketplace or copy the integration folder yourself.

[Get a key](#get-a-udot-traffic-developer-key) · [Marketplace](#install-through-marketplace) · [Manual install](#manual-installation) · [First results](#check-your-first-results)

## Get a UDOT Traffic developer key

1. Create a My Traffic account using an email address or mobile number, or sign in if you have an account. [Create a UDOT Traffic account](https://www.udottraffic.utah.gov/my511/register)
2. While signed in, open the developer page and find **Developer API Key**. Follow the request form’s instructions. [UDOT Traffic developer portal](https://www.udottraffic.utah.gov/developers/doc)
3. If the form asks for a reason, describe what you plan to do. Use this example if it matches your intended use.

   > I would like to see alerts on my own dashboard. This key would exclusively be used for personal, non-commercial functions.

4. Return to **Developer API Key** to find the key details, then enter the key in Home Assistant during setup. Keep it with your credentials and omit it from screenshots and reports.

UDOT documents ten metadata requests per 60 seconds. Scopes using the same key in one Home Assistant instance share requests. If you also use that key in another integration, script, or instance, check the combined usage when troubleshooting throttling. [UDOT Traffic API documentation](https://www.udottraffic.utah.gov/developers/doc)

## Install through Marketplace

Default catalog inclusion is pending. Use the repository link to install now. Marketplace will recognize your installation when the integration joins the catalog. [Open UDOT Utah in Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Foobucket&repository=UDOT-Home-Assistant-Integration&category=integration)

1. In Home Assistant, go to **Settings → Marketplace → Add from link**. Follow the GitHub connection prompt if it appears.
2. Under **GitHub link**, enter `Foobucket/UDOT-Home-Assistant-Integration` and select **Add**. If asked for the type, choose **Integration**.
3. Open **UDOT Utah** and select **Install**. Restart Home Assistant if prompted, then add a scope. [Home Assistant Marketplace instructions](https://www.home-assistant.io/integrations/marketplace/#custom-repositories)

## Manual installation

1. Use a local source copy or download and unpack the source for the version you want. [UDOT Utah releases](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/releases)
2. Copy the entire `custom_components/udot_utah` folder into `custom_components` in your Home Assistant configuration directory. Create `custom_components` if needed.
3. On Home Assistant OS, the resulting path is `/config/custom_components/udot_utah/manifest.json`. For other installation types, use your own [configuration directory](https://www.home-assistant.io/docs/configuration/#to-find-the-configuration-directory).
4. Restart Home Assistant. [Add your first scope](#add-your-first-scope)

## Add your first scope

[Open the UDOT Utah setup form in Home Assistant](https://my.home-assistant.io/redirect/config_flow_start/?domain=udot_utah) after installation, or follow the steps below.

1. Open **Settings → Devices & services → Add integration**, search for **UDOT Utah**, and select it.
2. Enter your **UDOT Traffic Developer API Key** and a **Scope name** such as `Local roads`. For **Geographic coverage**, choose **Radius around a location**.
3. Set the center with the **Location** map picker and enter a **Radius (km)**. The initial feed choices include **Traffic events**, **Public alerts**, **Current road conditions**, and **Traffic cameras**. Pick the feeds you want for this scope. [Scope choices and examples](user-guide.md#choose-what-to-monitor)
4. To follow another route or monitor the entire state, repeat setup with a distinct scope name. Scopes can reuse the same developer key.

## Check your first results

Your scope appears as soon as one of its enabled feeds loads. Allow a minute or two for the rest to fill in automatically. During that time, **Feed available** may show **Waiting for the first UDOT update** in its attributes.

1. Open **Settings → Devices & services → UDOT Utah** and select the scope you added.
2. Open one of its source devices. Check **Feed available**, **Last successful fetch**, and **Matching records**. A healthy feed can have zero matches. An unavailable feed may include an error in its state attributes. **Records per feed** limits the individual records Home Assistant can show as entities. **Matching records** counts the whole scope for that feed.
3. Compare a familiar road segment or report with the [UDOT Traffic map](https://www.udottraffic.utah.gov/map). The site and Home Assistant can differ in update time and scope.
4. Check another feed. If you enabled **Traffic cameras**, open a still image for a view within your scope. [Troubleshooting](user-guide.md#troubleshooting)

## Update or remove

To update a Marketplace installation, use **Settings → Updates**. Follow Home Assistant’s restart prompt when one appears. For a manual installation, back up your configuration, replace the folder with the one from the new release, and restart Home Assistant.

To remove the integration, remove each UDOT Utah entry in **Settings → Devices & services**, then update any automations or cards that use its entities. Uninstall a Marketplace copy from its repository page. For a manual copy, remove `custom_components/udot_utah` and restart Home Assistant.
