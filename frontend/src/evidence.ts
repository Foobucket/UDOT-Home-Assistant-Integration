// Copyright 2026 - Foobucket

/** Additional evidence is read from Home Assistant on demand. Never start a provider refresh. */
import {
  button,
  command,
  el,
  feeds,
  field,
  fold,
  grid,
  label,
  localTime,
  note,
  section,
  service,
  status,
  task,
} from "./shared.js";
import type { Hass, Lang } from "./shared.js";
import { reportName } from "./plan.js";
import type { Plan, PostedLimit } from "./plan.js";

interface Health {
  sources: Record<
    string,
    {
      status: string;
      cache_hits: number;
      http_starts: number;
      due_in_s: number | null;
      last_success: string | null;
      age_s: number | null;
    }
  >;
}

export async function health(h: Hass, t: Lang, entry_id: string) {
  const info = await command<Health>(h, "health", { entry_id });
  const states: Record<string, string> = {
    ready: t("Ready", "Lista"),
    pending: t("Waiting for a download", "En espera de descarga"),
    refreshing: t("Downloading", "Descargando"),
    incomplete: t("Incomplete feed", "Fuente incompleta"),
    unavailable: t("Unavailable", "Sin datos"),
    paused: t("Paused by provider", "Pausa del proveedor"),
    rejected: t("Check credentials in Settings", "Verifica tus credenciales en Ajustes"),
  };
  const names = feeds(t);
  const seconds = (value: number | null) =>
    value == null ? "—" : Math.ceil(value).toLocaleString(h.language) + " s";
  return section(
    t("Download status", "Estado de descarga"),
    note(
      t(
        "Times are estimates. Refreshing this page cannot bypass the shared request limit.",
        "Los tiempos son estimaciones. Actualizar esta página no evita el límite de solicitudes compartido.",
      ),
    ),
    grid(
      ...Object.entries(info.sources).map(([key, data]) =>
        el(
          "div",
          "tile",
          el("strong", "", names[key]),
          states[data.status] ?? t("Unknown", "Desconocido"),
          note(
            t("Last complete download · ", "Última descarga completa · ") + localTime(h, data.last_success),
          ),
          note(t("Age · ", "Antigüedad · ") + seconds(data.age_s)),
          note(
            t("Next eligible request in about ", "Próxima solicitud posible en unos ") +
              seconds(data.due_in_s),
          ),
          note(
            t("Cache hits · ", "Reutilizaciones · ") +
              data.cache_hits +
              t(" · Requests · ", " · Solicitudes · ") +
              data.http_starts,
          ),
        ),
      ),
    ),
  );
}

interface Report {
  is_available: boolean;
  found: boolean;
  record: {
    title: string;
    roadway: string;
    direction: string;
    attributes: Record<string, unknown>;
    measurement_units?: Record<string, string>;
    details_omitted?: boolean;
  } | null;
}
export function reportLink(h: Hass, t: Lang, config_entry_id: string, source: string, record_id: string) {
  const host = el("div"),
    out = el("div"),
    msg = status();
  const inspect = task(t, t("View report ", "Ver informe ") + record_id, msg, async () => {
    const response = await service<Report>(h, "get_report", { config_entry_id, source, record_id });
    const item = response.record;
    if (!item) {
      out.replaceChildren(
        note(
          response.is_available
            ? t("No longer matching this trip.", "Ya no coincide con este viaje.")
            : t("Feed unavailable.", "Fuente no disponible."),
        ),
      );
      return;
    }
    const fields: Record<string, string> = {
      surface_temp: t("Pavement", "Pavimento"),
      wind_speed_gust: t("Gust", "Ráfaga"),
      wind_gust: t("Gust", "Ráfaga"),
      visibility: t("Visibility", "Visibilidad"),
      surface_status: t("Surface", "Superficie"),
      precipitation: t("Precipitation", "Precipitación"),
      snowfall_rate: t("Snowfall", "Nevadas"),
      location: t("Location", "Lugar"),
      milepost: t("Milepost", "Milla"),
      road_condition: t("Road", "Carretera"),
    };
    out.replaceChildren(
      el("strong", "", [item.title, item.roadway, item.direction].filter(Boolean).join(" · ")),
    );
    if (item.details_omitted)
      out.append(note(t("Details omitted due to size.", "Detalles omitidos por tamaño.")));
    else
      for (const [key, title] of Object.entries(fields)) {
        const value = item.attributes[key];
        if (typeof value === "string" || typeof value === "number")
          out.append(
            note(
              title + " · " + value.toLocaleString(h.language) + " " + (item.measurement_units?.[key] ?? ""),
            ),
          );
      }
    out.append(
      button(t("Hide report", "Ocultar informe"), () => {
        out.replaceChildren();
        inspect.focus();
      }),
    );
  });
  host.append(inspect, msg, out);
  return host;
}

