// Copyright 2026 - Foobucket

/** Summarize existing count history locally. Never persist trip or report data. */
import { el, note, section, tripOf } from "./shared.js";
import type { Hass, Lang } from "./shared.js";

type StateChange = { lu: number; s: string };
const HOUR = 3600;

export async function historyView(h: Hass, t: Lang, trip: string) {
  const entity = Object.keys(h.states).find((id) => {
    const a = h.states[id].attributes;
    return a.source === "events" && a.traffic_summary === "matching_records" && tripOf(h, id) === trip;
  });
  if (!entity)
    return note(
      t("Enable the Matching events sensor for this trip.", "Activa el sensor de incidentes coincidentes."),
    );
  const timeZone = h.config.time_zone;
  const now = Math.floor(Date.now() / 60000);
  const minute = new Intl.DateTimeFormat("en-US", { minute: "numeric", timeZone });
  const end = (now - Number(minute.format(now * 60000))) * 60;
  const start = end - 167 * HOUR;
  const view = section(t("Traffic events over seven days", "Incidentes en siete días"));
  const missing = note(
    t(
      "No count history available. Check History and Recorder settings for this entity.",
      "No hay historial de recuentos. Revisa el historial y Recorder para esta entidad.",
    ),
  );
  let history: Record<string, StateChange[]>;
  try {
    history = await h.callWS({
      type: "history/history_during_period",
      start_time: new Date(start * 1000).toISOString(),
      end_time: new Date((end + 1) * 1000).toISOString(),
      entity_ids: [entity],
      include_start_time_state: true,
      no_attributes: true,
      minimal_response: true,
    });
  } catch {
    return missing;
  }
  const changes = history[entity] ?? [];
  const hour = new Intl.DateTimeFormat("en-US", { hourCycle: "h23", hour: "2-digit", timeZone });
  const day = new Intl.DateTimeFormat("en-CA", { timeZone });
  const counts = Array.from({ length: 24 }, () => new Map<string, number>());
  // Recorder writes changes, not regular samples. Carry forward the last state
  // until it changes. Count a repeated local hour on the same date just once.
  const expected = new Set<string>();
  let gaps = 0,
    next = 0,
    current = "";
  for (let at = start; at <= end; at += HOUR) {
    while (next < changes.length && changes[next].lu <= at) current = changes[next++].s;
    const instant = at * 1000;
    expected.add(day.format(instant) + " " + hour.format(instant));
    if (/^\d+$/.test(current)) {
      const samples = counts[Number(hour.format(instant))];
      const date = day.format(instant);
      samples.set(date, Math.max(samples.get(date) ?? 0, Number(current)));
    } else gaps++;
  }
  const rows = counts.map((samples, index) => {
    const values = [...samples.values()];
    const days = values.filter((value) => value > 0).length;
    return {
      label: String(index).padStart(2, "0") + ":00",
      size: samples.size,
      days,
      peak: Math.max(0, ...values),
    };
  });
  const observed = rows.filter((item) => item.size);
  if (!observed.length) return missing;
  const max = Math.max(1, ...observed.map((item) => item.peak));
  const recurring = observed.filter((item) => item.days >= 2);
  view.append(
    note(
      t("Hourly snapshots in ", "Muestras horarias en ") +
        timeZone +
        t(
          ". Each row shows days with reports out of days observed, and the highest count. A long closure can span several days.",
          ". Cada fila muestra días con informes frente a días observados y el máximo. Un cierre puede durar varios días.",
        ),
    ),
    note(
      t("Missing hourly readings · ", "Muestras horarias ausentes · ") +
        gaps +
        t(
          " of 168. Unknown readings are skipped. A repeated local hour counts once at its higher value. Counts reflect your trip filters, which can change.",
          " de 168. Se omiten las lecturas desconocidas. Para una hora repetida se cuenta el mayor valor una vez. Los recuentos dependen de los filtros del viaje, que pueden cambiar.",
        ),
    ),
    ...(expected.size < 168
      ? [note(t("Includes a repeated local hour.", "Incluye una hora local repetida."))]
      : []),
    el(
      "strong",
      "",
      t("Reports on multiple days at ", "Informes en varios días a las ") +
        (recurring.map((item) => item.label).join(", ") || "—"),
    ),
  );
  for (const item of observed) {
    const bar = el("meter");
    bar.max = max;
    bar.value = item.peak;
    bar.setAttribute("aria-hidden", "true");
    view.append(
      el(
        "div",
        "pattern",
        item.label,
        bar,
        item.days + "/" + item.size + t(" days · peak ", " días · máximo ") + item.peak,
      ),
    );
  }
  return view;
}
