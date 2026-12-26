<!-- Copyright 2026 - Foobucket -->

# Personal traffic notifications

[Overview](../README.md) · [Installation](installation.md) · [User guide](user-guide.md) · **Notifications** · [Actions](actions.md) · [Español](es.md)

A northbound closure might matter to you before work. Someone else might prefer a single summary before leaving home. Give each person a profile with their own trips, destination and schedule. **New profiles start disabled.** Upgrading preserves the delivery settings of existing profiles.

[First alert](#set-up-your-first-alert) · [Phone controls](#phone-controls) · [Triggers](#choose-which-changes-matter) · [Timing](#set-the-schedule) · [Recovery](#recover-pending-notices) · [Troubleshooting](#check-a-missing-notification)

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

If you switch profiles or presets with unsaved changes, cancel the prompt to stay and save your edits. Drafts exist only in the open panel. Closing the browser discards them.

## Pick a destination

| Destination | What to expect |
| --- | --- |
| `persistent_notification.create` | Home Assistant’s notification drawer can reach other users. This destination always uses generic private text. Updates reuse the same incident ID. |
| `notify.mobile_app_…` | The Companion app receives text, a thread tag and **Review** by default. Choose [phone controls](#phone-controls) for other buttons on supported devices. |
| A `notify` entity | Home Assistant calls `notify.send_message` with the chosen entity, title and message. Check the destination's own privacy and delivery settings. |
| An installed `script.udot_…` | A local adapter receives `title` and `message`. Use **Spoken** for a speaker. Choose the speaker, voice and availability conditions in the script. |

Use **Private** for a generic prompt. **Short** adds the selected road and direction. **Detailed** can include a published interval, location, age and reported impact. **Spoken** formats the same details as sentences. The public alias can appear in the title outside private mode. Leave it blank to keep personal labels off a lock screen. English and Spanish apply to the message format. UDOT’s own labels can still appear in English.

> [!IMPORTANT]
> Any details you send can appear in a device’s history, a shared inbox, automation traces or a speech provider’s systems. Only select scripts and destinations you trust. Notifications use text. No camera image or traffic API key is attached.

### Phone controls

Open **Who and where → Phone and restart options → Phone buttons**. Choose **Route, cameras and review** to open the relevant trip, or **Snooze and acknowledge** to manage an incident. A third button can open either the route or the cameras. The Companion app and phone settings determine which buttons appear.

**Snooze** and **Acknowledge** open a request in Home Assistant. Sign in as the profile owner, review the profile, change and time, then select the displayed action and confirm. Opening or forwarding a link cannot change settings. Each request expires after 30 minutes. Profile edits invalidate previous controls.

These controls apply to individual incidents. A summary can cover several unrelated reports, so it has no snooze or acknowledgment buttons. To pause everything in one profile, use **Mute**.

Private notices and summaries covering multiple trips omit trip-specific links. Test sends use **Review** because the example has no real incident. Use the panel’s **Recent decisions** if your phone does not open a request.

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
- Leave the digest time blank for individual messages. To receive a daily or weekly summary, set **Digest time** and choose **Digest day**. Include the chosen day and time in the allowed schedule. **Skip empty digests** requires a pending change.
- The default cooldown is 15 minutes per incident. A new closure or priority escalation can bypass that cooldown. Different incidents have separate cooldowns. Grouping combines overlapping scopes within a profile.
- The default burst limit is three immediate messages per destination in ten minutes. Pending notices are checked each minute. Multiple current changes may arrive together in one summary.

If two trips share a closure, a grouped profile keeps following it as long as it still matches either trip. Choose separate profiles if you want a notice each time a report leaves one trip.

An 11 PM summary held until 6 AM still belongs to the previous evening. The next 11 PM summary keeps its own place in the schedule. A suppressed notification stays suppressed even if the destination was busy. A departure reminder expires at departure.

### Read a household summary

Detailed summaries show the number of pending changes and current traffic event and full closure counts for up to six trips. A larger set shows how many trips were omitted. The totals include all matches in each trip, even if your notification filters are narrower. Overlapping trips can include the same event. A weekly summary reports the current situation and pending changes from the last 24 hours, not a seven-day event history.

> **Trip summary**<br>
> 2 changes<br>
> Trip 1 · Events 3 · Reported closures 1<br>
> Trip 2 · unavailable

**Trip 1** follows the profile’s saved order. To show trip titles instead, opt in to **Trip names in summaries** for a trusted destination. Private messages always hide the titles. **Unavailable** means there is no complete traffic events feed for that trip. **Some flags unknown** means one or more reports lack a confirmed closure flag. Check published time windows before interpreting closure totals.

### Get ready to leave

Set **Upcoming departure** to your regular departure time and **Departure lead (min)** to 0–180 minutes. A 7:30 AM departure with a 15-minute lead requests a summary at 7:15 AM. Leave the departure time blank to turn this off. A departure summary can run alongside individual notices. Use a separate profile if you also want an independent daily digest.

Weekdays refer to the departure itself. For a Monday departure at 12:10 AM with 15 minutes of lead, allow delivery at 11:55 PM Sunday. Quiet hours and the allowed time range still apply when the message would be sent. Reminder times follow the local clock. A skipped spring-forward time moves to the first observed minute after the gap. A repeated hour in fall cannot deliver the same scheduled summary twice.

### Use presence and priority

Under **Filters and thresholds**, enter the entity ID of a `person`, `device_tracker`, `binary_sensor` or `input_boolean`. **Only at home** allows delivery when the state is `home` or `on`. **Only away** uses other known states. The two summary options also ask for a briefing when the selected person arrives or leaves. Presence changes are checked once a minute. A missing, unknown or unavailable state blocks delivery and resets the comparison. The first known state establishes a baseline.

Choose **Escalations** to control a newly reported full closure, a change to full closure or an increase in alert priority. The default skips the incident cooldown. **Respect cooldown** treats these like other edits. **Bypass cooldown and digest** sends them individually even with a digest time set. Quiet hours, helper and presence requirements, mutes, snoozes and destination limits still apply.

### Pause a trip or a single report

Open **Recent decisions** on your saved profile. **Snooze** pauses an incident for 30 minutes. **Acknowledge** pauses it for 24 hours. Confirm the action while signed in. The controls expire after 30 minutes and cannot be reused. **Mute** pauses the whole profile for 24 hours. Use **Unmute** to resume early.

To stop indefinitely, clear **Enable this rule** and save. Delete the profile to erase its local history. Permanently removing a trip deletes profiles that include it, even when they also follow other trips.

## Check a missing notification

| What you see | What to check |
| --- | --- |
| No decisions | Was the profile enabled before the change? Check the trip, selected feeds and filters. Initial data establishes a baseline. |
| Filtered or outside the schedule | Check road spelling, direction, category, change type, weekday and time zone. |
| Presence condition not met | Check the presence entity and its current state. The required helper also has to be on. |
| Quiet, queued or digest | Check the next allowed time. Reports that have gone away or changed may be discarded before delivery. |
| Duplicate, unchanged or cooldown | Another matching scope or a recent message already covered the report. A timestamp alone does not justify a repeat. |
| Report changed before delivery | Home Assistant received newer evidence while the message was waiting. The previous wording was discarded. |
| Target missing, failed or revoked | Check the selected device or script and the owner’s administrator access. No alternate destination is used. |
| Accepted | Home Assistant accepted the action. Check phone permissions, connection and notification history. |
| Uncertain | The target took more than ten seconds. Check for a delivered message before testing again. There is no automatic retry. |
| Pending report verified after restart | A recent feed matched the same unsent report. Delivery still depends on current settings. |
| Could not save delivery status | Check free space and the Home Assistant storage log. The integration withheld the message. |

### Recover pending notices

By default, restarting Home Assistant or reloading a trip drops queued messages. To keep eligible unsent notices, enable **Phone and restart options → Recover pending notices**. Home Assistant saves fingerprints for up to 24 hours. A change just before a crash might not have reached storage.

After restart, the integration waits for a recent, complete feed. The report, trip and profile revision must still match. It rechecks eligibility and reserves the delivery before sending. A withdrawn report, a stale observation, a feed outage notice or an expired time window cannot be recovered from a fingerprint alone. Editing or deleting the profile clears its pending work. An uncertain send is never retried automatically.

### Storage and maintenance

Home Assistant stores up to 32 profiles in `.storage/udot_utah.notifications`. Treat that file and your backups as private. They contain local preferences, owner and destination references, temporary controls and limited delivery history. Recovery adds fingerprints, trip and feed identifiers, change types, profile revisions and expiration times. Report bodies stay in memory. Up to 256 notices can wait across all profiles.

The panel shows up to 200 recent decisions across the installation, filtered by owner and retained for up to 48 hours of active use. The history includes priority reports excluded by a filter and decisions on matched changes. Accepted means Home Assistant accepted the request. It does not confirm the phone displayed it. Restore a matching backup if you downgrade to an older integration that cannot read newer profile settings.

The integration separates matching (`notifications/policy.py`), wording (`render.py`), delivery and timing (`engine.py`) and authenticated panel requests (`__init__.py`). The [development guide](development.md) describes the test environment. Run `python -m pytest tests/test_notifications.py` to check profiles, templates, timers, privacy and failure handling against local test destinations.
