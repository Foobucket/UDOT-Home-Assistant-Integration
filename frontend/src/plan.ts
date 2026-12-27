// Copyright 2026 - Foobucket

/** The server counts reports and merges intervals. The panel only presents those results. */
import { button, el, field, fold, grid, label, localTime, note, row, section } from "./shared.js";
import type { Hass, Lang, Scope } from "./shared.js";

export type Watch = { scope: string; departure: string; duration: number };
export type PostedLimit = { field: string; value: number; unit: string };
export type Identity = {
  id: string;
  roadway: string | null;
  direction: string | null;
  location: string;
  updated_at: string | null;
};
type Hit = Identity & {
  start: string;
  end: string;
  interval_count: number;
  overlap_seconds: number;
  lanes_affected: string | null;
  restriction: string | null;
  trips: string[] | null;
};
type Choice = {
  departure: string;
  end: string;
  overlaps: number | null;
  unknown_flags: number | null;
  unknown_timing: number | null;
  next_boundary: string | null;
  boundary_type: "start" | "end" | null;
  omitted_details: number;
  records: Hit[];
};
export interface Plan {
  revision: string;
  duration_minutes: number;
  status: string;
  last_success: string | null;
  different_filters: boolean;
  different_snapshots: boolean;
  route_order: boolean;
  unknown_directions: number | null;
  choices: Choice[];
  evidence: Record<
    string,
    {
      records: (Identity & { details: string[]; adverse: boolean; limits?: PostedLimit[] })[];
      omitted_details: number;
    }
  >;
}

export function plannerInputs(t: Lang, scope: Scope) {
  const duration = field("", () => {}, "number");
  duration.min = "0";
  duration.max = "720";
  duration.step = "1";
  duration.placeholder = String(scope.options.duration_minutes ?? 0);
  const later = [15, 30].map((minutes) => {
    const input = field(minutes, () => {}, "number");
    input.min = "1";
    input.max = "720";
    input.step = "1";
    return input;
  });
  const controls = grid(
    label(t("Drive minutes for this comparison", "Minutos de viaje para esta comparación"), duration),
    label(t("Second departure (+ min)", "Segunda salida (+ min)"), later[0]),
    label(t("Third departure (+ min)", "Tercera salida (+ min)"), later[1]),
  );
  const read = () => {
    const offsets = [0, ...later.filter((input) => input.value).map((input) => input.valueAsNumber)];
    if (
      [duration, ...later].some((input) => !input.validity.valid) ||
      new Set(offsets).size !== offsets.length
    )
      return;
    return { offsets, ...(duration.value ? { duration_minutes: duration.valueAsNumber } : {}) };
  };
  return { controls, read };
}

export const reportName = (r: Identity) =>
  [r.roadway, r.direction, r.location].filter(Boolean).join(" · ") || r.id;

/** Keep a bounded marker for the first departure of each visible trip, in this pane only.
 * Never report a disappearance if coverage is interrupted or results have been capped. */
