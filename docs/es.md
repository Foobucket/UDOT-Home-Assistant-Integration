<!-- Copyright 2026 - Foobucket -->

# UDOT Utah en español

[Inicio](../README.md) · **Guía rápida** · [Instalación en inglés](installation.md) · [Notificaciones en inglés](notifications.md)

> [!NOTE]
> **¿Ya usas UDOT Utah?** Antes de actualizar a la versión 2.0.0, haz una copia de seguridad completa de Home Assistant. Conserva tus viajes y los identificadores de tus entidades. [Cómo actualizar y restaurar una copia de seguridad](upgrading.md)

Consulta los incidentes, cierres y condiciones de las carreteras de Utah desde Home Assistant. Cada **viaje** representa una zona o una ruta que te interesa. Puedes configurar uno para los alrededores de tu casa y otro para el trayecto al trabajo.

[Instalar](#instalar-udot-utah) · [Primer viaje](#crear-tu-primer-viaje) · [Consultar informes](#consultar-informes) · [Recibir avisos](#recibir-avisos)

## Instalar UDOT Utah

Necesitas Home Assistant **2026.12.3 o posterior**, una cuenta de administrador y una clave personal de UDOT Traffic. Si ya tienes una instalación anterior, haz una copia de seguridad antes de actualizar.

1. Inicia sesión en UDOT Traffic o [crea una cuenta de My Traffic](https://www.udottraffic.utah.gov/my511/register).
2. Abre el [portal para desarrolladores de UDOT](https://www.udottraffic.utah.gov/developers/doc) y solicita una clave en **Developer API Key**. Si te piden una justificación, puedes usar este ejemplo en inglés si describe tu caso.

   > I would like to see alerts on my own dashboard. This key would exclusively be used for personal, non-commercial functions.

3. Abre la [ficha de UDOT Utah en Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Foobucket&repository=UDOT-Home-Assistant-Integration&category=integration) desde Home Assistant. Instala la integración y reinicia si se te indica.
4. Si no aparece la ficha, agrega el repositorio `Foobucket/UDOT-Home-Assistant-Integration` desde Marketplace. También puedes descargar la [versión publicada](https://github.com/Foobucket/UDOT-Home-Assistant-Integration/releases) y copiar la carpeta completa `custom_components/udot_utah` al directorio `custom_components` de tu configuración. Reinicia Home Assistant tras la instalación manual.

> [!IMPORTANT]
> Guarda la clave en privado. No la incluyas en capturas de pantalla, automatizaciones compartidas ni informes de errores. Puedes reutilizar la misma conexión para varios viajes.

## Crear tu primer viaje

1. Abre **Ajustes → Dispositivos y servicios → Añadir integración** y busca **UDOT Utah**. Si ya tienes abierto el formulario, continúa con el siguiente paso.
2. Introduce tu clave y un nombre breve, por ejemplo, **I-15 cerca de casa**. Para reutilizar una conexión, deja la clave en blanco y elige **Usar la clave de otro viaje**.
3. Elige **Cerca de casa** y **Radio alrededor de un punto**. Conserva las unidades de Home Assistant o elige **Sistema de EE. UU.** para trabajar con millas, °F y mph.
4. Coloca el marcador y escribe `6` en **Radio (mi)** para buscar hasta seis millas a la redonda. Para ver todas las carreteras, deja vacío el filtro y elige **Todos los sentidos**.
5. Activa **Incidentes de tráfico** y las demás fuentes que te interesen. Mantén habilitado **Usar el panel y la tarjeta de UDOT Utah** si quieres consultar viajes y configurar avisos en la barra lateral. Guarda y actualiza el navegador.

Si solicitas una vista previa, los puntos suspensivos indican que todavía faltan datos. La primera actualización completa empieza después de guardar.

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
| **Obtener resumen del viaje** · `udot_utah.get_trip_summary` | Revisa los cierres y las condiciones invernales para una hora de salida. |
| **Comparar viajes** · `udot_utah.compare_trips` | Consulta entre dos y cuatro viajes para la misma hora. |
| **Obtener pronóstico de carretera** · `udot_utah.get_forecast` | Consulta el pronóstico por tramo y período. |
| **Obtener resumen de tráfico** · `udot_utah.get_briefing` | Revisa los totales y los informes de las fuentes elegidas. |
| **Obtener informe de tráfico** · `udot_utah.get_report` | Busca un informe concreto por fuente e identificador. Conserva los ceros iniciales. |
| **Obtener informes viales en GeoJSON** · `udot_utah.get_geojson` | Obtén puntos, tramos y desvíos para un mapa. |

## Recibir avisos

Los avisos personales están desactivados al instalar o actualizar. Solo un administrador puede crear y gestionar sus perfiles.

1. Abre **UDOT Utah → Notificaciones**. En **Crear desde plantilla**, elige **Solo cierres** o **Viaje entre semana**.
2. Elige un nombre, el viaje y el destino. Selecciona **Español** y **Privado** para que la pantalla bloqueada no muestre la carretera ni el lugar. Los avisos persistentes de Home Assistant siempre usan texto privado porque otros usuarios pueden verlos.
3. Revisa los días y el horario. El período de silencio predeterminado va de las 10 de la noche a las 6 de la mañana. Elige **Retener** para volver a comprobar los informes al finalizar el silencio u **Omitir** para descartarlos.
4. Usa **Vista previa** para ver un ejemplo sin enviarlo. **Enviar prueba** sí envía un aviso ficticio al destino que confirmes, incluso durante el período de silencio.
5. Marca **Activar esta regla**, selecciona **Guardar perfil** y confirma el destino. El primer informe sirve de referencia. Los avisos comenzarán con los cambios siguientes.

En **Decisiones recientes**, puedes posponer un incidente durante 30 minutos o confirmarlo para silenciarlo durante 24 horas. **Silenciar** pausa el perfil completo durante 24 horas. **Reanudar** cancela la pausa. Crea otro perfil si alguien de tu hogar prefiere un horario o un idioma distinto.

> [!NOTE]
> El fin de un horario publicado o la desaparición de un aviso no confirma que la carretera haya reabierto. Revisa el [mapa de UDOT Traffic](https://www.udottraffic.utah.gov/map) antes del viaje.
