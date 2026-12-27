<!-- Copyright 2026 - Foobucket -->

# Automations and voice

[Overview](../README.md) · [Traffic changes](actions.md#traffic-changes) · [Winter driving](winter.md) · [User guide](user-guide.md)

## Choose a starting point

For a weekday comparison using two trips, see [Compare routes in an automation](recipes.md#compare-routes-in-an-automation). For arrival or departure reminders, try a [personal profile](notifications.md) before setting up a separate automation.

| I want to… | Use this blueprint |
| --- | --- |
| Run actions when a changed closure overlaps a drive starting soon | [Departure change](../blueprints/automation/udot_utah/departure-change.yaml) |
| Run actions for each new closure, a schedule boundary or a feed outage | [Closure, condition or feed change](../blueprints/automation/udot_utah/traffic-change.yaml) |
| Create one persistent notification when the first full closure appears | [Full closure notification](../blueprints/automation/udot_utah/closure-notification.yaml) |
| Keep using the original four event and alert changes | [Traffic event and alert changes](../blueprints/automation/udot_utah/record-changes.yaml) |

Open the blueprint on GitHub and copy the page URL. In Home Assistant, go to **Settings → Automations & scenes → Blueprints → Import blueprint**. Paste the URL, review the preview and import it. Choose **Create automation** and select your UDOT Utah scope or entity. [Import and re-import blueprints](https://www.home-assistant.io/docs/automation/using_blueprints/)

If you imported a blueprint before upgrading, re-import it to pick up changes. Automations copied into YAML need a manual edit. The full closure notification now checks closure-specific details across all matches. Its trigger still depends on **Full closure reported** changing from off to on.

## Use the automation editor

Open **Settings → Automations & scenes → Create automation**. Look for UDOT Utah in the trigger picker. Select a saved trip for each trigger.

| Trigger | What makes it run |
| --- | --- |
| Full closure reported | A new full closure or an existing event that becomes a full closure. A second closure can trigger it while the route sensor is already on. |
| Published interval started | An existing report enters a posted time window. A newly discovered report already in progress can arrive as a different kind of change. |
| Feed coverage lost | A previously complete source stops supplying complete results. |

Add **A posted closure overlaps the drive** as a condition. Enter 15 for **Leave in minutes** and 35 for the drive duration. This checks for any known full closure during that drive. A false condition can also mean missing information. Don't invert it to announce that the road is open.

To require that the *changed report itself* overlaps the drive, import [Departure change](../blueprints/automation/udot_utah/departure-change.yaml). Set **When to listen** to your [Workday](https://www.home-assistant.io/integrations/workday/) binary sensor being on and a vacation helper being off. Under **Actions**, choose how to alert the household. A quiet prompt such as “Review your drive before leaving” avoids naming the trip on a shared speaker. Separately configured personal notices can duplicate your automation.

```yaml
triggers:
  - trigger: udot_utah.full_closure_reported
    options:
      config_entry_id: YOUR_ENTRY_ID
conditions:
  - condition: udot_utah.closure_overlaps_drive
    options:
      config_entry_id: YOUR_ENTRY_ID
      leave_in: 15
      duration_minutes: 35
actions:
  - action: persistent_notification.create
    data:
      title: Check your drive
      message: A closure overlaps your planned drive.
```

The triggers use the same bounded change events as [traffic changes](actions.md#traffic-changes). They do not replay existing incidents when you reload an automation. For an appointment-driven check, [pass a calendar time](departures.md#use-a-time-from-a-calendar).

## Catch the second closure

Use the traffic change blueprint twice, once for **New report with a full closure** and once for **Existing report gains a full closure flag**. Both work even when another closure keeps the aggregate flag on. For a single automation, replace `YOUR_ENTRY_ID` with your configuration entry ID in this example.

```yaml
alias: Check new commute closures
triggers:
  - trigger: event
    event_type: udot_utah_traffic_change
    event_data:
      config_entry_id: YOUR_ENTRY_ID
      source: events
conditions:
  - condition: template
    value_template: >-
      {{ trigger.event.data.kind in ['closure_reported', 'closure_escalated'] }}
actions:
  - action: udot_utah.get_trip_summary
    data:
      config_entry_id: "{{ trigger.event.data.config_entry_id }}"
      sources: [events]
    response_variable: trip
  - action: persistent_notification.create
    data:
      title: Check your commute
      message: "{{ trip.summary }}"
mode: queued
```

For a posted start, check for `window_started` with `source: events` and `current_flag: true`. A scheduled end is a reminder to verify the latest report. Home Assistant calculates these times locally from UDOT’s published intervals without another download.

## Ask Assist about a trip

Compare a 35-minute drive now with the same drive in 20 minutes. The spoken answer gives counts of published full closures and a reminder about uncertainty. It leaves out names and locations. Set `YOUR_ADMIN_USER_ID` to the intended Home Assistant administrator’s user ID and `YOUR_ENTRY_ID` to one saved trip with Traffic events enabled. Keep the condition in place. A shared microphone can use a shared account. Anyone within earshot can hear the reply.

```yaml
alias: Ask about the canyon
triggers:
  - trigger: conversation
    command:
      - "What changes if I leave in 20 minutes"
      - "Qué cambia si salgo en 20 minutos"
conditions:
  - condition: template
    value_template: "{{ trigger.user_input.context.user_id == 'YOUR_ADMIN_USER_ID' }}"
actions:
  - action: udot_utah.get_trip_summary
    continue_on_error: true
    data:
      config_entry_id: YOUR_ENTRY_ID
      sources: [events]
      duration_minutes: 35
      offsets: [0, 20]
      language: "{{ 'es' if trigger.user_input.language.startswith('es') else 'en' }}"
    response_variable: trip
  - set_conversation_response: >-
      {% set es = trigger.user_input.language.startswith('es') %}
      {% if trip is defined and trip.plan.status == 'complete' %}
        {% set a, b = trip.plan.choices %}
        {% if es %}
          Cierres totales programados si sales ahora, {{ a.overlaps }}.
          Si sales en veinte minutos, {{ b.overlaps }}.
          Algunos avisos pueden no tener horario.
        {% else %}
          Scheduled full closures leaving now, {{ a.overlaps }}.
          Leaving in twenty minutes, {{ b.overlaps }}.
          Some reports may have no schedule.
        {% endif %}
      {% else %}
        {{ 'No hay datos completos.' if es else 'Complete traffic data is unavailable.' }}
      {% endif %}
```

Use [custom sentences](https://www.home-assistant.io/voice_control/custom_sentences/) with a compatible Assist pipeline. For a shared speaker, schedule a generic reminder with [Text-to-speech](https://www.home-assistant.io/integrations/tts/). Replace both example entities.

```yaml
action: tts.speak
target:
  entity_id: tts.your_voice
data:
  media_player_entity_id: media_player.kitchen
  message: "Check the latest road reports before leaving."
```

Scripts and automations can retain action responses in traces. Limit feeds and destinations to the ones you need. A custom voice automation runs under its automation permissions, so restrict who can trigger it and keep private trip names out of the spoken text.
