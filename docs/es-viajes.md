<!-- Copyright 2026 - Foobucket -->

# Rutas, mapas y cámaras

[Guía rápida](es.md) · [Comparar rutas](#comparar-rutas) · [Viajar en invierno](#viajar-en-invierno) · [Tarjetas y cámaras](#tarjetas-y-cámaras) · [Avisos](es-avisos.md)

## Preparar un trayecto habitual

Para comparar la I-15 con otra ruta, crea un viaje por trayecto. Un administrador puede editar ambos en **UDOT Utah → Rutas**. Si solo quieres seguir una zona alrededor de casa, empieza con un único viaje de radio fijo.

1. En **Ajustes → Dispositivos y servicios**, añade **UDOT Utah**. Usa el preajuste **Trayecto habitual** y llama al viaje **I-15 norte**. Elige un punto cerca de tu salida y un radio de 6 millas.
2. En **Rutas**, elige el viaje. En **Vías (I-15, US-89)**, escribe `I-15` y elige el sentido norte. Si faltan datos de vía o dirección, se admiten informes sin esos datos a menos que marques **Exigir datos de vía y dirección**.
3. Para seguir una ruta larga, cambia **Área** a **Dibujar corredor**. Marca cada curva y deja un margen de 1 milla a cada lado. Para corregir un punto, arrástralo o elige su número, cambia la longitud y la latitud y pulsa **Reemplazar**. Usa **Antes**, **Después** o **Invertir** para cambiar el orden.
4. En **Fuentes y favoritos**, abre los incidentes. Para delimitar un tramo, indica una sola carretera y escribe ambos postes en **Milla inicial** y **Milla final**. El tramo 288–298 incluye un informe de las millas 300–296 porque se solapan. Mencionar una salida en el texto no basta.
5. Pulsa **Revisar cambios**. Comprueba las coincidencias, los registros seleccionados, las entidades estimadas y los favoritos ausentes. Quitar una fuente borra sus filtros y favoritos. Pulsa **Guardar viaje**. Si vuelves a editarlo, revisa de nuevo el resultado.

![Ejemplos de un radio de seis millas y un corredor con una milla de margen en el valle de Salt Lake](assets/scope-atlas.svg)

El dibujo une los puntos con líneas rectas. En un cañón, añade puntos en las curvas para evitar carreteras cercanas. También puedes usar **Importar geometría → Usar GeoJSON**. Pega un `LineString`, `MultiLineString` o un `Feature` o `FeatureCollection` con líneas en coordenadas WGS84. Cada línea requiere al menos dos pares `[longitud, latitud]`. El máximo es de 50 líneas, 5 000 posiciones y 200 000 caracteres. La ruta se procesa localmente.

Para añadir una curva con el teclado, elige la línea y el punto anterior. Escribe las nuevas coordenadas y pulsa **Insertar tras el punto**. Comprueba si la franja sombreada incluye vías de servicio. Puedes elegir **Deshacer** o **Rehacer**.

En **Duración del viaje en minutos** puedes guardar una duración habitual de 1 a 720 minutos. Deja el campo vacío para consultar solo el momento de salida.

### Ajustar los resultados

| Quiero… | Qué cambiar |
| --- | --- |
| Seguir una zona de Home Assistant | Elige **Seguir una zona**. Se usa su centro. Ajusta tu propio radio. La presencia en la zona no cambia el área. |
| Ver todo el estado | Elige **Todo Utah**. Si indicas un centro, se muestran primero las ubicaciones más cercanas. |
| Ver los registros en el sentido de la marcha | Activa **Preferir orden del trayecto** para el corredor. Usa **Invertir** si dibujaste la ruta en sentido contrario. |
| Seguir alertas regionales | Conserva **Incluir informes sin ubicación** para los avisos sin geometría. Al elegir regiones solo aparecen los avisos que coinciden con ellas. |
| Ver más estaciones y menos cámaras | Cambia el límite de cada fuente. El valor inicial es cinco registros por fuente y el intervalo permitido es de 1 a 200. Un registro puede crear varias entidades. Los totales y calendarios abarcan todas las coincidencias. |
| Conservar una cámara | Guarda primero la fuente y espera a que cargue. Busca por título o ID, elige las vistas y pulsa **Fijar selección**. Varias vistas de una cámara ocupan una sola plaza. Los favoritos ausentes reservan plaza y siguen sujetos a los filtros. |
| Corregir una excepción | Revisa **Área personalizada** dentro de la fuente. Elige **Restaurar ajustes del viaje** para volver a heredar la configuración general. |

En **Copiar o transferir ajustes guardados**, usa **Duplicar** para crear un segundo viaje con la misma conexión y los últimos ajustes guardados. Guarda primero los cambios que quieras copiar. Al duplicar o importar, se te pedirá confirmación antes de reemplazar un borrador. Los perfiles de avisos se mantienen aparte. **Exportar preajuste** omite las ubicaciones y preferencias locales. **Exportar ruta privada** incluye la geometría, los filtros y favoritos. La zona se convierte en un centro fijo. Ninguno de los archivos contiene tu clave. Para aplicar los ajustes, elige **Importar borrador**, revisa el mapa y guarda. Mantén la ruta privada fuera de los archivos compartidos.

**Crear viaje de vuelta** guarda una copia y abre un borrador con el orden de las líneas y los puntos invertido. Puedes invertir también el sentido principal. Revisa los ajustes de cada fuente y la orientación de las cámaras por separado. Si descartas el borrador, la copia permanece guardada.

En **Revisar cambios**, compara las fuentes, el área, las unidades, los favoritos y las entidades estimadas. Abre **Por qué coinciden estos informes** o **Por qué faltan informes** para ver ejemplos y el primer motivo de exclusión. Los registros sin plaza siguen contando si pasan los filtros. Si falta una vista de cámara, pulsa **Revisar favorito** y busca un reemplazo con **Más resultados**. También puedes conservar el favorito por si la vista vuelve a estar disponible.

### Frecuencia de consulta

| Fuentes | Intervalo habitual |
| --- | --- |
| Incidentes de tráfico y alertas públicas | 2 minutos |
| Paneles de mensajes y quitanieves | 3 minutos |
| Condiciones actuales y estaciones meteorológicas | 5 minutos |
| Pronósticos y pasos de montaña | 10 minutos |
| Lista de cámaras y vistas | 15 minutos |
| Áreas de descanso | 24 horas |

Estos intervalos indican cuándo se vuelve a consultar una fuente. Las pausas del servicio y las solicitudes en cola pueden alargarlos. La hora de observación depende de UDOT. La capacidad publicada de un área de descanso no indica cuántas plazas quedan libres.

## Comparar rutas

1. En **UDOT Utah → Resumen → Salida y comparación**, elige una hora en la zona horaria de tu dispositivo y hasta tres viajes adicionales. Pulsa **Mostrar resumen**. Los resultados se muestran en la zona horaria de Home Assistant.
2. Al adelantar el reloj, evita una hora que no exista. Al atrasarlo, usa **Hora repetida** para distinguir las dos opciones. En Utah, la primera 1:30 de la madrugada corresponde a GMT−6 y la segunda a GMT−7. Borra la hora de salida para volver al momento actual.
3. Lee **Sucesos comunes** y **Solo en este viaje**. Una obra en ambas rutas y un choque solo en la I-15 dan un suceso común y uno exclusivo de la I-15. Un informe común puede afectar a dos de cuatro rutas. Si falta cobertura completa de incidentes en algún viaje, ambos resultados quedan sin determinar.

Para comparar tres horas, introduce **35** en **Minutos de viaje para esta comparación** y conserva las salidas posteriores de 15 y 30 minutos. Si dejas la duración en blanco, se usa la de cada viaje. Cero comprueba solo el instante de salida. Puedes cambiar los minutos adicionales o borrar una o ambas salidas posteriores.

Imagina un cierre total de 7:30 a 8:00. Un viaje de 35 minutos que empieza a las 7:10 coincide con ese cierre durante 15 minutos. A las 7:25 coincide 30 minutos y a las 7:40 coincide 20. Pulsa **Consultar inicio publicado** para comprobar las 7:30 y luego **Consultar fin publicado** para comprobar las 8:00. Ya no hay coincidencia con ese intervalo. Eso no confirma que se haya reabierto la carretera ni permite estimar la demora.

Si hay varios cierres, **Mayor coincidencia** muestra el tiempo más largo para un solo informe. Despliega el recuento para revisar los demás. Esta cifra se omite si faltan detalles.

Despliega el recuento de cierres para consultar los tramos, viajes afectados y horarios. **Horario desconocido** cuenta los cierres sin un intervalo válido. **Cierre sin confirmar** cuenta los informes cuyo indicador de cierre total se desconoce. Revisa las diferencias entre filtros y las horas de descarga.

**Marcar primera salida durante 15 min** permite comparar la primera salida con consultas posteriores. La referencia permanece solo en memoria mientras tengas abierto el resumen. Un cambio de ajustes, una interrupción o una lista incompleta puede borrar la referencia. Para una salida futura con duración, **Seguir esta salida** abre [Notificaciones](es-avisos.md). Necesitas un perfil activo para el viaje y debes confirmar el seguimiento.

![Ejemplo de un resumen de viaje con datos ficticios](assets/udot-briefing.png)

La hora de salida sirve para comprobar los horarios publicados. El tiempo meteorológico corresponde a las observaciones disponibles al hacer la consulta. Un cierre puede estar programado, dentro del período publicado, finalizado o sin horario confirmado. Consulta la hora de inicio y fin. Un recuento menor no predice la duración ni la seguridad del trayecto.

El resumen consulta los datos guardados en Home Assistant cada minuto mientras está visible. Se pausa si ocultas la página, enfocas un resultado o cambias la selección. Pulsa **Mostrar resumen** para aplicar los cambios. Abre de nuevo el mapa, el pronóstico o el historial para actualizar esas vistas.

### Mapa e historial

- **Mostrar mapa** dibuja los puntos y tramos publicados. Marca antes **Incluir recorridos de quitanieves** o **Incluir desvíos** si los necesitas. Revisa los elementos omitidos y las fuentes sin datos. Un informe sin coordenadas puede figurar en el recuento sin aparecer en el mapa.
- Elige **Capa** o **Combinar capas** para ver, por ejemplo, incidentes y quitanieves. Toca un punto o selecciónalo en la lista. Los círculos numerados agrupan ubicaciones cercanas. Las líneas discontinuas muestran desvíos y las punteadas, posiciones anteriores de quitanieves. Usa **Ajustar** para volver a ver el conjunto.
- Busca una vía, ubicación, ID o milla. La lista muestra hasta 25 resultados por página. Usa **Resultados siguientes** y pulsa **Intro** en una fila para centrarla. Toca un círculo numerado para ver el grupo y pulsa **Mostrar todos los resultados** para salir de él. Los filtros de búsqueda y las capas ocultan elementos de la lista. Los límites de exportación pueden omitir otros.
- **Estado de las fuentes** muestra la última descarga completa, el uso de la caché y la espera aproximada. Recargar la página no evita el límite de solicitudes.
- **Tendencias de incidentes** consulta el historial de **Incidentes coincidentes** de ese viaje. Cada fila representa una hora local durante los últimos siete días. Si a las 07:00 aparece `3/5` con un máximo de dos, hubo al menos un informe en tres de los cinco días con datos y se observaron hasta dos a esa hora. Cuando una hora se repite en otoño, se conserva la cifra más alta y se cuenta el día una sola vez. Un cierre prolongado puede contar varios días. Las horas sin datos no se cuentan como cero.
- Para ver el gráfico, conserva el historial del sensor y comprueba que **History** y **Recorder** estén disponibles. El cálculo se hace en el navegador con los cambios ya registrados. No se crea una segunda base de datos.

## Viajar en invierno

Empieza con **Viaje al cañón**. Activa **Resúmenes de viaje**. En **Rutas → Antigüedad máxima en minutos**, revisa los límites antes de crear avisos.

Elige **Resumen de montaña** para consultar cierres, estado vial, observaciones y pronósticos disponibles. Usa **Ver informe** para comprobar la ubicación de una lectura. El orden en un corredor es aproximado. Comprueba los tramos en curvas y cruces.

En **Estado vial, paneles y pronóstico → Restricciones publicadas y previstas**, busca **Comparar valores publicados**. Aparece si se publica una dimensión o un peso con una unidad reconocida. Introduce un valor positivo en la unidad indicada. El navegador lo borra al actualizar el resumen. Comprueba el sentido, las unidades y la restricción original con UDOT. La comparación no determina si cabe el vehículo ni si se permite el paso.

| Fuente | Antigüedad máxima inicial | Qué revisar |
| --- | --- | --- |
| Estaciones meteorológicas de carretera | 30 minutos | Temperatura mínima del pavimento y ráfaga máxima. Una estación a 31 °F puede activar el indicador de pavimento a 32 °F o menos. La temperatura del aire es otra medición. |
| Pasos de montaña | 60 minutos | Visibilidad mínima en millas y ráfaga máxima en mph. Una descripción sin una medida confirmada queda en el informe. |
| Quitanieves | 15 minutos | Posiciones recientes y distancia en línea recta al centro o al corredor. La posición no demuestra que se haya despejado la carretera. |

Se excluyen las lecturas sin fecha, con fecha futura o que ya alcanzaron el límite. Volver a descargar la misma lectura no cambia su antigüedad. Si hay quitanieves coincidentes pero ninguna posición reciente válida, la cantidad es desconocida. **Períodos del pronóstico** conserva los intervalos de UDOT. Una previsión de «3 a 6 horas» se refiere a la hora del pronóstico.

## Tarjetas y cámaras

1. Edita tu panel y añade la tarjeta **UDOT Utah**. Elige **Una entidad del viaje**. Deja **Solo resúmenes** activo o desactívalo para elegir entidades individuales. La tarjeta muestra hasta 100 entidades visibles para la cuenta actual.
2. Activa **Galería de cámaras** y elige **Cámaras favoritas primero** entre las vistas del viaje. Para una pantalla dedicada, usa **Mostrar solo cámaras**. El sentido de la cámara indica hacia dónde mira.
3. De forma predeterminada, pulsa **Cargar vistas visibles** para solicitar fotos. En **Actualizar imágenes cada (segundos)** elige entre 30 y 600 segundos. El valor inicial es 60. Usa **Pantalla completa** para ampliar una foto fija y ciérrala para volver a la galería.

En una pantalla compartida, elige **Resumen de salida** para ver solo las entidades disponibles de cierres, horarios y descargas. La tarjeta no solicita comparaciones de administrador. Si faltan datos, comprueba los permisos y los resúmenes del viaje.

Usa **Pausar** en una vista o **Pausar todas** en la galería. **Reanudar todas** respeta las pausas individuales. En pantalla completa, **Vista anterior** y **Vista siguiente** recorren las imágenes ya cargadas. Si tienes al menos dos favoritas cargadas y abres una de ellas, recorrerás esas favoritas. Pulsa **Esc** para volver.

![Ejemplo de tarjeta de UDOT Utah](assets/udot-card.png)

Si prefieres YAML, sustituye la entidad de ejemplo por una de tu viaje.

```yaml
type: custom:udot-utah-trip
title: Trayecto de mañana
scope_entity: sensor.mi_viaje_incidentes_coincidentes
summary_only: true
gallery: true
refresh_seconds: 120
low_data: true
compact: true
```

El atributo `image_status` distingue una vista aún no solicitada (`not_requested`), una imagen recibida (`retrieved`), dos descargas idénticas (`repeated`), un fallo (`failed`) y una vista no disponible (`unavailable`). `last_retrieved` indica la hora de descarga. Comprueba la hora impresa en la foto. La galería puede conservar la imagen anterior tras un fallo. La integración no archiva imágenes.

### Paneles completos

Crea un panel vacío en **Ajustes → Paneles**, abre su editor de configuración sin procesar y pega el contenido de un archivo. Los ejemplos incluyen textos en inglés. Conserva los ID de las entidades y las claves de YAML al traducir los títulos.

| Para… | Archivo | Fuentes útiles |
| --- | --- | --- |
| Ir al trabajo | [Trayecto diario](../dashboards/daily-commute.yaml) | Incidentes, alertas y paneles de mensajes |
| Consultar la nieve | [Invierno](../dashboards/winter-driving.yaml) | Estaciones, pasos y quitanieves |
| Ver imágenes | [Cámaras](../dashboards/camera-wall.yaml) | Cámaras y estaciones |
| Revisar Utah | [Todo el estado](../dashboards/statewide.yaml) | Incidentes y alertas |
| Cruzar la montaña | [Montaña](../dashboards/mountain-travel.yaml) | Pasos, condiciones actuales, pronóstico y quitanieves |
| Comprobar el servicio | [Diagnóstico](../dashboards/integration-health.yaml) | Cualquier fuente |

Estos paneles usan tarjetas nativas y muestran hasta 24 filas por tabla. No sumes recuentos de viajes que se solapan. Un incidente puede aparecer en varios.
