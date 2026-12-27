<!-- Copyright 2026 - Foobucket -->

# Avisos, acciones y automatizaciones

[Guía rápida](es.md) · [Rutas y cámaras](es-viajes.md) · [Teléfono](#botones-del-teléfono) · [Automatizaciones](#automatizaciones) · [Resolver problemas](#si-falta-un-aviso)

## Una carretera y dos personas

Crea primero un [viaje para la I-15](es-viajes.md#preparar-un-trayecto-habitual) y activa los incidentes y las alertas. Abre **UDOT Utah → Notificaciones** con una cuenta de administrador. Prueba estos dos perfiles con el mismo viaje.

| Ajuste | Quien conduce | Otra persona de la familia |
| --- | --- | --- |
| **Crear desde plantilla** | Viaje entre semana | Resumen familiar |
| **Destino** | Teléfono de quien conduce | Otro teléfono |
| **Horario y silencio** | Lunes a viernes, de 06:00 a 09:00 | Todos los días con las 07:00 dentro del horario permitido |
| **Próxima salida** | 07:30 con 15 minutos de antelación | En blanco |
| **Hora del resumen** | En blanco para recibir cambios individuales | 07:00 y **Diario** |
| **Detalle** | Breve, con la vía y el sentido | Privado para una pantalla compartida |

1. Selecciona el viaje, el destino y las categorías. Deja los tipos de cambio sin seleccionar para admitir todos los cambios de las categorías elegidas. Un perfil solo puede restringir los resultados del viaje.
2. Usa **Vista previa** con un cierre ficticio y con una fuente no disponible. Revisa los perfiles coincidentes y las próximas fechas. La vista previa no envía mensajes.
3. **Enviar prueba** sí envía un ejemplo al destino que confirmes, incluso durante el silencio o con una regla desactivada. Se permite una prueba por minuto y administrador.
4. Marca **Activar esta regla**, pulsa **Guardar perfil** y confirma el destino. Evita duplicados comprobando si ya tienes automatizaciones que avisen del mismo cierre. **Duplicar** inicia una copia desactivada. Cambia el nombre y el destino antes de activarla.
5. Guarda antes de cambiar de perfil o plantilla. Si aparece la pregunta para descartar cambios, cancélala para seguir editando. Recargar la página puede borrar un borrador.

Cada administrador ve sus propios perfiles. Recibir mensajes no concede acceso al editor. El primer conjunto de datos completos establece el punto de partida para detectar cambios posteriores.

Si cambiaste el perfil en otra pestaña, selecciona **Recargar perfiles**. Revisa la versión guardada antes de volver a intentarlo. Al recargar se descarta el borrador. Una pestaña desactualizada no puede silenciar, reanudar ni borrar el perfil actual.

## Probar una regla a otra hora

1. Elige **Clima en el cañón** y un viaje con estaciones meteorológicas. En **Mensaje**, elige **Viaje de ejemplo** y una fecha a las 05:45 en la zona horaria del perfil. En blanco se usa la hora actual.
2. Selecciona **Pavimento a 29 °F (−1,7 °C)** y pulsa **Vista previa**. Con los umbrales y el silencio iniciales, el aviso queda pendiente hasta las 06:00. Entonces se vuelve a comprobar que la lectura siga vigente. Elige **Omitir** para descartar los avisos durante el silencio.
3. Consulta **Decisión de entrega** y usa **Editar criterios** para ajustar la regla. En un perfil desactivado verás lo que pasaría si lo activaras. Prueba también un horario modificado, el final de unas obras, un panel, un pronóstico, un quitanieves o la recuperación de la fuente.
4. **Comparar detalles del mensaje** muestra las versiones para pantalla de bloqueo, ampliada y hablada. Los avisos privados omiten los datos del viaje.

La vista previa usa ejemplos ficticios sin descargar informes, enviar avisos ni cambiar la cola. No puede predecir la presencia, el estado de un auxiliar o la disponibilidad futura del dispositivo. Comprueba que el viaje tenga la fuente seleccionada. Los envíos reales solo usan las fuentes activadas.

## Elegir qué recibir

- **Cierres totales** incluye informes nuevos, cambios a cierre total y ediciones de cierres. En **Cambios de informe**, elige los tipos concretos que te interesan. El fin del período o la retirada de un aviso no confirman una reapertura.
- **Obras programadas** permite avisar antes de un período publicado. **Anticipación (min)** empieza en 30. Pon cero para desactivar el aviso previo. Puedes elegir también el inicio o el fin del período.
- **Clima en el cañón** permite vigilar el tiempo, el pronóstico y los quitanieves. Los umbrales iniciales son pavimento a 32 °F o menos, visibilidad de 1 milla o menos y ráfagas de 45 mph o más. Introduce los valores en las unidades de los controles. Una lectura sin unidad confirmada no activa el umbral.
- **Estado del servicio** te avisa si una fuente pierde o recupera la cobertura completa. Revisa también los filtros por vía, sentido y gravedad. Separa las etiquetas completas con comas.

**Unidades de los umbrales** empieza con las del viaje de ejemplo. Todos los viajes del perfil usan el mismo límite aunque sus unidades sean distintas. Cambiar la visualización conserva el valor guardado. Los límites iniciales equivalen a 0 °C, 1,609344 km y 72,42048 km/h. En **Datos incluidos** puedes elegir **Carriles afectados** y **Motivo del pronóstico**.

Activa **Exigir dos lecturas meteorológicas consecutivas que cumplan el umbral** si recibes demasiados avisos por lecturas aisladas. La segunda observación debe ser más reciente. Una interrupción, una lectura antigua o una medición fuera del umbral reinicia la cuenta. Esta opción puede retrasar o evitar un aviso meteorológico. No afecta a los cierres.

### Destinos y privacidad

| Destino | Qué recibe |
| --- | --- |
| `persistent_notification.create` | Un mensaje privado genérico. Otras personas pueden ver el panel de notificaciones de Home Assistant. |
| `notify.mobile_app_…` | Texto y, en dispositivos compatibles, botones para abrir Home Assistant. |
| Una entidad `notify` | Un título y un mensaje mediante `notify.send_message`. |
| Un script local `script.udot_…` | Los campos `title` y `message`. Configura la voz, el altavoz y las condiciones de reproducción dentro del script. |

**Privado** pide abrir Home Assistant sin mostrar información del viaje. **Breve** puede incluir vía y sentido. **Detallado** añade los campos que elijas, como ubicación, período, antigüedad e impacto. **Hablado** los convierte en frases. El idioma se aplica al formato del mensaje. Los textos de UDOT pueden seguir en inglés.

Deja en blanco **Nombre público del viaje** si el teléfono está a la vista de otras personas. Activa **Nombres de viajes en resúmenes** solo si el destino es adecuado para mostrar las etiquetas. La integración envía texto sin adjuntar la clave ni imágenes. El teléfono, un script o el servicio de voz pueden conservar los mensajes.

### Botones del teléfono

En **Persona y destino → Teléfono y reinicios → Botones del teléfono**, elige **Revisar**, **Ruta, cámaras y revisión** o una opción con **Posponer** y **Confirmar**. Puedes añadir la ruta o las cámaras como tercer botón. Los controles disponibles dependen de la aplicación móvil y del dispositivo.

Al abrir un control, inicia sesión como administrador propietario del perfil y confirma la solicitud. El enlace por sí solo no cambia el aviso. Editar el perfil invalida los controles anteriores. Los mensajes privados y los resúmenes de varios viajes omiten los enlaces a un viaje concreto. Las pruebas usan **Revisar**. Si el enlace no se abre, usa **Decisiones recientes**.

- **Posponer** silencia el incidente durante 30 minutos. **Confirmar** lo silencia durante 24 horas. Los controles caducan a los 30 minutos y solo se usan una vez.
- Estos controles corresponden a un solo incidente. Los resúmenes pueden incluir varios avisos y no ofrecen esos botones. Si dos viajes comparten un cierre, el perfil agrupado sigue el aviso mientras afecte a cualquiera de los dos.
- **Silenciar** pausa todo el perfil durante 24 horas. Usa **Reanudar** para quitar la pausa. Para desactivarlo indefinidamente, desmarca **Activar esta regla** y guarda.
- **Eliminar** borra el perfil y su historial local. Eliminar un viaje de forma permanente también elimina los perfiles que lo incluyen, aunque sigan otros viajes.

Si tienes una salida habitual, **Pausar hasta el próximo viaje** silencia ese incidente hasta la siguiente salida permitida en el plazo de una semana. En **Avisos pendientes y pausas** verás el viaje, el motivo, la próxima revisión, la caducidad y si el aviso se guarda para el reinicio. Usa **Finalizar pausa** o **Cancelar** para quitar la excepción. Solo el propietario ve estos datos.

## Programar entregas

**Hora de salida.** Una salida a las 07:30 con 15 minutos de antelación solicita el resumen a las 07:15. Puedes elegir entre 0 y 180 minutos. Los días seleccionados corresponden al día de salida. Para salir el lunes a las 00:10 con 15 minutos de margen, permite el envío el domingo a las 23:55. Comprueba también el período de silencio.

Un resumen de las 23:00 retenido hasta las 06:00 sigue correspondiendo a la noche anterior. El siguiente resumen de las 23:00 conserva su horario. Los recordatorios de salida caducan al llegar la hora de salida.

Si el resumen y la salida coinciden en un perfil, recibirás un solo mensaje. Comprueba la antigüedad de los datos antes de salir. **Datos retrasados** indica que la información supera el intervalo normal de actualización. La integración da prioridad a las consultas pendientes un ciclo antes del aviso y mantiene los límites habituales.

**Seguir esta salida.** Selecciona una salida en la comparación o abre esta opción en un perfil activo. Elige un viaje del perfil, una salida en las próximas 24 horas y una duración de 1 a 720 minutos. Confirma **Iniciar seguimiento privado** y el destino. Se necesitan datos recientes y completos de incidentes.

Cada minuto se revisan los informes disponibles. Recibirás un único aviso privado si cambia la coincidencia entre el trayecto y los horarios publicados de cierres totales. La coincidencia no predice retrasos. Se mantienen el silencio, las pausas y las condiciones de entrega. Otro seguimiento en el mismo perfil sustituye al anterior. Termina a la hora de salida, tras un intento de envío, al editar o eliminar el perfil o al reiniciar Home Assistant. Para cancelarlo, abre **Avisos pendientes y pausas**.

**Días festivos.** Configura la integración Workday para tu región y escribe el ID de su sensor binario en **ID de entidad auxiliar**. Debe estar en `on` al enviar el aviso. Si el recordatorio cae antes de medianoche, usa una plantilla para consultar el día de salida. Un auxiliar no disponible impide la entrega. Para una excepción puntual, usa **Omitir la próxima salida** o **Pausar hasta el viernes inclusive**. Esta última pausa termina el sábado a las 00:00 en la zona del perfil.

**Resumen semanal.** En **Hora del resumen (opcional)**, escribe 16:30. En **Día del resumen**, elige el viernes e incluye ese día y hora en el horario permitido. El resumen combina cambios pendientes con los totales actuales de incidentes de los viajes. **Omitir resúmenes vacíos** requiere un cambio pendiente. Si además necesitas un recordatorio de salida independiente, crea otro perfil.

El resumen semanal incluye la situación actual y los cambios pendientes de las últimas 24 horas. Para estudiar los siete días, abre **Tendencias de incidentes**. Los mensajes detallados muestran hasta seis viajes en el orden guardado y cuántos se omitieron. Los recuentos incluyen todas las coincidencias del viaje, aunque tus avisos tengan filtros más restrictivos. Si varios viajes comparten un incidente, puede aparecer en cada uno. Comprueba los horarios de cierre y las fuentes sin datos antes de salir.

Los tres primeros cambios dan prioridad a los cierres nuevos, las alertas de mayor prioridad y los cambios de horario. Un mismo informe compartido se muestra una vez en esa lista. Para ver el resto, pulsa **Revisar** en un teléfono compatible o consulta **Otros cambios del último resumen** en el perfil. La lista está disponible hasta 30 minutos en la sesión actual. **Sin cambios pendientes** puede aparecer aunque falten datos de un viaje.

**Horario y silencio.** Un intervalo nocturno corresponde al día en que empieza. Usar la misma hora de inicio y fin quita esa restricción. El silencio predeterminado va de las 22:00 a las 06:00. **Retener** vuelve a comprobar los informes antes del envío. **Omitir** descarta el aviso. Se usa la zona de Home Assistant, salvo que indiques otra como `America/Denver`. Al adelantar el reloj, el resumen de una hora omitida pasa al primer minuto observado tras el cambio. Al atrasarlo, la hora repetida no duplica el mismo resumen programado.

**Presencia.** En **Filtros y umbrales**, usa un ID como `person.conductor`, `device_tracker.telefono`, `binary_sensor.presencia` o `input_boolean.en_casa`. **Solo en casa** requiere `home` u `on`. **Solo fuera de casa** admite otros estados conocidos. Las otras opciones añaden un resumen al llegar o salir. La comprobación es por minuto. Un estado desconocido o no disponible bloquea el envío. El primer estado conocido establece la referencia. Si también indicas un auxiliar obligatorio, por ejemplo `input_boolean.dia_laboral`, debe estar en `on`.

**Frecuencia.** La pausa inicial es de 15 minutos por incidente. La opción **Agrupar viajes coincidentes** reúne avisos solapados. El límite inicial por destino es de tres mensajes inmediatos en diez minutos. En **Aumentos de prioridad**, elige qué hacer con un cierre nuevo, el cambio a cierre total o un aumento de prioridad de una alerta. Puedes respetar la pausa, omitirla u omitir también la espera hasta el resumen. Siguen vigentes el silencio, los auxiliares, la presencia y los límites de entrega.

### Si falta un aviso

Revisa **Decisiones recientes** en el perfil guardado.

| Resultado | Qué comprobar |
| --- | --- |
| Sin decisiones | Confirma que el perfil estaba activo antes del cambio y que el viaje ya tenía datos. |
| Filtros no cumplidos o fuera de horario | Revisa categorías, tipo de cambio, vía, sentido, día y zona horaria. |
| Auxiliar apagado o presencia no cumplida | Abre el estado actual de la entidad. Una entidad ausente bloquea el envío. |
| En cola, retenido o en resumen | Consulta el siguiente horario permitido. El informe puede cambiar antes de que se envíe. |
| Informe repetido o pausa entre mensajes | Comprueba los viajes solapados. Una nueva marca de tiempo por sí sola no justifica otro aviso. |
| El informe cambió antes del envío | Se descartó el texto anterior al recibir datos más recientes. |
| Destino no disponible, fallo o permiso revocado | Revisa el dispositivo, el script y los permisos de administrador del propietario. No se cambia de destino automáticamente. |
| Aceptado por Home Assistant | Revisa la conexión, los permisos y el historial del teléfono. La aceptación no confirma que el mensaje se haya mostrado. |
| Entrega incierta | El destino tardó más de diez segundos. Comprueba si recibiste el mensaje antes de repetir una prueba. No hay reintento automático. |

### Recuperar avisos pendientes

Por defecto, los avisos en espera se descartan al reiniciar o recargar. Activa **Teléfono y reinicios → Recuperar avisos pendientes** para guardar huellas de los informes aptos durante un máximo de 24 horas. La integración espera datos completos recientes y vuelve a comprobar el informe, el viaje y la versión del perfil. Una caída repentina puede impedir guardar el último cambio. Editar o eliminar el perfil borra lo pendiente. No se recuperan solo con la huella los retiros, lecturas caducadas, fallos de fuente o períodos vencidos.

Home Assistant guarda hasta 32 perfiles en `.storage/udot_utah.notifications`. Hay espacio para 256 avisos en espera y 200 decisiones recientes en toda la instalación. Las decisiones se conservan hasta 48 horas de uso activo. Protege el archivo y las copias de seguridad. La recuperación añade huellas, identificadores de viaje y fuente, tipos de cambio, revisiones y fechas de vencimiento. El texto de los informes se mantiene en memoria.

## Automatizaciones

Usa los [nombres de las acciones](es.md#consultar-informes) en **Ajustes → Herramientas → Acciones**. Las acciones leen los datos ya disponibles de viajes cargados. Requieren permisos de administrador cuando hay un usuario asociado. También pueden ejecutarse desde automatizaciones del sistema. Limita quién puede ejecutar los scripts con datos privados.

### Comparar dos rutas antes del trabajo

Sustituye los dos ID de ejemplo por sensores de incidentes de viajes distintos. Añade esta automatización desde el editor YAML. Publica un mensaje en el panel compartido de Home Assistant. Usa nombres neutros si más personas ven el panel.

```yaml
alias: Comparar los dos trayectos
triggers:
  - trigger: time
    at: "07:15:00"
conditions:
  - condition: time
    weekday: [mon, tue, wed, thu, fri]
actions:
  - action: udot_utah.compare_trips
    data:
      config_entry_ids:
        - "{{ config_entry_id('sensor.ruta_a_incidentes_coincidentes') }}"
        - "{{ config_entry_id('sensor.ruta_b_incidentes_coincidentes') }}"
      language: es
      departure: "{{ (now() + timedelta(minutes=15)).isoformat() }}"
    response_variable: rutas
  - action: persistent_notification.create
    data:
      notification_id: comparacion_de_rutas
      title: Trayectos de hoy
      message: >-
        {% if rutas.shared_events is none %}
          Faltan datos completos de incidentes.
        {% else %}
          En común hay {{ rutas.shared_events }}.
          Solo en A hay {{ rutas.unique_events[config_entry_id('sensor.ruta_a_incidentes_coincidentes')] }}.
          Solo en B hay {{ rutas.unique_events[config_entry_id('sensor.ruta_b_incidentes_coincidentes')] }}.
        {% endif %}
```

`shared_events` cuenta una vez cada incidente que afecta a dos o más viajes. `unique_events` contiene los recuentos exclusivos por ID de viaje. Ambos quedan en `null` si falta cobertura completa. Para consultar la hora actual, omite `departure`. Al indicar una hora de salida incluye su diferencia respecto a UTC.

### Consultar y anunciar un viaje

Añade estos pasos a un script o automatización. Cambia la entidad de ejemplo, el servicio de voz y el altavoz por los tuyos. Si la fuente no está habilitada, quítala de `sources`. El resumen hablado puede incluir información que otras personas oigan.

```yaml
- action: udot_utah.get_trip_summary
  data:
    config_entry_id: "{{ config_entry_id('sensor.ruta_a_incidentes_coincidentes') }}"
    sources: [events, alerts]
    language: es
  response_variable: viaje
- action: tts.speak
  target:
    entity_id: tts.mi_voz
  data:
    media_player_entity_id: media_player.cocina
    message: "{{ viaje.summary }}"
```

En `viaje.sources.events`, comprueba que `status` sea `complete` antes de usar `matching_records` o `full_closures`. El total de cierres cuenta cada informe una vez. `within_published_window` incluye la hora de inicio y excluye la de fin. `scheduled` indica cierres futuros y `unknown_flags` cuenta incidentes sin confirmación del indicador. Consulta `records` para ver hasta doce detalles y `omitted_details` para saber cuántos faltan.

### Consultar detalles y geometría

| Acción | Lo que debes comprobar |
| --- | --- |
| `get_forecast` | Lee `is_available` y `segments`. Puedes indicar `record_id`. Admite entre 1 y 200 períodos en total, 100 por defecto, y hasta 50 tramos. |
| `get_briefing` | `limit` acepta de 1 a 200 registros por fuente, 30 por defecto. En cada fuente consulta `matching_records`, `records` y `omitted_records`. Lee las medidas junto con `measurement_units`. |
| `get_report` | Indica `source` y `record_id`. Conserva los ceros iniciales usando texto. Comprueba `is_available` y `found` antes de acceder a `record`. |
| `get_geojson` | `limit` acepta de 1 a 1 500 elementos entre todas las fuentes, 350 por defecto. Activa `include_plow_trails` o `include_detours` si los necesitas. Comprueba `omitted` y `unavailable_feeds`. Los informes sin geometría no se dibujan. |

Los diez identificadores de fuente son `events`, `alerts`, `roadconditions`, `weatherstations`, `cameras`, `messagesigns`, `snowplows`, `forecast`, `mountainpasses` y `restareas`. Cada respuesta se limita a 1 MiB. El mapa admite hasta 30 000 posiciones. Mantén privados los archivos con coordenadas.

### Detectar un segundo cierre

En **Ajustes → Automatizaciones y escenas**, crea una automatización y busca UDOT Utah. Elige el viaje y uno de estos disparadores.

| Disparador | Cuándo se activa |
| --- | --- |
| **Cierre total reportado** | Aparece un cierre total o un incidente pasa a ser un cierre total, aunque ya haya otro en la ruta. |
| **Comenzó el intervalo publicado** | Un informe existente entra en el horario publicado. |
| **Se perdió la cobertura de una fuente** | Una fuente que ofrecía datos completos deja de hacerlo. |

La condición **Un cierre publicado coincide con el viaje** comprueba si algún cierre coincide con el trayecto. Si faltan datos, la condición puede dar un resultado negativo. Eso no confirma que la vía esté abierta. Para comprobar solo el informe que cambió, elige el primer plano de la lista.

En **Ajustes → Automatizaciones y escenas → Planos**, importa uno de estos enlaces y crea una automatización con tu viaje.

- [Cambio antes de salir](../blueprints/automation/udot_utah/departure-change.yaml) comprueba si el cierre que cambió coincide con el viaje previsto.
- [Cambio de tráfico](../blueprints/automation/udot_utah/traffic-change.yaml) permite detectar un cierre nuevo (`closure_reported`) o un cambio a cierre total (`closure_escalated`) aunque ya haya otro. Crea una regla para cada caso.
- [Primer cierre total](../blueprints/automation/udot_utah/closure-notification.yaml) responde al paso del indicador general de apagado a encendido.
- [Cambio de informe](../blueprints/automation/udot_utah/record-changes.yaml) distingue entradas (`added`), ediciones (`updated`), salidas del viaje (`left_scope`) y retiros por UDOT (`removed`).

Para crear un disparador propio, usa `udot_utah_traffic_change` y filtra por `config_entry_id`, `source` y `kind`. El evento original `udot_utah_report_changed` utiliza `change` para incidentes y alertas. Tras una interrupción, revisa `after_gap` en el evento de tráfico. Si aparece `overflow` o `udot_utah_report_changes_skipped`, consulta `skipped` y pide un nuevo resumen. Cada flujo admite hasta 200 cambios individuales por evaluación.
