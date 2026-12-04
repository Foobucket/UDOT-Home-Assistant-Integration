<!-- Copyright 2026 - Foobucket -->

# Security and privacy

Set the UDOT Traffic developer key in Home Assistant's integration form.
Home Assistant stores it in the configuration entry. Treat backup files,
request URLs, and screenshots that contain it as sensitive.

Diagnostics include feed health, match counts, and fetch times. They omit the
key, route, center coordinates, and raw feed payloads. Automations and
dashboards you create can contain local travel details. Review any output
before sharing it.

Use your maintainer's private reporting channel for a suspected vulnerability.
For an ordinary bug, share the integration and Home Assistant versions,
affected feed, reproduction steps, and reviewed diagnostics. [GitHub Issues](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/issues).

For a disclosed
credential, use UDOT's account process to replace it and update every affected
Home Assistant entry.