type Marker = { expiry: number; revision: string; duration: number; records: Hit[] };
const changedFields = [
  "start",
  "end",
  "direction",
  "roadway",
  "location",
  "lanes_affected",
  "restriction",
  "updated_at",
] as const;
export class Baselines {
  private marks = new Map<string, Marker>();
  private timer?: number;
  private scheduled = new Map<string, () => void>();
  private expire() {
    window.clearTimeout(this.timer);
    for (const [id, marker] of this.marks)
      if (marker.expiry <= Date.now()) {
        this.marks.delete(id);
        this.scheduled.get(id)?.();
      }
    if (this.marks.size)
      this.timer = window.setTimeout(
        () => this.expire(),
        Math.max(1, Math.min(...[...this.marks.values()].map((v) => v.expiry)) - Date.now()),
      );
  }
  clear() {
    window.clearTimeout(this.timer);
    this.marks.clear();
    this.scheduled.clear();
  }
  retain(ids: string[]) {
    for (const key of this.marks.keys()) if (!ids.includes(key)) this.marks.delete(key);
    this.scheduled.clear();
  }
  view(id: string, plan: Plan, t: Lang) {
    const host = el("div"),
      current = plan.choices[0];
    const valid = plan.status === "complete" && !current.omitted_details;
    const render = () => {
      host.replaceChildren();
      const prior = this.marks.get(id);
      if (
        !valid ||
        (prior && (plan.revision !== prior.revision || plan.duration_minutes !== prior.duration))
      ) {
        this.marks.delete(id);
        if (prior)
          host.append(
            note(
              t(
                "Comparison marker reset. Check coverage, settings and omitted reports.",
                "Se borró la referencia. Revisa la cobertura, los ajustes y las omisiones.",
              ),
            ),
          );
        if (!valid) return;
      } else if (prior) {
        const changes = fold(t("Changes since marking", "Cambios desde la referencia"));
        const before = new Map(prior.records.map((v) => [v.id, v]));
        const after = new Set(current.records.map((v) => v.id));
        for (const r of current.records) {
          const old = before.get(r.id);
          if (!old) changes.append(note(t("New overlap · ", "Nueva coincidencia · ") + reportName(r)));
          else if (changedFields.some((field) => r[field] !== old[field]))
            changes.append(note(t("Amended · ", "Modificado · ") + reportName(r)));
        }
        for (const r of prior.records)
          if (!after.has(r.id))
            changes.append(
              note(
                (Date.parse(r.end) <= Date.parse(current.departure)
                  ? t("Posted window elapsed · ", "Período publicado finalizado · ")
                  : t("No longer overlaps · ", "Ya no coincide · ")) + reportName(r),
              ),
            );
        if (changes.childElementCount === 1)
          changes.append(note(t("No changes in these reports.", "Sin cambios en estos informes.")));
        changes.append(
          note(
            t(
              "A missing report does not confirm reopening.",
              "La ausencia de un informe no confirma la reapertura.",
            ),
          ),
        );
        host.append(changes);
      }
      const keep = this.marks.has(id);
      const toggle = button(
        keep
          ? t("Clear marker", "Borrar referencia")
          : t("Mark first departure for 15 min", "Marcar primera salida durante 15 min"),
        () => {
          if (keep) this.marks.delete(id);
          else
            this.marks.set(id, {
              expiry: Date.now() + 900000,
              revision: plan.revision,
              duration: plan.duration_minutes,
              records: current.records,
            });
          this.expire();
          render();
          host.querySelector("button")?.focus();
        },
      );
      host.append(toggle);
    };
    this.scheduled.set(id, render);
    render();
    return host;
  }
}

