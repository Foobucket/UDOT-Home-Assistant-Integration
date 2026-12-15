<!-- Copyright 2026 - Foobucket -->

# Security and privacy

[Report a vulnerability](#report-a-vulnerability) · [Protect your developer key](#protect-your-developer-key) · [Share diagnostics safely](#share-diagnostics-safely)

## Report a vulnerability

Use **Report a vulnerability** on the repository’s Security page if GitHub offers
the private form. If the form is unavailable, open an issue asking for a private
contact and keep the vulnerability details for that channel. Include the affected
versions, impact, and reproduction steps in the private report. [Repository security](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/security)

For a regular bug, include your UDOT Utah and Home Assistant versions, the
affected feed, what happened, and steps to reproduce it. Attach reviewed
diagnostics where useful. [GitHub Issues](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/issues)

## Protect your developer key

Enter your UDOT Traffic developer key in the Home Assistant integration form.
Home Assistant stores it in the configuration entry. Treat backups, request
URLs, and screenshots that contain the key as sensitive.

If a key is exposed, replace it through your UDOT account. Then update Home
Assistant using the option for your situation.

| Situation | What to do |
| --- | --- |
| UDOT rejects the old key | Follow the repair prompt. It updates all scopes sharing the rejected key on this Home Assistant installation. |
| UDOT still accepts the old key | Open **Reconfigure** on a scope and select **Also update other scopes that use the current key** when entering the replacement. |
| The key is used on more than one installation | Update each Home Assistant installation separately. |

Camera snapshots use a separate session without the developer key. The integration
accepts HTTPS image URLs from the two UDOT Traffic hostnames and checks redirects,
file sizes, raster headers, and dimensions. Treat a camera link copied from Home
Assistant as private. It may contain a token that grants access to the image.

## Share diagnostics safely

Integration diagnostics show feed names, the configured radius or corridor buffer
in the scope’s units, record and entity counts, fetch times, and retry timing. They omit the
developer key, route, center coordinates, and raw feed payloads. Review diagnostics
and screenshots before attaching them to an issue. Dashboards and automation traces
can contain local travel details. Entity names can include a road, a camera location,
or part of an advisory. Check those labels before sharing screenshots.

The briefing, report, and GeoJSON actions can return scoped travel details beyond
the individual entities on a dashboard. User calls require Home Assistant
administrator access, and automations running in system context can call the
actions. Limit access to any scripts, automations, or destinations that publish
their responses. [Action permissions and examples](docs/user-guide.md#get-a-briefing-or-export-geometry)
