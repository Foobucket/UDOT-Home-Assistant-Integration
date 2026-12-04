<!-- Copyright 2026 - Foobucket -->

# Release and Marketplace checklist

Use this checklist for releases of `Foobucket/UDOT-Home-Assistant-Integration`. The release and the shared Marketplace catalog review are separate milestones.

## Qualify the version

1. Check that the version in `custom_components/udot_utah/manifest.json` matches the intended release tag and that the [changelog](../CHANGELOG.md) describes the same version. The first stable tag is `v1.0.0`. Review the minimum Home Assistant version in `hacs.json`.
2. Run the [development checks](development.md). Record the exact revision and test environment. In a disposable Home Assistant configuration, install the release candidate, add a scope, change its options, and check the entities, actions, camera stills, and availability behavior that changed.
3. Follow the [first-results checklist](installation.md#check-your-first-results) when an authenticated UDOT instance is available. Record the feeds and camera views actually checked. Retain separate evidence for synthetic tests, authenticated acceptance, and Marketplace installation.
4. Check that the tagged source includes the integration folder, its `brand/icon.png` and `brand/icon@2x.png`, root `hacs.json`, README, and license. All runtime files belong inside `custom_components/udot_utah`. GitHub’s source archive is the release package.
5. Publish the integration code and synthetic examples. Users request their own credentials from UDOT. Check the terms attached to the relevant developer access before redistributing live data or camera images. [UDOT Traffic developer portal](https://www.udottraffic.utah.gov/developers/doc)

## Publish on GitHub

1. Keep the repository public and Issues enabled. Set an About description and relevant topics such as `home-assistant`, `hacs`, `traffic`, `udot`, and `utah`.
2. On the intended release commit, confirm that **hassfest**, **HACS**, and the [test workflow](development.md) pass. The HACS repository validator should run with all checks enabled. [Marketplace validation checks](https://contributors.home-assistant.io/marketplace/reference/validation/)
3. Publish a full GitHub release at the version tag. Use the corresponding changelog entry for release notes and put any required user steps first. Leave the pre-release flag off for a stable release. [Home Assistant release guidance](https://contributors.home-assistant.io/marketplace/guides/releases/)
4. Confirm that the release points to the verified commit and check the [release archive smoke test](../.github/workflows/release-smoke.yml). It installs the published source ZIP and opens the setup form in Home Assistant 2026.12.0. Use **Settings → Marketplace → Add from link** in a disposable Home Assistant configuration for a full Marketplace check. [Custom repositories](https://www.home-assistant.io/integrations/marketplace/#custom-repositories)

## Submit to the shared catalog

After the release and validation runs are visible on GitHub, the owner or a major contributor can open a pull request to [HACS default repositories](https://github.com/hacs/default). Add `Foobucket/UDOT-Home-Assistant-Integration` to its alphabetically sorted `integration` list. Complete the template with links to the full release and successful HACS and hassfest runs. Marketplace and HACS use that shared catalog. Users can install from the public repository link during review. [Catalog submission and review checklist](https://contributors.home-assistant.io/marketplace/guides/catalog/)