export function departureResults(
  h: Hass,
  t: Lang,
  id: string,
  plan: Plan,
  generatedAt: string,
  all: Scope[],
  tripCount: number,
  marks: Baselines,
  inspect: (iso: string) => void,
  settings: (id: string) => void,
  watch: (options: Watch) => void,
) {
  const time = (raw: string | null) => localTime(h, raw);
  const host = section(t("Scheduled closures", "Cierres programados"));
  const complete = plan.status === "complete";
  const statuses: Record<string, string> = {
    unavailable: t(
      "Closure information unavailable. Check Feed health.",
      "No hay información sobre cierres. Revisa el estado de las fuentes.",
    ),
    incomplete: t(
      "Incomplete closure information. Wait for a complete download.",
      "Información de cierres incompleta. Espera una descarga completa.",
    ),
    disabled: t(
      "Traffic events disabled. Enable this feed in Routes.",
      "Incidentes desactivados. Activa la fuente en Rutas.",
    ),
  };
  if (!complete) host.append(note(statuses[plan.status]));
  if (plan.different_filters)
    host.append(
      note(
        t(
          "Trip filters differ. Check roads, direction and severity before comparing counts.",
          "Los filtros son distintos. Revisa las vías, el sentido y la gravedad antes de comparar.",
        ),
      ),
    );
  if (plan.different_snapshots)
    host.append(
      note(t("Download times differ across trips.", "Los viajes tienen distintas horas de descarga.")),
    );
  if (plan.unknown_directions)
    host.append(
      note(t("Reports without direction · ", "Informes sin sentido indicado · ") + plan.unknown_directions),
    );
  if (plan.different_filters || plan.unknown_directions || !complete)
    host.append(button(t("Review trip settings", "Revisar ajustes del viaje"), () => settings(id)));
  const seconds = (Date.parse(generatedAt) - Date.parse(plan.last_success ?? "")) / 1000;
  let ago = "";
  if (seconds >= 0) {
    const age = new Intl.RelativeTimeFormat(h.language, { style: "short", numeric: "auto" });
    ago =
      " · " +
      (seconds < 60
        ? age.format(-Math.floor(seconds), "second")
        : seconds < 3600
          ? age.format(-Math.floor(seconds / 60), "minute")
          : age.format(-Math.floor(seconds / 3600), "hour"));
  }
  host.append(
    note(
      t("Last complete event download · ", "Última descarga completa de incidentes · ") +
        time(plan.last_success) +
        ago,
    ),
  );
  const cards = el("div", "journey");
  const overlap = (r: Hit) =>
    (r.overlap_seconds / 60).toLocaleString(h.language, { maximumFractionDigits: 2 }) + " min";
  for (const choice of plan.choices) {
    const drive = plan.duration_minutes;
    const body = el(
      "div",
      "trip-choice",
      el("strong", "", time(choice.departure)),
      note(
        drive
          ? t("Through ", "Hasta ") + time(choice.end) + " · " + drive + " min"
          : t("At departure", "Al salir"),
      ),
    );
    if (choice.overlaps == null) body.append(t("Unknown", "Desconocido"));
    else {
      const title =
        (drive
          ? t("Overlapping closures · ", "Cierres coincidentes · ")
          : t("Closures at departure · ", "Cierres al salir · ")) + choice.overlaps;
      if (drive && choice.overlaps && !choice.omitted_details && choice.records.length) {
        const longest = choice.records.reduce((a, b) => (a.overlap_seconds >= b.overlap_seconds ? a : b));
        body.append(
          el(
            "strong",
            "",
            (choice.records.length > 1
              ? t("Longest overlap · ", "Mayor coincidencia · ")
              : t("Time overlapping · ", "Tiempo coincidente · ")) + overlap(longest),
          ),
        );
      }
      const details = fold(title);
      for (const r of choice.records) {
        const names = r.trips?.map((key) => all.find((scope) => scope.entry_id === key)!.title);
        const hit = el(
          "div",
          "item",
          el("strong", "", reportName(r)),
          note(t("Posted interval · ", "Período publicado · ") + time(r.start) + " – " + time(r.end)),
        );
        if (drive)
          hit.append(
            note(
              t("Overlap · ", "Coincidencia · ") +
                overlap(r) +
                (r.interval_count > 1
                  ? t(" across intervals · ", " en varios intervalos · ") + r.interval_count
                  : ""),
            ),
          );
        if (tripCount > 1)
          hit.append(
            note(
              !names
                ? t("Trip overlap unknown", "Coincidencia entre viajes desconocida")
                : (names.length === tripCount
                    ? t("All trips · ", "Todos los viajes · ")
                    : names.length === 1
                      ? t("Only · ", "Solo · ")
                      : t("Some trips · ", "Algunos viajes · ")) + names.join(", "),
            ),
          );
        hit.append(
          note([r.lanes_affected, r.restriction].filter(Boolean).join(" · ")),
          note(t("Reported update · ", "Actualización comunicada · ") + time(r.updated_at)),
        );
        details.append(hit);
      }
      if (choice.omitted_details)
        details.append(
          note(
            t("Additional overlapping reports · ", "Otros informes coincidentes · ") + choice.omitted_details,
          ),
        );
      body.append(
        choice.overlaps ? details : el("strong", "", title),
        note(t("Timing unknown · ", "Horario desconocido · ") + choice.unknown_timing),
        note(t("Closure flag unknown · ", "Cierre sin confirmar · ") + choice.unknown_flags),
      );
      if (drive && Date.parse(choice.departure) > Date.now())
        body.append(
          button(t("Follow this departure", "Seguir esta salida"), () =>
            watch({ scope: id, departure: choice.departure, duration: drive }),
          ),
        );
    }
    cards.append(body);
  }
  host.append(
    cards,
    note(
      t(
        "Overlap measures clock time. It cannot predict a delay or confirm reopening.",
        "La coincidencia indica tiempo de reloj y no calcula la demora. El fin programado no confirma la reapertura.",
      ),
    ),
  );
  const boundary = plan.choices[0].next_boundary;
  if (boundary)
    host.append(
      row(
        button(
          (plan.choices[0].boundary_type === "end"
            ? t("Check posted end · ", "Consultar fin publicado · ")
            : t("Check posted start · ", "Consultar inicio publicado · ")) + time(boundary),
          () => inspect(boundary),
        ),
      ),
    );
  host.append(marks.view(id, plan, t));
  return host;
}
