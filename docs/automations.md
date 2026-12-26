<!-- Copyright 2026 - Foobucket -->

# Automations and voice

[Overview](../README.md) · [Traffic changes](actions.md#traffic-changes) · [Winter driving](winter.md) · [User guide](user-guide.md)

## Choose a starting point

For a weekday comparison using two trips, see [Compare routes in an automation](recipes.md#compare-routes-in-an-automation). For arrival or departure reminders, try a [personal profile](notifications.md) before setting up a separate automation.

| I want to… | Use this blueprint |
| --- | --- |
| Run actions for each new closure, a schedule boundary or a feed outage | [Closure, condition or feed change](../blueprints/automation/udot_utah/traffic-change.yaml) |
| Create one persistent notification when the first full closure appears | [Full closure notification](../blueprints/automation/udot_utah/closure-notification.yaml) |
| Keep using the original four event and alert changes | [Traffic event and alert changes](../blueprints/automation/udot_utah/record-changes.yaml) |

Open the blueprint on GitHub and copy the page URL. In Home Assistant, go to **Settings → Automations & scenes → Blueprints → Import blueprint**. Paste the URL, review the preview and import it. Choose **Create automation** and select your UDOT Utah scope or entity. [Import and re-import blueprints](https://www.home-assistant.io/docs/automation/using_blueprints/)

If you imported a blueprint before upgrading, re-import it to pick up changes. Automations copied into YAML need a manual edit. The full closure notification now checks closure-specific details across all matches. Its trigger still depends on **Full closure reported** changing from off to on.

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

Choose a sentence specific to one saved scope. This example reads only the short summary for Traffic events. Set `YOUR_ADMIN_USER_ID` to the intended Home Assistant administrator’s user ID and `YOUR_ENTRY_ID` to the trip’s configuration entry ID. Keep the condition in place. A shared microphone can use a shared account. Anyone within earshot can hear the reply.

```yaml
alias: Ask about the canyon
triggers:
  - trigger: conversation
    command:
      - "Check the canyon drive"
      - "Consulta el viaje al cañón"
conditions:
  - condition: template
    value_template: "{{ trigger.user_input.context.user_id == 'YOUR_ADMIN_USER_ID' }}"
actions:
  - action: udot_utah.get_trip_summary
    continue_on_error: true
    data:
      config_entry_id: YOUR_ENTRY_ID
      sources: [events]
      language: "{{ 'es' if trigger.user_input.language.startswith('es') else 'en' }}"
    response_variable: trip
  - set_conversation_response: >-
      {{ trip.summary if trip is defined else
         ('No hay datos disponibles.' if trigger.user_input.language.startswith('es')
          else 'Traffic data is unavailable.') }}
```

Use [custom sentences](https://www.home-assistant.io/voice_control/custom_sentences/) with a compatible Assist pipeline. For a scheduled announcement, call the same summary action in your automation, then use [Text-to-speech](https://www.home-assistant.io/integrations/tts/) with a speaker you control. Replace both example entities.

```yaml
action: tts.speak
target:
  entity_id: tts.your_voice
data:
  media_player_entity_id: media_player.kitchen
  message: "{{ trip.summary }}"
```

Scripts and automations can retain action responses in traces. Limit feeds and destinations to the ones you need. A custom voice automation runs under its automation permissions, so restrict who can trigger it and keep private trip names out of the spoken text.