/** Keep each value in this disclosure only. Do not save a vehicle profile or infer applicability. */
function compareNumbers(h: Hass, t: Lang, limits: PostedLimit[]) {
  const names: Record<string, string> = {
    height: t("Height", "Altura"),
    length: t("Length", "Longitud"),
    width: t("Width", "Ancho"),
    weight: t("Weight", "Peso"),
  };
  const controls = grid();
  for (const { field: key, unit, value } of limits) {
    if (
      !Object.hasOwn(names, key) ||
      !(key === "weight" ? ["t", "short ton"] : ["ft", "m"]).includes(unit) ||
      !Number.isFinite(value) ||
      value <= 0
    )
      continue;
    const result = status();
    const input = field(
      "",
      () => {
        result.textContent = "";
        if (input.validity.badInput || (input.value && input.valueAsNumber <= 0)) {
          result.textContent = t("Enter a positive number.", "Escribe un número positivo.");
        } else if (input.value) {
          result.textContent =
            input.valueAsNumber >= value
              ? t(
                  "Posted value is at or below your entry. Check the original restriction.",
                  "El valor publicado es igual o inferior al tuyo. Comprueba la restricción original.",
                )
              : t(
                  "Posted value is higher. Check the original restriction.",
                  "El valor publicado es mayor. Comprueba la restricción original.",
                );
        }
      },
      "number",
    );
    input.min = "0";
    controls.append(
      el(
        "div",
        "",
        note(
          t("Posted · ", "Publicado · ") +
            value.toLocaleString(h.language, { maximumSignificantDigits: 15 }) +
            " " +
            unit,
        ),
        label(names[key] + " (" + unit + ")", input),
        result,
      ),
    );
  }
  if (!controls.childElementCount) return;
  const form = fold(
    t("Compare posted numbers", "Comparar valores publicados"),
    note(
      t(
        "Use the units shown. This compares numbers only. Verify the direction, units and current restrictions with UDOT. It cannot determine clearance or legal access. Entries clear when the briefing refreshes.",
        "Usa las unidades indicadas. Solo se comparan números. Verifica el sentido, las unidades y las restricciones vigentes con UDOT. No se puede determinar si cabe el vehículo o si se permite el paso. Los valores se borran al actualizar el resumen.",
      ),
    ),
    controls,
  );
  form.dataset.optional = "true";
  return form;
}

export function evidence(h: Hass, t: Lang, plan: Plan, sources: Record<string, { last_success: string }>) {
  const names = feeds(t);
  const list = fold(t("Road reports, signs and outlook", "Estado vial, paneles y pronóstico"));
  if (plan.route_order)
    list.append(
      note(
        t(
          "Approximate travel order. Verify locations near crossings and bends.",
          "Orden de viaje aproximado. Verifica los lugares cerca de cruces y curvas.",
        ),
      ),
    );
  for (const [key, group] of Object.entries(plan.evidence)) {
    const heading =
      key === "forecast"
        ? t("Forecast", "Pronóstico")
        : key === "events"
          ? t("Scheduled and reported restrictions", "Restricciones publicadas y previstas")
          : names[key];
    const feed = fold(
      heading,
      note(t("Downloaded · ", "Descargado · ") + localTime(h, sources[key]?.last_success)),
    );
    const first = group.records.find((r) => r.adverse);
    if (first)
      list.append(
        el(
          "strong",
          "",
          heading +
            " · " +
            (plan.route_order
              ? t("First highlighted report · ", "Primer informe destacado · ")
              : t("Highlighted report · ", "Informe destacado · ")) +
            reportName(first),
        ),
      );
    if (!group.records.length && !group.omitted_details)
      feed.append(note(t("No matching reports.", "No hay informes coincidentes.")));
    for (const record of group.records) {
      const compare = key === "events" && record.limits ? compareNumbers(h, t, record.limits) : undefined;
      const lines = record.details.map((detail, i) =>
        el(
          "p",
          "report-text",
          (key === "messagesigns" ? t("Page ", "Página ") + (i + 1) + " · " : "") + detail,
        ),
      );
      feed.append(
        el(
          "div",
          "item",
          el("strong", "", reportName(record)),
          ...(compare && !record.direction ? [note(t("Direction unknown.", "Sentido desconocido."))] : []),
          note(t("Updated · ", "Actualizado · ") + localTime(h, record.updated_at)),
          ...lines,
          ...(compare ? [compare] : []),
        ),
      );
    }
    if (group.omitted_details)
      feed.append(note(t("Additional reports · ", "Otros informes · ") + group.omitted_details));
    list.append(feed);
  }
  if (!Object.keys(plan.evidence).length)
    list.append(
      note(
        t(
          "No report details are available. Check the sources in Routes and Feed health.",
          "No hay detalles de informes disponibles. Revisa las fuentes en Rutas y Estado de las fuentes.",
        ),
      ),
    );
  return list;
}
