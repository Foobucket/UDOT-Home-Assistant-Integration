<!-- Copyright 2026 - Foobucket -->

# Personal traffic notifications

[Overview](../README.md) · [Installation](installation.md) · [User guide](user-guide.md) · **Notifications** · [Actions](actions.md) · [Español](es.md)

A northbound closure might matter to you before work. Someone else might prefer a single summary before leaving home. Give each person a profile with their own trips, destination and schedule. **Delivery starts off**, even after an upgrade.

[First alert](#set-up-your-first-alert) · [Destinations](#pick-a-destination) · [Triggers](#choose-which-changes-matter) · [Timing](#set-the-schedule) · [Troubleshooting](#check-a-missing-notification)

## Set up your first alert

1. Sign in as a Home Assistant administrator. Create a [scope](user-guide.md#choose-what-to-monitor) with traffic events enabled.
2. Open **UDOT Utah → Notifications** in the sidebar. Under **New from preset**, select **Closures only**. Other options include **Weekday commute**, **Canyon weather** and **Household digest**.
3. Give the profile a name only you need to recognize. Select your trip and an installed destination. Keep **Private** for a shared screen.
4. Choose a sample scenario and select **Preview only**. You can see the wording even when the rule is disabled. Check the explanation, any overlapping profiles and the next allowed times. Preview sends nothing.
5. Optionally choose **Send test** and confirm the destination. This sends an invented example with a test label, even for a disabled profile or during quiet hours. Tests omit the public alias and are limited to one a minute per administrator.
6. Select **Enable this rule**, then **Save profile** and confirm. Saving sends no example or backlog. Watch for the next matching change.

> [!TIP]
> Keep your existing automation while you preview the new rule. When you're ready, disable the old notification action before enabling the profile. An independent automation can still send its own copy.

### Two people, one road

| Setting | Morning driver | Family check-in |
| --- | --- | --- |
| Starting point | Weekday commute | Household digest |
| Destination | Driver’s Companion app | A second phone |
| Schedule | Monday–Friday, 6–9 AM | Every day at 7 AM |
| Detail | Short, public alias left blank | Detailed, public alias **Morning drive** |
| Language | English | Spanish |

Choose the same trip in both profiles. **Duplicate** starts a disabled copy. Change the name, destination and preferences before enabling it. Separate administrators can each create their own profile. A profile belongs to the administrator who saved it. Naming a recipient gives them no editing rights.

## Pick a destination

| Destination | What to expect |
| --- | --- |
| `persistent_notification.create` | Home Assistant’s notification drawer can reach other users. This destination always uses generic private text. Updates reuse the same incident ID. |
| `notify.mobile_app_…` | The Companion app receives text, a thread tag and a **Review** button when supported. The link opens the signed-in panel. It cannot mute anything from a locked phone. |
| A `notify` entity | Home Assistant calls `notify.send_message` with the chosen entity, title and message. Check the destination's own privacy and delivery settings. |
| An installed `script.udot_…` | A local adapter receives `title` and `message`. Use **Spoken** for a speaker. Choose the speaker, voice and availability conditions in the script. |

Use **Private** for a generic prompt. **Short** adds the selected road and direction. **Detailed** can include a published interval, location, age and reported impact. **Spoken** formats the same details as sentences. The public alias can appear in the title outside private mode. Leave it blank to keep personal labels off a lock screen. English and Spanish apply to the message format. UDOT’s own labels can still appear in English.

> [!IMPORTANT]
> Any details you send can appear in a device’s history, a shared inbox, automation traces or a speech provider’s systems. Only select scripts and destinations you trust. Notifications use text. No camera image or traffic API key is attached.

## Choose which changes matter

A rule can narrow a trip’s existing matches. It cannot turn on a disabled feed or extend the trip. Leave the individual change types empty to include all changes in your selected categories.

| Choose | What qualifies |
| --- | --- |
| Full closures | UDOT reports a full closure, changes a report to a full closure or edits a flagged closure. |
| Updated reports and removed reports | Other new or updated road reports, withdrawals, reports leaving the trip and removed closure flags. |
| Scheduled work, window starts or window ends | A changed schedule, a reminder before a published interval, or a posted time boundary. Lead time defaults to 30 minutes. Set it to zero to skip reminders. |
| Public alerts and message signs | New or changed alerts, changes in alert priority and updated signs. |
| Weather | Recent readings at or below the pavement temperature or visibility threshold, or at or above the gust threshold. Defaults are **32 °F**, **1 mi** and **45 mph**. A stale reading can also generate a separate notice. |
| Forecast and snowplows | Forecast updates, fresh plow reports and plow readings becoming stale. A plow’s position describes its last report. |
| Feed status | A feed stops supplying complete data or recovers. No report-level filter is needed for these notices. |

Road and severity filters accept comma-separated, whole labels. Direction applies to traffic events and signs. Enter weather thresholds in the units printed on the controls. Detailed readings use your trip's display units. A missing measurement or unknown unit cannot trigger a threshold. A removed report or an expired window **does not confirm that the road reopened**.

## Set the schedule

- Choose weekdays and an allowed interval. An overnight interval belongs to its starting day. Equal endpoints disable that time restriction. The time zone follows Home Assistant unless you specify one such as `America/Denver`.
- Quiet hours default to **10 PM–6 AM**. **Hold** rechecks reports before delivery. **Suppress** drops the notice. Set equal quiet times to disable quiet hours. Preview shows up to three eligible dates before helper and mute checks.
- A required helper, such as `input_boolean.commuting`, must be `on`. A missing, unknown or unavailable helper prevents delivery. A schedule, calendar or template binary sensor can express a more specific condition.
- Leave the digest time blank for individual messages. A digest summarizes recent changes and current event totals for the selected scopes. Enable the changes-only option to skip an empty digest. A repeated local hour cannot send two daily digests.
- The default cooldown is 15 minutes per incident. A new closure or priority escalation can bypass that cooldown. Different incidents have separate cooldowns. Grouping combines overlapping scopes within a profile.
- The default burst limit is three immediate messages per destination in ten minutes. Pending notices are checked each minute. Multiple current changes may arrive together in one summary.

### Pause a trip or a single report

Open **Recent decisions** on your saved profile. **Snooze** pauses an incident for 30 minutes. **Acknowledge** pauses it for 24 hours. Confirm the action while signed in. The controls expire after 30 minutes and cannot be reused. **Mute** pauses the whole profile for 24 hours. Use **Unmute** to resume early.

To stop indefinitely, clear **Enable this rule** and save. Delete the profile to erase its local history. Permanently removing a trip deletes profiles that include it, even when they also follow other trips.

## Check a missing notification

| What you see | What to check |
| --- | --- |
| No decisions | Was the profile enabled before the change? Check the trip, selected feeds and filters. Initial data establishes a baseline. |
| Filtered or outside the schedule | Check road spelling, direction, category, change type, weekday and time zone. |
| Quiet, queued or digest | Check the next allowed time. Reports that have gone away or changed may be discarded before delivery. |
| Duplicate, unchanged or cooldown | Another matching scope or a recent message already covered the report. A timestamp alone does not justify a repeat. |
| Report changed before delivery | Home Assistant received newer evidence while the message was waiting. The previous wording was discarded. |
| Target missing, failed or revoked | Check the selected device or script and the owner’s administrator access. No alternate destination is used. |
| Accepted | Home Assistant accepted the action. Check phone permissions, connection and notification history. |
| Uncertain | The target took more than ten seconds. Check for a delivered message before testing again. There is no automatic retry. |

### Storage and maintenance

Home Assistant stores up to 32 profiles in `.storage/udot_utah.notifications`. Treat that file and your backups as private. They contain local preferences, owner and destination references, temporary controls and limited delivery history. The panel shows up to 200 recent decisions across the installation, filtered by owner and retained for up to 48 hours of active use. Queued report details stay in memory for at most 24 hours. Restarting or reloading drops pending messages. No missed backlog is replayed.

The integration separates matching (`notifications/policy.py`), wording (`render.py`), delivery and timing (`engine.py`) and authenticated panel requests (`__init__.py`). The [development guide](development.md) describes the test environment. Run `python -m pytest tests/test_notifications.py` to check profiles, templates, timers, privacy and failure handling against local test destinations.
