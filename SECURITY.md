<!-- Copyright 2026 - Foobucket -->

# Security and privacy

Set the UDOT Traffic developer key in Home Assistant's integration form.
Home Assistant stores it in the configuration entry. Treat backup files,
request URLs, and screenshots that contain it as sensitive.

Diagnostics include selected feed names, match and rejection counts, fetch times,
retry timing, and entity totals. They omit the
key, route, center coordinates, and raw feed payloads. Automations and
dashboards you create can contain local travel details. Review any output
before sharing it.

Use your maintainer's private reporting channel for a suspected vulnerability.
For an ordinary bug, share the integration and Home Assistant versions,
affected feed, reproduction steps, and reviewed diagnostics. [GitHub Issues](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/issues).

For a disclosed credential, use UDOT’s account process to replace it. Open
the repair prompt to update all scopes using the rejected key. If UDOT still
accepts the old key, choose **Reconfigure** and select **Update every scope using
this key**. Update other installations that use that credential separately.

The briefing, report, and GeoJSON actions can include scoped travel details
beyond visible dashboard entities. User calls require Home Assistant
administrator access. Limit access to automations and scripts that publish
their responses.
