<!-- Copyright 2026 - Foobucket -->

# Trips for everyday use

[Overview](../README.md) · [Setup](installation.md) · [Notification controls](notifications.md) · [Español](es.md)

## Weekday commute

Start with one familiar stretch of I-15. You can add a second trip after confirming the first one covers the right exits.

| Step | In Home Assistant | What to check |
| --- | --- | --- |
| 1 | Open **Settings → Devices & services → Add integration → UDOT Utah**. Choose **Commute**. | Give the trip a recognizable name such as **Northbound**. |
| 2 | Open **UDOT Utah → Routes**. Draw the corridor and preview the matches. | Follow the road through curves. Review the map before filtering out a direction. [Route guide](routes.md) |
| 3 | Choose **Briefing**. Set a departure and compare it with a second trip, if available. | A closure reported today can have a posted window that starts tomorrow. Check the window for your departure. |
| 4 | In **Notifications**, start from **Weekday commute** and select your destination. | For a 7:30 AM drive, set **Upcoming departure** to 7:30 AM and **Departure lead (min)** to 15. Your schedule must allow the reminder. |
| 5 | Use **Preview only**, then save the enabled profile when ready. | Check quiet hours and the profile time zone. A test message is optional and requires confirmation. |

Example with invented reports

![A trip briefing with example event counts, posted closures and observation times](assets/udot-briefing.png)

For a phone on a different time zone, read the time-zone label before scheduling. The briefing accepts device time. Profile schedules use the selected profile time zone or Home Assistant’s time zone. Use `America/Denver` for a Utah schedule that follows daylight saving changes.

## Two drivers

Use a shared trip for matching and separate profiles for delivery. Each administrator manages their own profiles. A person who only needs updates can receive them on a configured device without becoming an administrator.

| Setting | Early commuter | Afternoon driver |
| --- | --- | --- |
| Destination | Personal phone | Another phone |
| Schedule | Monday–Friday, 6–9 AM | Weekdays, 3–7 PM |
| Changes | Closures and scheduled work | Closures and public alerts |
| Presence | Require the driver to be home | Leave blank if the driver leaves from work |
| Message | Private on the lock screen | Detailed only on a trusted device |

Select a presence entity belonging to the intended driver. If a person is coming home from elsewhere, **away** can include work and other zones. For a more precise condition, use a helper or template binary sensor. Test each profile separately before disabling any existing automation. [Read a delivery decision](notifications.md#check-a-missing-notification)

## Canyon mornings

Choose **Canyon trip**, then enable **Trip summaries** for dashboard sensors. Place the pavement temperature, visibility and wind gust together. Check observation times before comparing them with a forecast. For a camera wall, pin two views and set the refresh interval to 120 seconds. A repeated photo can mean the source has not published another one yet. [Winter guide](winter.md) · [Camera guide](cameras.md)

## Compare routes in an automation

This automation checks two trips every weekday at 7:15 AM. It updates a single persistent notification. Everyone with access to that notification can see the counts. Replace the two sample entity IDs with **Matching events** sensors from different trips. The comparison uses all matching reports, including those without an individual entity.

```yaml
alias: Compare two commute routes
triggers:
  - trigger: time
    at: "07:15:00"
conditions:
  - condition: time
    weekday: [mon, tue, wed, thu, fri]
actions:
  - variables:
      first: "{{ config_entry_id('sensor.northbound_matching_events') }}"
      second: "{{ config_entry_id('sensor.alternate_matching_events') }}"
  - action: udot_utah.compare_trips
    continue_on_error: true
    data:
      config_entry_ids:
        - "{{ first }}"
        - "{{ second }}"
    response_variable: routes
  - action: persistent_notification.create
    data:
      notification_id: commute_comparison
      title: Morning road reports
      message: >-
        {% if routes is defined and routes is mapping
              and routes.get('unique_events') is mapping %}
          Both routes share {{ routes.shared_events }} reports.
          The first has {{ routes.unique_events[first] }} additional reports
          and the second has {{ routes.unique_events[second] }}.
        {% else %}
          A comparison is unavailable. Check both event feeds.
        {% endif %}
mode: single
```

Run the actions once from the automation editor. Open the trace to inspect `routes`. If a route is missing, check that the sensor belongs to an installed UDOT Utah entry. A route with fewer reports can still have a closure. [Review an individual report](actions.md#look-up-one-traffic-report)

## Find the problem

Start with **Settings → Devices & services → UDOT Utah** and open the affected trip.

| What do you see? | Next step |
| --- | --- |
| **Feed available** is off | Check **Last successful update**. If every trip is affected, check for a key repair or a provider pause. If only one feed is affected, wait for its [next download](sources.md). |
| The feed is available and **Matching events** is zero | Preview your route. Temporarily remove optional road and direction filters in the draft and compare the count before saving. |
| There are matches but no individual entity | Check **Records per feed**, favorites and disabled entities. Try [Get a traffic briefing](actions.md#get-a-traffic-briefing) for the full count. |
| The dashboard works but a phone stayed quiet | Check **Recent decisions**. A suppressed notice and a failed destination need different fixes. [Message troubleshooting](notifications.md#check-a-missing-notification) |
| The gallery is empty | Check the camera feed, pinned views and the card’s selected entities. Tap to load images if low-data mode is on. |
| **Event trends** has no history | Check **Matching events** in Home Assistant History. Include this sensor in Recorder and allow time for observations. Unavailable hours do not count as zero. |
| The panel says it needs a refresh | Reload the browser after updating. Manual installations must include the entire `www` folder from the same release. |

If the issue persists, save the error category and time. Review diagnostics before sharing them and keep precise routes, keys and personal messages private. [How to report a problem](security.md)
