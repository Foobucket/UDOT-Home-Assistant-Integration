<!-- Copyright 2026 - Foobucket -->

# Security and privacy

[Report a vulnerability](#report-a-vulnerability) · [Replace a key](#protect-your-developer-key) · [Share diagnostics safely](#share-diagnostics-safely) · [Permissions and data retention](docs/security.md)

## Report a vulnerability

Use **Report a vulnerability** on the [repository security page](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/security) when available. If the private form is missing, [open an issue](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/issues) asking for a private security contact. Keep the details out of public issues, discussions and pull requests. [GitHub’s private reporting guide](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately)

In the private report, include your UDOT Utah and Home Assistant versions, the affected feature, the permissions needed, what information or action became available, and the smallest set of steps that reproduces the problem. Use an invented route, dummy credentials and a local test destination. Leave out real keys, camera links, access tokens, private exports and backups.

## Protect your developer key

Enter your UDOT Traffic key in the integration setup form. Home Assistant stores it in each configuration entry that uses it. Keep full request URLs private. The UDOT metadata API takes the key in a query parameter, which can appear in network logs.

**If you exposed a key**, arrange to replace it and revoke the old one through UDOT. Removing a public post or deleting the integration cannot invalidate a copied credential.

| Situation | What to do in Home Assistant |
| --- | --- |
| UDOT rejects the key | Follow the repair prompt. It updates all scopes sharing that key on this installation. |
| UDOT still accepts the key | Open **Reconfigure**, enter the replacement and select **Also update other scopes that use the current key**. |
| Other installations or applications use the key | Update each separately. Confirm that each feed recovers and the old key has been revoked. |

If a notification went to the wrong device, disable the profile and review any scripts, automations or groups that can forward messages. Check delivered copies on the device. For a leaked Home Assistant session or camera link, restrict access through Home Assistant as well. Replacing the UDOT key only affects metadata requests.

## Share diagnostics safely

For ordinary bugs, [open an issue](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/issues) with versions, affected feeds, approximate time and time zone, expected behavior and actual results. Start with **Feed available**, **Last successful update** and the relevant count. Review any diagnostics file before sharing it.

Remove scope names, road names, map pins, device names, account details and URLs from screenshots and logs. Automation traces and action responses can reveal more than a dashboard shows. [See what diagnostics contain and how to collect evidence safely](docs/security.md#prepare-a-support-report).
