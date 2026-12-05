<!-- Copyright 2026 - Foobucket -->

# Release and Marketplace checklist

Publish a verified GitHub release so users can install it through Marketplace or
manually. Submission to the shared Marketplace and HACS catalog follows the
release.

Home Assistant reads the Marketplace description and its artwork at the installed
version or, for a new installation, the latest stable release. Include README
changes and their assets in the same tag. [Marketplace repository details](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/marketplace/repositories/base.py#L1911-L1952)

[Qualify the version](#qualify-the-version) · [Publish on GitHub](#publish-on-github) · [Check the release archive](#check-the-release-archive) · [Submit to the shared catalog](#submit-to-the-shared-catalog)

## Qualify the version

1. Set the same version in `custom_components/udot_utah/manifest.json`,
   `pyproject.toml`, and the changelog. The release tag uses a `v` prefix, as in
   the first stable tag, `v1.0.0`. Check the minimum Home Assistant version in
   `hacs.json`. [Manifest](../custom_components/udot_utah/manifest.json) · [Project metadata](../pyproject.toml) · [Changelog](../CHANGELOG.md) · [Marketplace metadata](../hacs.json)
2. Run the development checks and verify the coverage report shows zero missed
   statements for the integration. Record the commit and test environment. In a
   disposable Home Assistant configuration, install the candidate, add a scope,
   change its options, and exercise any affected entities, actions, camera stills,
   or availability behavior. [Development checks](development.md#tests-and-release-checks)
3. If you have a UDOT key, run the first-results checklist. Record which feeds
   returned data and which camera views opened. Keep the results of synthetic
   tests, live UDOT checks, and Marketplace installation checks separate.
   [Check your first results](installation.md#check-your-first-results)
4. Check that GitHub's source ZIP includes `custom_components/udot_utah/`, its
   `brand/icon.png` and `brand/icon@2x.png`, and the root `hacs.json`, `README.md`,
   and `LICENSE`. Keep all runtime files inside `custom_components/udot_utah/`.
5. Publish integration code and synthetic examples. Users obtain their own keys
   from UDOT. Check the terms of the relevant developer access before
   redistributing live data or camera images. [UDOT Traffic developer portal](https://www.udottraffic.utah.gov/developers/doc)

## Publish on GitHub

1. Confirm the repository is public and Issues are enabled. Check the About
   description and topics such as `home-assistant`, `hacs`, `traffic`, `udot`, and
   `utah`.
2. Verify **Tests**, **hassfest**, and **HACS** on the intended release commit.
   The HACS job runs for the `integration` category with all checks enabled.
   [Tests workflow](../.github/workflows/tests.yml) · [Marketplace validation checks](https://contributors.home-assistant.io/marketplace/reference/validation/)
3. Publish the GitHub release at the version tag. Use the corresponding changelog
   entry as the release notes and put any required user steps first. For a stable
   release, leave **Set as a pre-release** unchecked. [Home Assistant release guidance](https://contributors.home-assistant.io/marketplace/guides/releases/)
4. Confirm the tag resolves to the verified commit and the smoke test passes for
   that published release. For a full Marketplace installation check, install
   from the repository link through **Settings → Marketplace → Add from link**
   in a disposable Home Assistant configuration. [Custom repositories](https://www.home-assistant.io/integrations/marketplace/#custom-repositories)

## Check the release archive

| GitHub event | Archive tested |
| --- | --- |
| Push to `main`, including documentation or artwork | Source ZIP for the exact pushed commit. |
| Published release | Source ZIP for the published tag. |
| Manual dispatch with a published release tag | Source ZIP for the supplied tag. |

The [release archive smoke test](../.github/workflows/release-smoke.yml) checks
the archive layout and version, installs the integration using Home Assistant's
Marketplace archive extractor, and opens the setup form in Home Assistant 2026.12.0.
For version 1.3 and later, it also verifies the setup form accepts all three unit
choices and defaults to **Follow Home Assistant**. The job runs in a disposable
configuration and finishes before it needs a UDOT key.

> [!IMPORTANT]
> The smoke test uses the complete GitHub source ZIP, including documentation
> and artwork. Keep the ZIP and its total unpacked contents at or below
> 25,000,000 bytes each, with no more than 500 ZIP entries.

## Submit to the shared catalog

Once the release and passing checks are visible on GitHub, the repository owner
or a major contributor can submit a catalog pull request.

1. Add `Foobucket/UDOT-Home-Assistant-Integration` in alphabetical order to the
   `integration` list. [HACS default repositories](https://github.com/hacs/default)
2. Complete the pull request template with links to the full release and passing
   HACS and hassfest runs. [Catalog submission and review checklist](https://contributors.home-assistant.io/marketplace/guides/catalog/)

Marketplace and HACS use this shared catalog. While the submission is under
review, users can [install from the public repository link](installation.md#install-through-marketplace).
