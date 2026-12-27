<!-- Copyright 2026 - Foobucket -->

# Release and Marketplace checklist

UDOT Utah joined the shared Marketplace and HACS catalog in [hacs/default#15646](https://github.com/hacs/default/pull/15646).
Publish a GitHub release to deliver an update. A push to `main` or a tag by
itself leaves Marketplace users on the previous release.

Home Assistant reads the Marketplace description and its artwork at the installed
version or, for a new installation, the latest stable release. Include README
changes and their assets in the same tag. [Marketplace repository details](https://github.com/home-assistant/core/blob/2026.12.3/homeassistant/components/marketplace/repositories/base.py#L1911-L1952)

[Qualify the version](#qualify-the-version) · [Publish on GitHub](#publish-on-github) · [Check the release archive](#check-the-release-archive) · [Verify the Marketplace update](#verify-the-marketplace-update)

## Documentation updates between releases

Keep the existing version and tag for corrections to guides. Check the examples
against the stable version, stage the intended files and run the [repository
checks](development.md#tests-and-release-checks). After pushing, verify **Tests**,
**Marketplace validation**, **Release archive smoke test** and the follow-up
**Clean up Actions caches** run for the new commit. The updated guides appear
on GitHub. An existing release ZIP and the README served from its tag stay unchanged.

## Candidate builds

Keep the previous stable release available while testing a preview. Match the version in the manifest, project, server asset URL, browser version check and frontend test fixture. Rebuild the frontend before tagging. Mark preview builds as GitHub prereleases and keep the stable release marked latest. Use the [field checklist](qualification.md) to record any optional device and live-service checks separately. After removing the prerelease suffix, rebuild the frontend and verify the final commit and archive.

## Qualify the version

1. Set the same version in `custom_components/udot_utah/manifest.json`,
   `pyproject.toml`, and the changelog. The release tag uses a `v` prefix, as in
   the first stable tag, `v1.0.0`. Check the minimum Home Assistant version in
   `hacs.json`. [Manifest](../custom_components/udot_utah/manifest.json) · [Project metadata](../pyproject.toml) · [Changelog](../CHANGELOG.md) · [Marketplace metadata](../hacs.json)
2. Run the development checks and verify the coverage report shows zero missed
   statements and branches for the integration. Record the commit and test environment. In a
   disposable Home Assistant configuration, install the candidate, add a scope,
   change its options, and exercise the affected entities and actions. For a
   camera change, check the dashboard still and leave the larger view open
   through a refresh. [Development checks](development.md#tests-and-release-checks)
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
2. On the intended `main` commit, verify **Tests**, **Marketplace validation**
   (both **hassfest** and **HACS**), **Release archive smoke test**, and
   [**Clean up Actions caches**](development.md#github-actions-storage). The HACS
   job runs for the `integration` category with all checks enabled.
   [Tests workflow](../.github/workflows/tests.yml) · [Marketplace workflow](../.github/workflows/marketplace.yml) · [Marketplace validation checks](https://contributors.home-assistant.io/marketplace/reference/validation/)
3. Create an annotated version tag on the verified commit and push it. Check the
   **Tests** and **Marketplace validation** runs for the tag.
4. Publish the GitHub release at the version tag. Use the corresponding changelog
   entry as the release notes and put any required user steps first. Link to
   guides at the release tag so the links work outside the repository. For a stable
   release, leave **Set as a pre-release** unchecked. [Home Assistant release guidance](https://contributors.home-assistant.io/marketplace/guides/releases/)
5. Confirm the tag resolves to the verified commit. Check the **Release archive
   smoke test** run triggered by the published release. It tests the tagged
   archive and checks that the version matches the tag. Review **Maintenance**
   after publication, including advisory warnings and the currently listed catalog version.

## Check the release archive

| GitHub event | Archive tested |
| --- | --- |
| Push to `main` or a `release/` branch, including documentation or artwork | Source ZIP for the exact pushed commit. |
| Published release | Source ZIP for the published tag. |
| Manual dispatch with a published release tag | Source ZIP for the supplied tag. |

The [release archive smoke test](../.github/workflows/release-smoke.yml) checks
the archive layout and version, installs the integration using Home Assistant's
Marketplace archive extractor, and opens the setup form in Home Assistant 2026.12.3.
For version 1.3 and later, it also verifies the setup form accepts all three unit
choices and defaults to **Follow Home Assistant**. For 2.2 it checks the packaged
planning and automation files. The container runs offline. It can open the setup
form without a key. Verify the public catalog, a connected installation and live
UDOT results separately.

> [!IMPORTANT]
> The [distribution check](../tools/distribution.py) limits the staged tree to
> 5,000,000 source bytes, 3,000,000 compressed bytes and 500 ZIP entries, including
> folders. Documentation and artwork count. GitHub's ZIP can differ slightly
> in size. The smoke test has a separate safety ceiling of 25,000,000 bytes
> each for the download and its unpacked contents.

## Verify the Marketplace update

Open **Actions → Maintenance → Compare the latest release with Marketplace and HACS**. Check the actual version returned for `udot_utah` in the shared feed. A successful job can report a pending update. Review its notices and warnings before declaring a version visible. The release and catalog use separate publication schedules.

To check again without publishing or rerunning the test suite, run this from
the repository root with GitHub CLI and Python 3.12 or later.

```sh
gh api repos/Foobucket/UDOT-Home-Assistant-Integration/releases/latest | python3 -B tools/maintenance.py catalog
```

To verify by hand, compare the [latest stable release](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/releases/latest)
with the [integration catalog](https://data-v2.hacs.xyz/integration/data.json).
Find entry `1483896156` and confirm `full_name` is
`Foobucket/UDOT-Home-Assistant-Integration` and `domain` is `udot_utah`.
Compare `last_version` with the release tag. Record the generator run link, the
catalog’s `Last-Modified` header and the entry’s `last_fetched` Unix timestamp.
These times describe different steps. A rebuilt catalog can still contain a
previous scan of a specific repository.

The job prints the stable release time, catalog file time when supplied, last repository check and most recent [generation run](https://github.com/hacs/integration/actions/workflows/generate-hacs-data.yml). If generation stopped or the file predates the release, check the upstream run before changing a tag. If the entry was checked later but still differs, verify the manifest, tag and repository identity. A missing timestamp leaves the cause uncertain. Catalog inclusion alone cannot show which version a particular installation has read.

Allow several hours for a stable release to appear. HACS generates catalog data
every four hours, and Home Assistant refreshes it every six hours. Routine releases
use the existing catalog entry. [How releases reach users](https://contributors.home-assistant.io/marketplace/guides/releases/#how-a-release-reaches-users) · [Shared catalog](https://contributors.home-assistant.io/marketplace/guides/catalog/)

1. In a disposable Home Assistant configuration, sign in as an administrator.
   Open **Settings → Marketplace**, search for **UDOT Utah**, and check the
   version, README, and artwork. [Marketplace instructions](https://www.home-assistant.io/integrations/marketplace/#finding-something-to-install)
2. Test a [new installation](installation.md#install-through-marketplace) and
   confirm the setup form opens.
3. On a test system running the previous release, open **Settings → Updates**.
   Check the release notes, install the update, and restart Home Assistant.
   Confirm that existing scopes, custom entity names, dashboards, and automations
   still work.

To test a pre-release update, open **Settings → Devices & services → Marketplace**
and select the repository’s device. Enable the **Pre-release** entity, then turn
on its switch. [Marketplace update settings](https://www.home-assistant.io/integrations/marketplace/#keeping-installations-up-to-date)
