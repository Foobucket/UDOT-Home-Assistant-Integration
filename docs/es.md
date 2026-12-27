<!-- Copyright 2026 - Foobucket -->

# UDOT Utah en español

[Inicio](../README.md) · **Guía rápida** · [Rutas, mapas y cámaras](es-viajes.md) · [Avisos y automatizaciones](es-avisos.md) · [Resolver problemas](#resolver-problemas)

> [!NOTE]
> **¿Ya usas UDOT Utah?** Antes de actualizar a la versión 2.2.0, haz una copia de seguridad completa de Home Assistant. Conserva tus viajes y los identificadores de tus entidades. [Actualizar o restaurar](#actualizar-o-restaurar)

Consulta los incidentes, cierres y condiciones de las carreteras de Utah desde Home Assistant. Cada **viaje** representa una zona o una ruta que te interesa. Puedes configurar uno para los alrededores de tu casa y otro para el trayecto al trabajo.

[Instalar](#instalar-udot-utah) · [Primer viaje](#crear-tu-primer-viaje) · [Consultar informes](#consultar-informes) · [Recibir avisos](#recibir-avisos) · [Privacidad](#privacidad)

**Novedades de la versión 2.2.** Indica cuánto suele durar el viaje. Compara hasta tres horarios de salida en cuatro rutas, revisa las restricciones y comprueba qué cambia. La coincidencia con un horario publicado no indica cuántos minutos perderás. El fin de las obras previsto no confirma la reapertura.

En **Avisos**, elige un viaje y una hora de prueba. Simula un cambio de tiempo, un cierre o un aviso de la zona. Comprueba si la regla enviaría el mensaje, lo aplazaría o lo descartaría. La simulación no envía mensajes. Si una cámara favorita deja de funcionar, revisa la vista elegida antes de cambiar de ubicación.

¿Usas **The 511** en Utah? Ambas integraciones muestran incidentes, cámaras, condiciones actuales y estaciones meteorológicas. UDOT Utah añade alertas públicas, paneles de mensajes, quitanieves, pronósticos, pasos de montaña y áreas de descanso. Si comparas ambas, evita que dos automatizaciones te avisen del mismo cierre. [Comparación y fuentes en inglés](utah-comparison.md)

## Instalar UDOT Utah

Necesitas Home Assistant **2026.12.3 o posterior**, una cuenta de administrador y una clave personal de UDOT Traffic. Si ya tienes una instalación anterior, haz una copia de seguridad antes de actualizar.

1. Inicia sesión en UDOT Traffic o [crea una cuenta de My Traffic](https://www.udottraffic.utah.gov/my511/register).
2. Abre el [portal para desarrolladores de UDOT](https://www.udottraffic.utah.gov/developers/doc) y solicita una clave en **Developer API Key**. Si te piden una justificación, puedes usar este ejemplo en inglés si describe tu caso.

   > I would like to see alerts on my own dashboard. This key would exclusively be used for personal, non-commercial functions.

3. Abre la [ficha de UDOT Utah en Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Foobucket&repository=UDOT-Home-Assistant-Integration&category=integration) desde Home Assistant. Instala la integración y reinicia si se te indica.
4. Si no aparece la ficha, agrega el repositorio `Foobucket/UDOT-Home-Assistant-Integration` desde Marketplace. También puedes descargar la [versión publicada](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/releases) y copiar la carpeta completa `custom_components/udot_utah` al directorio `custom_components` de tu configuración. Reinicia Home Assistant tras la instalación manual.

> [!IMPORTANT]
> Guarda la clave en privado. No la incluyas en capturas de pantalla, automatizaciones compartidas ni informes de errores. Puedes reutilizar la misma conexión para varios viajes.

Si usas **HACS**, busca **UDOT Utah** en **Integraciones**, comprueba la versión, descárgala y reinicia. Usa un solo instalador para gestionar la integración. Si optas por la instalación manual en Home Assistant OS, comprueba que exista `/config/custom_components/udot_utah/manifest.json` y que la carpeta `www` esté junto al archivo. Evita copiar la carpeta principal del repositorio dentro de `custom_components`.

## Crear tu primer viaje

1. Abre **Ajustes → Dispositivos y servicios → Añadir integración** y busca **UDOT Utah**. Si ya tienes abierto el formulario, continúa con el siguiente paso.
2. Introduce tu clave y un nombre breve, por ejemplo, **I-15 cerca de casa**. Para reutilizar una conexión, deja la clave en blanco y elige **Usar la clave de otro viaje**.
3. Elige **Cerca de casa** y **Radio alrededor de un punto**. Para el ejemplo de seis millas, elige **Sistema de EE. UU.**. Así verás las distancias en millas, la temperatura en °F y la velocidad en mph.
4. Coloca el marcador y escribe `6` en **Radio (mi)** para buscar hasta seis millas a la redonda. Para ver todas las carreteras, deja vacío el filtro y elige **Todos los sentidos**.
5. Activa **Incidentes de tráfico** y las demás fuentes que te interesen. Mantén habilitado **Usar el panel y la tarjeta de UDOT Utah** si quieres consultar viajes y configurar avisos en la barra lateral. Guarda y actualiza el navegador.

Si solicitas una vista previa, los puntos suspensivos indican que todavía faltan datos. La primera actualización completa empieza después de guardar. En la barra lateral, abre **UDOT Utah → Primeros pasos**. Compara una carretera conocida con el [mapa de UDOT Traffic](https://www.udottraffic.utah.gov/map) y revisa la fecha de cada informe.

**Usar las de Home Assistant** es la opción predeterminada en los viajes nuevos. Sigue los cambios de unidades del hogar y, si no están disponibles, usa las de EE. UU. Puedes elegir **Sistema métrico** en un viaje concreto. Al cambiar de sistema se conserva el área de búsqueda. Por ejemplo, 32 °F equivalen a 0 °C. Las preferencias de cada sensor tienen prioridad en ese sensor. Los textos de UDOT y los postes de milla conservan su formato original.

## Consultar informes

Abre **UDOT Utah → Resumen** para revisar tu viaje. Antes de interpretar el número de incidentes, comprueba estas entidades en el dispositivo correspondiente.

| Entidad | Cómo interpretarla |
| --- | --- |
| **Fuente disponible** | Si está desactivada, revisa los atributos para ver el error. |
| **Última actualización correcta** | Muestra cuándo se recibió el último resultado completo. |
| **Incidentes coincidentes** | Suma todos los incidentes que cumplen tus filtros, aunque solo algunos tengan entidad propia. Cero es un resultado válido si la fuente está disponible. |
| **Cierre total reportado** | Indica que UDOT publicó un cierre total. Consulta las fechas y el horario antes de salir. |

En **Ajustes → Herramientas → Acciones**, selecciona una acción de UDOT Utah y el viaje que quieras consultar. Para obtener un resumen hablado en español, selecciona **Español** en el campo de idioma. Los textos de UDOT pueden seguir apareciendo en inglés.

| Acción | Para qué sirve |
| --- | --- |
| **Obtener resumen del viaje** · `udot_utah.get_trip_summary` | Consulta los cierres y las condiciones invernales. Compara hasta tres horas de salida para un mismo trayecto. |
| **Comparar viajes** · `udot_utah.compare_trips` | Compara de dos a cuatro viajes con las mismas horas de salida. |
| **Obtener pronóstico de carretera** · `udot_utah.get_forecast` | Consulta el pronóstico por tramo y período. |
| **Obtener resumen de tráfico** · `udot_utah.get_briefing` | Revisa los totales y los informes de las fuentes elegidas. |
| **Obtener informe de tráfico** · `udot_utah.get_report` | Busca un informe concreto por fuente e identificador. Conserva los ceros iniciales. |
| **Obtener informes viales en GeoJSON** · `udot_utah.get_geojson` | Obtén puntos, tramos y desvíos para un mapa. |

Para comparar un trayecto de 35 minutos ahora y dentro de 20 minutos, usa `duration_minutes: 35` y `offsets: [0, 20]`. Si comparas varios viajes, elige de dos a cuatro con los selectores `trip_1` a `trip_4` o usa `config_entry_ids` en YAML. Usa un solo método por consulta. Si `plan.status` no es `complete`, se desconoce el número de cierres. [Cómo interpretar los intervalos](es-viajes.md#comparar-rutas)

Consulta la [guía de viajes](es-viajes.md) para preparar una ruta de invierno o instalar una tarjeta. En [ejemplos de automatización](es-avisos.md#automatizaciones) encontrarás una comparación de rutas lista para adaptar. El [inventario de entidades](reference.md) incluye los nombres en inglés y español.

## Recibir avisos

Los perfiles nuevos empiezan desactivados. Al actualizar desde la versión 2.0 o 2.1 se conserva el estado de las reglas existentes. Cada administrador gestiona sus propios perfiles.

1. Abre **UDOT Utah → Notificaciones**. En **Crear desde plantilla**, elige **Solo cierres** o **Viaje entre semana**.
2. Elige un nombre, el viaje y el destino. Selecciona **Español** y **Privado** para que la pantalla bloqueada no muestre la carretera ni el lugar. Los avisos persistentes de Home Assistant siempre usan texto privado porque otros usuarios pueden verlos.
3. Revisa los días y el horario. El período de silencio predeterminado va de las 10 de la noche a las 6 de la mañana. Elige **Retener** para volver a comprobar los informes al finalizar el silencio u **Omitir** para descartarlos.
4. Usa **Vista previa** para ver un ejemplo sin enviarlo. **Enviar prueba** sí envía un aviso ficticio al destino que confirmes, incluso durante el período de silencio.
5. Marca **Activar esta regla**, selecciona **Guardar perfil** y confirma el destino. El primer informe sirve de referencia. Los avisos comenzarán con los cambios siguientes.

En **Decisiones recientes**, puedes posponer un incidente durante 30 minutos o confirmarlo para silenciarlo durante 24 horas. **Silenciar** pausa el perfil completo durante 24 horas. **Reanudar** cancela la pausa. Crea otro perfil si alguien de tu hogar prefiere un horario o un idioma distinto.

> [!NOTE]
> El fin de un horario publicado o la desaparición de un aviso no confirma que la carretera haya reabierto. Revisa el [mapa de UDOT Traffic](https://www.udottraffic.utah.gov/map) antes del viaje.

Para configurar dos teléfonos, un recordatorio antes de salir o un resumen semanal, sigue la [guía de avisos](es-avisos.md).

## Actualizar o restaurar

1. En **Ajustes → Sistema → Copias de seguridad**, crea una copia completa. Confirma la fecha y el contenido. Guarda una copia fuera del equipo y la clave de recuperación por separado. Anota el nombre de un viaje, un ID de entidad y sus unidades.
2. Instala la actualización desde **Ajustes → Actualizaciones** o desde el gestor con el que instalaste la integración. En una instalación manual, reemplaza la carpeta `udot_utah` completa. Reinicia y vuelve a cargar el navegador. Mantén las entradas existentes para conservar los ID, nombres y personalizaciones.
3. Comprueba el viaje, la entidad y una automatización. Si vienes de la versión 1.4, activa **Resúmenes de viaje** en los viajes que necesiten las entidades adicionales. Si vienes de la versión 2.0, comprueba los destinatarios de los avisos. Los recordatorios de salida, las condiciones de presencia y la recuperación de avisos requieren configuración.
4. Si vienes de la versión 2.1, actualiza las pestañas abiertas, comprueba las vistas de cámara fijadas y prueba la [comparación de salidas](es-viajes.md#comparar-rutas). Simula un aviso antes de cambiar las reglas de envío.
5. Revisa los paneles y automatizaciones que copiaste a mano. Reimportar un plano puede sustituir tus cambios. Guarda tus modificaciones antes de hacerlo.

**Si necesitas volver a una versión anterior**, guarda primero los cambios posteriores a la copia. Restaura la configuración y la integración juntas desde **Copias de seguridad**. Las versiones 2.0 y 2.1 pueden no reconocer los campos nuevos de los perfiles. La restauración puede deshacer otros cambios del hogar. Verifica las claves y los destinos y asegúrate de que solo una instalación envíe avisos.

Para desinstalar la integración, revisa antes las automatizaciones, tarjetas y perfiles que dependen de ella. Elimina las entradas de UDOT Utah en **Ajustes → Dispositivos y servicios** y desinstala la integración desde el mismo gestor que usaste para instalarla. Si la instalaste manualmente, elimina solo `custom_components/udot_utah` y reinicia.

## Resolver problemas

| Síntoma | Primera comprobación | Si persiste |
| --- | --- | --- |
| Falta la versión nueva | Comprueba la versión de Home Assistant y el instalador. | El catálogo puede tardar en actualizarse. Compara la versión ofrecida con la [última publicación estable](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/releases/latest). |
| No carga ningún viaje | Abre **Ajustes → Sistema → Reparaciones**. | Si se rechazó la clave, vuelve a autenticar la conexión. Si falta una zona, restáurala o cambia a coordenadas fijas. |
| Una fuente indica **Sin datos** | Mira el error de **Fuente disponible** y la hora de **Última actualización correcta**. | Espera el siguiente intento. Las demás fuentes pueden seguir funcionando. Comprueba posibles pausas en el diagnóstico. |
| Hay cero incidentes | Verifica primero que la fuente esté disponible. | En **Rutas**, amplía el margen y retira temporalmente los filtros. Pulsa **Revisar cambios** antes de guardar. |
| Falta la tarjeta o el panel | Habilita el panel y la tarjeta en un viaje cargado y recarga el navegador. | El panel lateral requiere permisos de administrador. En una tarjeta compartida revisa las entidades visibles para esa cuenta. |
| No hay imagen o historial | Comprueba el estado de la cámara o el sensor de incidentes. | Revisa los [controles de la galería y el historial](es-viajes.md#tarjetas-y-cámaras). |
| No llegó un aviso | Abre **Decisiones recientes**. | Sigue las [comprobaciones de entrega](es-avisos.md#si-falta-un-aviso). |

UDOT permite diez solicitudes de metadatos por minuto. Los viajes con la misma clave comparten las descargas. Home Assistant reparte los turnos entre las conexiones. Los informes de ruta que ya deben actualizarse pueden tener prioridad antes de salir. Solicitar otra actualización en menos de 30 segundos reutiliza el resultado reciente. Otras aplicaciones que usen la clave también consumen la cuota.

Para investigar retrasos, descarga el diagnóstico de la entrada. `provider_pause_remaining_s` indica cuánto queda de una pausa de UDOT y `waiting_requests` indica cuántas solicitudes están en cola. En `gateway.sources`, `http_starts` cuenta solicitudes y `cache_hits` cuenta resultados reutilizados. `last_body_bytes` y `last_download_ms` describen la última respuesta recibida. Una descarga rápida puede contener observaciones antiguas.

## Privacidad

- Usa un nombre neutro para cada viaje. Una ruta, una hora de salida o una foto pueden revelar tu rutina. Comprueba el panel con la cuenta que lo va a usar. Respeta las condiciones de tu clave y consulta a UDOT antes de redistribuir datos o imágenes.
- Las copias de seguridad pueden incluir claves, rutas y perfiles. Trata los archivos exportados, las trazas, el historial y las notificaciones como datos privados. Los eventos de automatización pueden incluir nombres de carreteras e identificadores.
- Antes de [informar de un problema](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/issues), revisa los archivos adjuntos y elimina los datos personales. Indica las versiones de Home Assistant y UDOT Utah, la fuente y el síntoma. Si publicaste tu clave por error, solicita otra y actualiza la conexión. Para comunicar una vulnerabilidad en privado, sigue la [política de seguridad](../SECURITY.md).
