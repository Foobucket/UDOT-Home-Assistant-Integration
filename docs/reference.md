<!-- Copyright 2026 - Foobucket -->

# Entity, action and event reference

[Choose an entity](entities.md) · [Action examples](actions.md) · [Automations](automations.md) · [Source fields](sources.md)

This inventory uses the installed English and Spanish labels. Names in the first column use sample locations. Home Assistant adds the device name. A scope device uses the entry ID and suffix. All feed devices use the entry ID, feed key and suffix. Treat provider IDs as opaque text.

- **On** and **Off** describe new entities. **Trip** requires **Trip summaries**. Map markers start enabled for events only.
- **Device** follows its scope or feed. **Selected** needs a matching selected record. **Report** and **Marker** can also qualify for automatic cleanup. See [entity changes](entities.md#after-an-update).
- **Feed** updates on a refresh. **Clock** also covers posted schedule boundaries and age limits. **Request** means an on-demand image. Marker distances follow changes to the home location.
- Counts and numeric measurements use the measurement state class. The table shows device classes and display units where applicable. Optional text readings retain their supplied text or include units when confirmed.
- A feed outage makes dependent totals unavailable. The health indicator shows the failure. [Read the states](user-guide.md#read-the-states) before using a negative result.

## Entities

### Scope

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Refresh traffic feeds<br>Actualizar las fuentes de tráfico | `button`<br>`refresh` | `refresh` | Button | On | Press · Device | HA default |

### Every feed

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Feed available<br>Fuente disponible | `binary_sensor`<br>`feed_health` | `feed_health` | Connectivity | On | Feed · Device | HA default |
| Last successful update<br>Última actualización correcta | `sensor`<br>`last_fetch` | `last_fetch` | Timestamp | On | Feed · Device | mdi:clock-check-outline |
| Report · Map location<br>Report · Ubicación en el mapa | `geo_location`<br>`location` | `{id}:map` | Distance · mi / km | Events only | Feed, home · Marker | HA default |

### Traffic events · `events`

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Matching events<br>Incidentes coincidentes | `sensor`<br>`matching_events` | `matching` | Count | On | Feed · Device | mdi:traffic-cone |
| Full closure reported<br>Cierre total reportado | `binary_sensor`<br>`is_full_closure` | `is_full_closure` | Flag | On | Feed · Device | mdi:road |
| Roadwork and restrictions<br>Obras y restricciones | `calendar`<br>`published_windows` | `published_windows` | Calendar | On | Feed, clock · Device | mdi:calendar-clock |
| Events in scope<br>Incidentes en el viaje | `binary_sensor`<br>`presence` | `presence` | Flag | On | Feed · Device | mdi:traffic-light |
| I-15 NB · Full closure<br>I-15 NB · Cierre total | `binary_sensor`<br>`event_closure` | `{id}:closure` | Flag | On | Feed · Report | mdi:road |
| Closures in published window<br>Cierres dentro del horario publicado | `sensor`<br>`closures_in_window` | `closures_in_window` | Count | Trip | Feed, clock · Device | mdi:road |
| Next scheduled closure<br>Próximo cierre programado | `sensor`<br>`next_closure` | `next_closure` | Timestamp | Trip | Feed, clock · Device | mdi:calendar-clock |
| I-15 NB · Event details<br>I-15 NB · Detalles del incidente | `sensor`<br>`report_events` | `{id}:report` | Text | On | Feed · Report | mdi:traffic-cone |

### Public alerts · `alerts`

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Matching alerts<br>Alertas coincidentes | `sensor`<br>`matching_alerts` | `matching` | Count | On | Feed · Device | mdi:bullhorn-outline |
| High-importance alert reported<br>Alerta de alta prioridad reportada | `binary_sensor`<br>`high_importance` | `high_importance` | Flag | On | Feed · Device | mdi:bell-outline |
| Alert schedule<br>Horario de alertas | `calendar`<br>`alert_windows` | `alert_windows` | Calendar | On | Feed, clock · Device | mdi:calendar-alert |
| Valley alert · Alert message<br>Valley alert · Mensaje de alerta | `sensor`<br>`report_alerts` | `{id}:report` | Text | On | Feed · Report | mdi:bullhorn-outline |

### Current road conditions · `roadconditions`

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Matching road segments<br>Tramos coincidentes | `sensor`<br>`matching_roadconditions` | `matching` | Count | On | Feed · Device | mdi:road-variant |
| SR-190 · Road conditions<br>SR-190 · Estado de la carretera | `sensor`<br>`report_roadconditions` | `{id}:report` | Text | On | Feed · Report | mdi:road-variant |

### Road weather stations · `weatherstations`

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Matching stations<br>Estaciones coincidentes | `sensor`<br>`matching_weatherstations` | `matching` | Count | On | Feed · Device | mdi:weather-partly-cloudy |
| Pavement at or below freezing<br>Pavimento a temperatura de congelación o inferior | `binary_sensor`<br>`pavement_freezing` | `pavement_freezing` | Flag | Trip | Feed, clock · Device | mdi:snowflake |
| Highest recent wind gust<br>Ráfaga máxima reciente | `sensor`<br>`highest_gust` | `highest_gust` | wind_speed · mph / km/h | Trip | Feed, clock · Device | mdi:weather-windy |
| Lowest pavement temperature<br>Temperatura mínima del pavimento | `sensor`<br>`lowest_surface` | `lowest_surface` | temperature · °F / °C | Trip | Feed, clock · Device | mdi:thermometer-low |
| Summit · Station report<br>Summit · Informe de la estación | `sensor`<br>`report_weatherstations` | `{id}:report` | Text | On | Feed · Report | mdi:weather-partly-cloudy |
| Summit · Air temperature<br>Summit · Temperatura del aire | `sensor`<br>`air_temperature` | `{id}:air_temperature` | temperature · °F / °C | On | Feed · Selected | HA default |
| Summit · Road surface temperature<br>Summit · Temperatura del pavimento | `sensor`<br>`surface_temp` | `{id}:surface_temp` | temperature · °F / °C | On | Feed · Selected | mdi:thermometer |
| Summit · Relative humidity<br>Summit · Humedad relativa | `sensor`<br>`relative_humidity` | `{id}:relative_humidity` | humidity · % | On | Feed · Selected | HA default |
| Summit · Average wind speed<br>Summit · Velocidad media del viento | `sensor`<br>`wind_speed_avg` | `{id}:wind_speed_avg` | wind_speed · mph / km/h | On | Feed · Selected | mdi:weather-windy |
| Summit · Wind gust<br>Summit · Ráfaga de viento | `sensor`<br>`wind_speed_gust` | `{id}:wind_speed_gust` | wind_speed · mph / km/h | On | Feed · Selected | mdi:weather-windy-variant |
| Summit · Dew point<br>Summit · Punto de rocío | `sensor`<br>`dewpoint_temp` | `{id}:dewpoint_temp` | Text | Off | Feed · Selected | mdi:water-thermometer-outline |
| Summit · Subsurface temperature<br>Summit · Temperatura bajo el pavimento | `sensor`<br>`sub_surface_temp` | `{id}:sub_surface_temp` | Text | Off | Feed · Selected | mdi:thermometer-low |
| Summit · Wind direction<br>Summit · Dirección del viento | `sensor`<br>`wind_direction` | `{id}:wind_direction` | Text | Off | Feed · Selected | mdi:compass-outline |

### Traffic cameras · `cameras`

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Matching cameras<br>Cámaras coincidentes | `sensor`<br>`matching_cameras` | `matching` | Count | On | Feed · Device | mdi:cctv |
| Summit · West<br>Summit · West | `camera`<br>`snapshot` | `{id}:view:{view}` | Image | On | Request · Selected | HA default |

### Overhead message signs · `messagesigns`

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Matching signs<br>Paneles coincidentes | `sensor`<br>`matching_messagesigns` | `matching` | Count | On | Feed · Device | mdi:sign-text |
| I-80 EB · Sign message<br>I-80 EB · Mensaje del panel | `sensor`<br>`report_messagesigns` | `{id}:report` | Text | On | Feed · Report | mdi:sign-text |

### Snowplow locations · `snowplows`

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Matching snowplows<br>Máquinas quitanieves coincidentes | `sensor`<br>`matching_snowplows` | `matching` | Count | On | Feed · Device | mdi:snowflake |
| Recently reported plows<br>Máquinas quitanieves reportadas recientemente | `sensor`<br>`recent_plows` | `recent_plows` | Count | Trip | Feed, clock · Device | mdi:snowflake |
| Nearest recent plow<br>Máquina quitanieves más cercana con informe reciente | `sensor`<br>`nearest_plow` | `nearest_plow` | distance · mi / km | Trip | Feed, clock · Device | mdi:map-marker-distance |
| Plow 8 · Travel direction<br>Plow 8 · Sentido de circulación | `sensor`<br>`report_snowplows` | `{id}:report` | Text | On | Feed · Report | mdi:snowflake |

### Forecast road conditions · `forecast`

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Matching forecast segments<br>Tramos con pronóstico coincidentes | `sensor`<br>`matching_forecast` | `matching` | Count | On | Feed · Device | mdi:weather-cloudy-clock |
| Segment 8 · Road forecast<br>Segment 8 · Pronóstico vial | `sensor`<br>`report_forecast` | `{id}:report` | Text | On | Feed · Report | mdi:weather-cloudy-clock |

### Mountain passes · `mountainpasses`

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Matching passes<br>Pasos de montaña coincidentes | `sensor`<br>`matching_mountainpasses` | `matching` | Count | On | Feed · Device | mdi:image-filter-hdr |
| Highest recent pass gust<br>Ráfaga máxima reciente en pasos | `sensor`<br>`highest_pass_gust` | `highest_pass_gust` | wind_speed · mph / km/h | Trip | Feed, clock · Device | mdi:weather-windy |
| Lowest recent visibility<br>Visibilidad mínima reciente | `sensor`<br>`lowest_visibility` | `lowest_visibility` | distance · mi / km | Trip | Feed, clock · Device | mdi:weather-fog |
| Canyon Pass · Pass conditions<br>Canyon Pass · Estado del paso | `sensor`<br>`report_mountainpasses` | `{id}:report` | Text | On | Feed · Report | mdi:image-filter-hdr |
| Canyon Pass · Air temperature<br>Canyon Pass · Temperatura del aire | `sensor`<br>`air_temperature` | `{id}:air_temperature` | Text | Off | Feed · Selected | HA default |
| Canyon Pass · Road surface temperature<br>Canyon Pass · Temperatura del pavimento | `sensor`<br>`surface_temp` | `{id}:surface_temp` | Text | Off | Feed · Selected | mdi:thermometer |
| Canyon Pass · Visibility<br>Canyon Pass · Visibilidad | `sensor`<br>`visibility` | `{id}:visibility` | Text | Off | Feed · Selected | mdi:eye-outline |
| Canyon Pass · Wind speed<br>Canyon Pass · Velocidad del viento | `sensor`<br>`wind_speed` | `{id}:wind_speed` | Text | Off | Feed · Selected | mdi:weather-windy |
| Canyon Pass · Wind gust<br>Canyon Pass · Ráfaga de viento | `sensor`<br>`wind_gust` | `{id}:wind_gust` | Text | Off | Feed · Selected | mdi:weather-windy-variant |
| Canyon Pass · Wind direction<br>Canyon Pass · Dirección del viento | `sensor`<br>`wind_direction` | `{id}:wind_direction` | Text | Off | Feed · Selected | mdi:compass-outline |
| Canyon Pass · Maximum elevation<br>Canyon Pass · Altitud máxima | `sensor`<br>`max_elevation` | `{id}:max_elevation` | Text | Off | Feed · Selected | mdi:elevation-rise |
| Canyon Pass · Relative humidity<br>Canyon Pass · Humedad relativa | `sensor`<br>`relative_humidity` | `{id}:relative_humidity` | Text | Off | Feed · Selected | HA default |
| Canyon Pass · Precipitation<br>Canyon Pass · Precipitación | `sensor`<br>`precipitation` | `{id}:precipitation` | Text | Off | Feed · Selected | mdi:weather-rainy |
| Canyon Pass · Snowfall rate<br>Canyon Pass · Intensidad de la nevada | `sensor`<br>`snowfall_rate` | `{id}:snowfall_rate` | Text | Off | Feed · Selected | mdi:weather-snowy |

### Rest areas · `restareas`

| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |
| --- | --- | --- | --- | --- | --- | --- |
| Matching rest areas<br>Áreas de descanso coincidentes | `sensor`<br>`matching_restareas` | `matching` | Count | On | Feed · Device | mdi:parking |
| Valley stop · Location description<br>Valley stop · Descripción de la ubicación | `sensor`<br>`report_restareas` | `{id}:report` | Text | On | Feed · Report | mdi:parking |
| Valley stop · Car parking capacity<br>Valley stop · Plazas para automóviles | `sensor`<br>`car_stalls` | `{id}:car_stalls` | Count | On | Feed · Selected | mdi:car |
| Valley stop · Truck parking capacity<br>Valley stop · Plazas para camiones | `sensor`<br>`truck_stalls` | `{id}:truck_stalls` | Count | On | Feed · Selected | mdi:truck |

## Actions

Each action uses a loaded scope and returns data. Calls with user context require an administrator. Numbers in the editor use whole steps. A dash means the field has no editor default.

### Get traffic briefing · Obtener resumen de tráfico

`udot_utah.get_briefing` · Get report counts, road conditions, and published schedules from the scope’s latest data.

| Field | Accepts | Required | Default | Use |
| --- | --- | --- | --- | --- |
| `config_entry_id` | config entry | Yes | — | Choose the area or route to summarize. |
| `sources` | Feed keys | No | — | Choose feeds enabled for this scope. Omit this field to include all enabled feeds. |
| `limit` | 1–200 | No | 30 | Limit detailed reports to 1–200 per feed. Counts include every match, even when the response is too large for all details. |

### Get road reports as GeoJSON · Obtener informes viales en GeoJSON

`udot_utah.get_geojson` · Get matching points and road segments from the scope’s latest data as a GeoJSON FeatureCollection.

| Field | Accepts | Required | Default | Use |
| --- | --- | --- | --- | --- |
| `config_entry_id` | config entry | Yes | — | Choose the area or route to map. |
| `sources` | Feed keys | No | — | Choose feeds enabled for this scope. Omit this field to include all enabled feeds. |
| `limit` | 1–1500 | No | 350 | Set one limit across all feeds (1–1,500). Plow trails and detours count toward this limit. |
| `include_plow_trails` | boolean | No | false | Add a separate line for each available snowplow trail. The plow’s latest position appears as a point. |
| `include_detours` | boolean | No | false | Add a separate line for each detour UDOT publishes for a matching traffic event. |

### Get traffic report · Obtener informe de tráfico

`udot_utah.get_report` · Look up a matching report by feed and record ID, even if it has no individual entity.

| Field | Accepts | Required | Default | Use |
| --- | --- | --- | --- | --- |
| `config_entry_id` | config entry | Yes | — | Choose the area or route where the report appeared. |
| `source` | Feed key | Yes | — | Choose the feed that published the record. In a report change event, use the source field. |
| `record_id` | text | Yes | — | Use the report ID from a briefing or the record_id field from a change event. Keep any leading zeros. |

### Get trip summary · Obtener resumen del viaje

`udot_utah.get_trip_summary` · Read closure schedules, recent conditions and a short summary for one trip.

| Field | Accepts | Required | Default | Use |
| --- | --- | --- | --- | --- |
| `record_id` | text | No | — | Check whether this closure overlaps each drive, even if the report is outside the detail list. |
| `config_entry_id` | config entry | Yes | — | Choose the area or route to summarize. |
| `sources` | Feed keys | No | — | Omit to include all feeds enabled for this scope. |
| `duration_minutes` | 0–720 | No | — | Enter 1 to 720. Use 0 to check the departure instant only. |
| `offsets` | text list | No | — | Up to three offsets, such as 0, 15 and 30. Uses the saved drive duration unless you specify one. |
| `departure` | text | No | — | Optional ISO 8601 time with offset, such as 2027-02-01T08:15:00-07:00. Leave blank for now. |
| `language` | en / es | No | en | Choose the language of the short spoken summary. |

### Compare trips · Comparar viajes

`udot_utah.compare_trips` · Compare matching reports for two to four saved scopes at the same time.

| Field | Accepts | Required | Default | Use |
| --- | --- | --- | --- | --- |
| `trip_1` | config entry | No | — | Select two to four trips or supply the list of entry IDs. |
| `trip_2` | config entry | No | — | Select two to four trips or supply the list of entry IDs. |
| `trip_3` | config entry | No | — | Select two to four trips or supply the list of entry IDs. |
| `trip_4` | config entry | No | — | Select two to four trips or supply the list of entry IDs. |
| `config_entry_ids` | text list | No | — | Provide a list of two to four different configuration entry IDs. |
| `duration_minutes` | 0–720 | No | — | Enter 1 to 720. Use 0 to check the departure instant only. |
| `offsets` | text list | No | — | Up to three offsets, such as 0, 15 and 30. Uses the saved drive duration unless you specify one. |
| `departure` | text | No | — | Optional ISO 8601 time with offset, such as 2027-02-01T08:15:00-07:00. Leave blank for now. |
| `language` | en / es | No | en | Choose the language of the short spoken summary. |

### Get road forecast · Obtener pronóstico de carretera

`udot_utah.get_forecast` · Read forecast periods and their reported reasons in the order UDOT supplied them.

| Field | Accepts | Required | Default | Use |
| --- | --- | --- | --- | --- |
| `config_entry_id` | config entry | Yes | — | Choose the area or route to summarize. |
| `record_id` | text | No | — | To see one segment, enter its forecast report ID. |
| `limit` | 1–200 | No | 100 | Limit the total number of periods to 1–200 across all segments. |

## Forecast response

An invented segment illustrates a period without a reported timeframe.

```json
{
  "is_available": true,
  "segments": [
    {
      "id": "A7",
      "roadway": "Example road",
      "updated_at": null,
      "periods": [
        {
          "timeframe": "Morning",
          "condition": "Yellow",
          "condition_reason": "Wet"
        },
        {
          "timeframe": null,
          "condition": "Green",
          "condition_reason": "Dry"
        }
      ],
      "first_yellow_or_red": 0,
      "omitted_periods": 0
    }
  ],
  "omitted_segments": 0
}
```

## Event fields

Each change stream has its own limit of 200 individual changes per evaluation. Check the skipped count after a large update. The original report event includes only the flag for its feed. [Event meanings](actions.md#traffic-changes)

| Event | Fields |
| --- | --- |
| `udot_utah_report_changed` | `config_entry_id`, `source`, `record_id`, `change`, `title`, `roadway`, `direction`, `is_full_closure`, `high_importance` |
| `udot_utah_report_changes_skipped` | `config_entry_id`, `skipped` |
| `udot_utah_traffic_change` | `schema_version`, `config_entry_id`, `source`, `record_id`, `kind`, `previous_flag`, `current_flag`, `phase`, `after_gap`, `evaluated_at`, `updated_at`, `skipped` |

Regenerate this page with `python -m tools.reference` in the project’s test environment.
