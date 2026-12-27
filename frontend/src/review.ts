// Copyright 2026 - Foobucket

/** Display reasons from the server's matcher without implementing a second matcher. */
import { button, el, fold, grid, localTime, note, section } from "./shared.js";
import type { Hass, Lang, Options } from "./shared.js";

export type Preview = {
  entities: number;
  previous_entities: number;
  large_selection: boolean;
  feeds: Record<
    string,
    {
      available: boolean;
      matching: number | null;
      selected: number | null;
      excluded: number | null;
      entities: number | null;
      last_success?: string;
      reasons?: Record<string, number>;
      samples: { id: string; title: string; reasons?: string[] }[];
      favorites?: { id: string; view?: string; reason: string }[];
    }
  >;
};
export function viewReason(t: Lang, code: string) {
  if (code === "disabled_view") return t("View disabled", "Vista desactivada");
  if (code === "unsupported_view") return t("Unsupported image source", "Origen de imagen no admitido");
  return t("View no longer listed", "La vista ya no figura en la lista");
}
export function matchLabels(t: Lang) {
  const rules: Record<string, string> = {
    road: t("Road", "Vía"),
    missing_road: t("Road not reported", "Vía sin indicar"),
    direction: t("Direction", "Sentido"),
    missing_direction: t("Direction unknown", "Sentido desconocido"),
    missing_location: t("Location unknown", "Ubicación desconocida"),
    statewide: t("Statewide", "Todo Utah"),
    radius: t("Radius", "Radio"),
    corridor: t("Corridor", "Corredor"),
    override: t("Feed override", "Ajuste propio de la fuente"),
    full_closure: t("Full closure", "Cierre total"),
    event_type: t("Event type", "Tipo de incidente"),
    severity: t("Severity", "Gravedad"),
    region: t("Region", "Región"),
    mileposts: t("Mileposts", "Postes de milla"),
    favorite: t("Favorite", "Favorito"),
  };
  const excluded: Record<string, string> = {
    ...rules,
    radius: t("Outside radius", "Fuera del radio"),
    corridor: t("Outside corridor", "Fuera del corredor"),
    limit: t("Matched, over record limit", "Coincide pero supera el límite"),
    reserved: t("Matched, slot reserved for a favorite", "Coincide pero la plaza está reservada"),
    missing_record: t("Record no longer listed", "El registro ya no figura en la lista"),
  };
  return { rules, excluded };
}
export function reviewChanges(
  h: Hass,
  t: Lang,
  names: Record<string, string>,
  saved: Options,
  draft: Options,
  report: Preview,
  find: (source: string, id: string) => void,
) {
  const { rules, excluded } = matchLabels(t);
  const details = Object.entries(report.feeds).map(([k, f]) => {
    const tile = el("div", "tile", el("strong", "", names[k]));
    if (!f.available) {
      tile.append(
        note(
          t(
            "Pending or unavailable. Check Feed health after the next complete download.",
            "Pendiente o no disponible. Consulta el estado de las fuentes tras la próxima descarga completa.",
          ),
        ),
      );
      return tile;
    }
    tile.append(
      t("Matches · ", "Coincidencias · ") +
        f.matching +
        t(" · Selected · ", " · Seleccionados · ") +
        f.selected,
      note(
        t("Excluded · ", "Excluidos · ") +
          (f.excluded ?? "—") +
          t(" · Entities · ", " · Entidades · ") +
          f.entities,
      ),
      note(localTime(h, f.last_success)),
    );
    if (f.matching === 0)
      tile.append(
        note(
          f.excluded
            ? t(
                "All reports filtered out. Review coverage and filters.",
                "Los filtros excluyen todos los informes. Revisa el área y los filtros.",
              )
            : t("Complete feed with no reports.", "Fuente completa sin informes."),
        ),
      );
    const reasons = Object.entries(f.reasons ?? {});
    if (reasons.length)
      tile.append(
        fold(
          t("Why reports are missing", "Por qué faltan informes"),
          note(
            t(
              "First exclusion per report. Matching reports beyond the available slots still count toward totals.",
              "Primer motivo por informe. Las coincidencias sin plaza siguen contando en los totales.",
            ),
          ),
          ...reasons.map(([key, count]) => note((excluded[key] ?? key) + " · " + count)),
        ),
      );
    if (f.samples.length)
      tile.append(
        fold(
          t("Why these reports match", "Por qué coinciden estos informes"),
          ...f.samples.map((sample) =>
            el(
              "div",
              "item",
              sample.title,
              note((sample.reasons ?? []).map((key) => rules[key] ?? key).join(" · ")),
            ),
          ),
        ),
      );
    for (const pin of f.favorites ?? []) {
      tile.append(
        el(
          "div",
          "item",
          [pin.id, pin.view, excluded[pin.reason] ?? viewReason(t, pin.reason)].filter(Boolean).join(" · "),
          note(
            t(
              "Still reserved. Choose a replacement or keep the pin for later.",
              "Plaza reservada. Elige otra vista o conserva este favorito.",
            ),
          ),
          button(t("Review favorite ", "Revisar favorito ") + pin.id, () => find(k, pin.id)),
        ),
      );
    }
    return tile;
  });
  const delta = section(
    t("Preview", "Vista previa"),
    note(
      String(report.entities) +
        (report.entities === 1
          ? t(" estimated entity", " entidad estimada")
          : t(" estimated entities", " entidades estimadas")),
    ),
  );
  if (Number.isFinite(report.previous_entities)) {
    delta.append(note(t("Previously estimated · ", "Estimación anterior · ") + report.previous_entities));
  }
  const added = draft.sources.filter((k) => !saved.sources.includes(k));
  if (added.length)
    delta.append(
      note(t("Feeds being added · ", "Fuentes añadidas · ") + added.map((k) => names[k]).join(", ")),
    );
  const changed = (label: string, a: unknown, b: unknown) => {
    if (JSON.stringify(a) !== JSON.stringify(b)) delta.append(note(label));
  };
  const area = (s: Options) => [
    s.mode,
    s.zone,
    s.latitude,
    s.longitude,
    s.radius_mi,
    s.radius_km,
    s.corridor,
    s.buffer_km,
    s.buffer_mi,
  ];
  changed(
    t(
      "Trip coverage changed. Check the area or line above.",
      "El área del viaje cambió. Revisa el área o la línea.",
    ),
    area(saved),
    area(draft),
  );
  const units: Record<string, string> = {
    imperial: t("US customary", "Uso estadounidense"),
    metric: t("Metric", "Métrico"),
    system: "Home Assistant",
  };
  const unit = (s: Options) => units[s.unit_system ?? "imperial"] ?? "Home Assistant";
  changed(t("Units · ", "Unidades · ") + unit(saved) + " → " + unit(draft), unit(saved), unit(draft));
  for (const key of draft.sources) {
    const from = saved.feed_options?.[key],
      to = draft.feed_options?.[key];
    changed(names[key] + t(" · Favorites changed", " · Favoritos modificados"), from?.pins, to?.pins);
    changed(
      names[key] + t(" · Individual coverage or filters changed", " · Área o filtros propios modificados"),
      from,
      to,
    );
  }
  if (report.large_selection)
    delta.append(
      note(
        t(
          "Large selection. Consider a lower record limit.",
          "Selección grande. Considera reducir el límite de registros.",
        ),
      ),
    );
  delta.append(grid(...details));
  return delta;
}
