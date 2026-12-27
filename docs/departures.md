<!-- Copyright 2026 - Foobucket -->

# What changes if I leave later?

[Overview](../README.md) · [Save a route](routes.md) · **Compare departures** · [Use a personal alert](notifications.md) · [Automate a drive](automations.md)

Work on your route starts at 7:30 AM. You usually leave at 7:10 and drive for 35 minutes. Checking only the moment you pull out of the driveway would miss part of the published closure.

## Compare one drive

1. Save a trip with **Traffic events** enabled. Sign in as an administrator and open **UDOT Utah → Briefing**.
2. Set **Departure in device time** or leave it blank to start now. Check the time zone when traveling.
3. Enter **35** for **Drive minutes for this comparison**. Leave this field empty to use the saved duration for each trip. Enter **0** for a single instant.
4. Try a second departure 15 minutes later and a third 30 minutes later. Clear either additional time if you don't need it.
5. Select **Show briefing**. In **Scheduled closures**, check the last complete event download. Open the contributing reports. Choose **Check posted start** or **Check posted end** to try that time.

### Read the result

Suppose UDOT lists one full closure from 7:30 to 8:00 AM. These are example times.

| Leave | Expected drive | Time inside the published interval |
| --- | --- | --- |
| 7:10 AM | 7:10–7:45 AM | 15 minutes |
| 7:25 AM | 7:25–8:00 AM | 30 minutes |
| 7:40 AM | 7:40–8:15 AM | 20 minutes |

![The same I-80 closure overlaps three sample drives by 15, 30 and 20 minutes](assets/udot-departures.png)

A departure at 8:00 AM falls outside that scheduled interval. UDOT Utah cannot tell when you will reach the affected segment. The minutes in the table do not predict delay, and a scheduled end does not confirm that a road reopened. Check [UDOT Traffic](https://udottraffic.utah.gov/) before you travel.

## Compare routes

Add up to three other trips. A report can affect one, some or all of the selected trips. Read the road, direction and location to make sure it applies to the part you intend to drive. For several intervals on one report, the card shows the first relevant interval and counts the overlapping time once across all intervals. Two different reports can describe the same stretch of road. Do not add their minutes together.

| If you see | Check |
| --- | --- |
| Different filters | Review the road, direction and per-feed overrides. A narrower filter can hide a report. |
| Different download times | One route may show a change the other route has not received yet. |
| Timing unknown | UDOT reported a full closure without a usable dated window. Check the original report. |
| Closure flag unknown | The report does not establish whether all lanes are closed. |
| Missing data | Enable Traffic events or wait for a complete feed. Shared-report membership needs complete results on every trip. |
| Additional reports | The count includes all matches. Open the map list or use a [report lookup](actions.md#look-up-one-traffic-report) to investigate specific records. |

## Check again before leaving

- Use **Mark first departure for 15 min** to compare later results in this open panel. Keep the same departure and trip settings. A change in coverage can invalidate the comparison. **Clear marker** removes it.
- Choose **Follow this departure** for a temporary watch. Select an eligible personal profile and confirm in Notifications. Review the [delivery and expiry rules](notifications.md) before relying on a watch.
- Check [winter readings](winter.md) separately. The temperature at a station is an observation at its reported time. Changing your planned departure does not move that observation into the future.

## Use a time from a calendar

An automation can pass an appointment time without sharing the event name, address or guest list. Use a [calendar trigger](https://www.home-assistant.io/integrations/calendar/) on a dedicated travel calendar before a timed event. This example assumes a 35-minute drive and an extra 10 minutes to park. It runs one hour before the appointment. Replace both example entities.

```yaml
triggers:
  - trigger: calendar
    entity_id: calendar.work_trips
    event: start
    offset: "-01:00:00"
conditions:
  - condition: template
    value_template: "{{ trigger.calendar_event.start | length > 10 }}"
actions:
  - action: udot_utah.get_trip_summary
    data:
      config_entry_id: "{{ config_entry_id('sensor.commute_matching_events') }}"
      sources: [events]
      duration_minutes: 35
      departure: >-
        {{ (as_datetime(trigger.calendar_event.start).astimezone(utcnow().tzinfo)
            - timedelta(minutes=45)).isoformat() }}
    response_variable: drive
  - condition: template
    value_template: >-
      {{ drive.plan.status == 'complete' and drive.plan.choices[0].overlaps > 0 }}
  - action: persistent_notification.create
    data:
      title: Check your drive
      message: Review the latest posted closures before leaving.
mode: queued
max: 4
```

The time check skips all-day entries. Calendar changes can move the trigger. Overlapping appointments can produce separate reminders. Use a dedicated calendar and check who can see your automation traces and notification drawer. The integration receives the calculated time and trip selection.
