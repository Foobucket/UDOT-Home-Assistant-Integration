// Copyright 2026 - Foobucket

/** Administrator workspace. Drafts exist only in memory for the current page. */
import {
  button,
  check,
  choice,
  command,
  el,
  feeds,
  field,
  fold,
  grid,
  label,
  lang,
  message,
  multi,
  note,
  row,
  section,
  service,
  status,
  task,
} from "./shared.js";
import type { Hass, Scope, Lang } from "./shared.js";
import { style } from "./style.js";
import type { Feature } from "./map.js";
interface Trip {
  summary: string;
  generated_at: string;
  evaluated_at: string;
  sources: Record<
    string,
    {
      last_success: string;
      matching_records: number | null;
      status: string;
      full_closures?: {
        records: {
          location: string;
          phase: string;
          roadway: string;
          direction: string;
          start: string;
          end: string;
          lanes_affected: string;
        }[];
        omitted_details: number;
      };
    }
  >;
  winter: Record<
    string,
    {
      value: number | boolean | null;
      unit: string;
      eligible: number;
      excluded: number | null;
      updated_at: string;
    }
  >;
}
interface Forecast {
  is_available: boolean;
  segments: {
    roadway: string;
    updated_at: string;
    periods: { timeframe: string; condition: string; condition_reason: string }[];
    omitted_periods: number;
  }[];
  omitted_segments: number;
}
type LayerData = { features: Feature[]; omitted: number; unavailable_feeds: string[] };

function overview(h: Hass, t: Lang, scope: Scope, all: Scope[], host: HTMLElement) {
  const config_entry_id = scope.entry_id,
    language = h.language.startsWith("es") ? "es" : "en",
    names = feeds(t);
  const time = (s: string) =>
    s ? new Date(s).toLocaleString(h.language, { timeZone: h.config.time_zone }) : "—";
  const winter: Record<string, string> = {
    lowest_surface: t("Lowest pavement", "Mínimo en el pavimento"),
    pavement_freezing: t(
      "Pavement at or below freezing",
      "Pavimento a temperatura de congelación o inferior",
    ),
    highest_pass_gust: t("Highest pass gust", "Ráfaga máxima en puertos"),
    highest_gust: t("Highest gust", "Ráfaga máxima"),
    lowest_visibility: t("Lowest visibility", "Visibilidad mínima"),
    nearest_plow: t("Nearest recent plow", "Quitanieves reciente más cercano"),
    recent_plows: t("Recent plows", "Quitanieves recientes"),
  };
  const phases: Record<string, string> = {
    within_published_window: t("Within published window", "En el período publicado"),
    scheduled: t("Scheduled", "Programado"),
    past_published_window: t("Window elapsed", "Período finalizado"),
    unknown: t("Timing unknown", "Horario desconocido"),
  };
  const card = (title: string, data: Trip) => {
    const counts = grid();
    const health: Record<string, string> = {
      complete: t("Complete", "Completa"),
      incomplete: t("Incomplete", "Incompleta"),
      unavailable: t("Unavailable", "Sin datos"),
    };
    for (const [key, v] of Object.entries(data.sources))
      counts.append(
        el(
          "div",
          "tile",
          el("strong", "", names[key]),
          String(v.matching_records ?? t("Unavailable", "Sin datos")),
          note([health[v.status], time(v.last_success)].filter(Boolean).join(" · ")),
        ),
      );
    const result = section(
      title,
      el("p", "", data.summary),
      note(
        t("Evaluated for ", "Evaluado para ") +
          time(data.evaluated_at) +
          t(" · Fetched summary ", " · Resumen ") +
          time(data.generated_at),
      ),
    );
    const closures = data.sources.events?.full_closures;
    if (closures?.records.length)
      result.append(
        ...closures.records.map((c) =>
          el(
            "div",
            "item",
            el("strong", "", [c.roadway, c.direction, c.location].filter(Boolean).join(" · ")),
            note([phases[c.phase], c.lanes_affected].filter(Boolean).join(" · ")),
            time(c.start) + " – " + time(c.end),
          ),
        ),
        ...(closures.omitted_details
          ? [note(t("Additional closures · ", "Cierres adicionales · ") + closures.omitted_details)]
          : []),
      );
    const details = grid();
    for (const [k, v] of Object.entries(data.winter))
      details.append(
        el(
          "div",
          "tile",
          el("strong", "", winter[k] ?? k),
          v.value == null
            ? "—"
            : typeof v.value === "boolean"
              ? v.value
                ? t("Yes", "Sí")
                : t("No", "No")
              : v.value.toLocaleString(h.language, { maximumFractionDigits: 2 }) + " " + (v.unit ?? ""),
          note(
            v.eligible +
              t(" eligible · ", " válidos · ") +
              (v.excluded ?? "—") +
              t(" excluded", " excluidos"),
          ),
          note(time(v.updated_at)),
        ),
      );
    result.append(
      details,
      fold(
        t("Matching reports and last complete fetch", "Informes coincidentes y última descarga completa"),
        counts,
      ),
    );
    return result;
  };
  const trips = el("div"),
    info = status(),
    out = el("div"),
    departure = field("", () => {}, "datetime-local");
  const choices = Object.fromEntries(
    all.filter((s) => s.entry_id !== config_entry_id).map((s) => [s.entry_id, s.title]),
  );
  let extras: string[] = [];
  const run = async () => {
    if (extras.length > 3) {
      info.textContent = t("Choose up to three other trips.", "Elige hasta tres viajes más.");
      return;
    }
    const when = departure.value ? { departure: new Date(departure.value).toISOString() } : {};
    trips.replaceChildren();
    if (!extras.length) {
      trips.append(
        card(scope.title, await service<Trip>(h, "get_trip_summary", { config_entry_id, language, ...when })),
      );
    } else {
      const compared = await service<{ trips: Record<string, Trip>; shared_events: number | null }>(
        h,
        "compare_trips",
        { config_entry_ids: [config_entry_id, ...extras], language, ...when },
      );
      trips.append(
        note(
          t("Shared incidents · ", "Sucesos comunes · ") +
            (compared.shared_events ?? t("Unknown", "Desconocido")),
        ),
        grid(
          ...Object.entries(compared.trips).map(([id, v]) =>
            card(all.find((s) => s.entry_id === id)!.title, v),
          ),
        ),
      );
    }
  };
  const refresh = task(t, t("Show briefing", "Mostrar resumen"), info, run, "primary");
  const pick = fold(
    t("Departure and comparison", "Salida y comparación"),
    label(t("Departure in device time", "Salida en hora del dispositivo"), departure),
    note(
      t("Compare up to three other trips. Times below use ", "Compara con hasta tres viajes. Horario de ") +
        h.config.time_zone,
    ),
    multi(choices, extras, (v) => {
      extras = v;
    }),
  );
  const forecast = task(t, t("Forecast periods", "Períodos del pronóstico"), info, async () => {
    const f = await service<Forecast>(h, "get_forecast", { config_entry_id });
    out.replaceChildren(
      note(
        f.is_available
          ? t("Periods as published. Additional segments · ", "Períodos publicados. Tramos adicionales · ") +
              f.omitted_segments
          : t("Forecast unavailable", "Pronóstico no disponible"),
      ),
    );
    for (const s of f.segments)
      out.append(
        fold(
          s.roadway || t("Segment", "Tramo"),
          note(time(s.updated_at)),
          ...s.periods.map((p) =>
            el("div", "item", [p.timeframe, p.condition, p.condition_reason].filter(Boolean).join(" · ")),
          ),
          note(t("Additional periods · ", "Períodos adicionales · ") + s.omitted_periods),
        ),
      );
  });
  let trails = false,
    detours = false;
  const map = task(t, t("Show map", "Mostrar mapa"), info, async () => {
    const { reportMap } = await import("./map.js");
    const result = await service<LayerData>(h, "get_geojson", {
      config_entry_id,
      include_plow_trails: trails,
      include_detours: detours,
      limit: 1500,
    });
    out.replaceChildren(
      note(t("Omitted features · ", "Elementos omitidos · ") + result.omitted),
      note(
        result.unavailable_feeds.length
          ? t("Unavailable · ", "Sin datos · ") + result.unavailable_feeds.map((k) => names[k]).join(", ")
          : "",
      ),
      reportMap(result.features, t, names),
    );
  });
  host.replaceChildren(
    pick,
    row(refresh),
    trips,
    row(
      check(t("Include plow trails", "Incluir recorridos de quitanieves"), false, (v) => (trails = v)),
      check(t("Include detours", "Incluir desvíos"), false, (v) => (detours = v)),
    ),
    row(map, ...(scope.options.sources.includes("forecast") ? [forecast] : [])),
    info,
    out,
  );
  refresh.click();
}

class UtahPanel extends HTMLElement {
  private root = this.attachShadow({ mode: "open" });
  private current?: Hass;
  private tab = this.initialTab();
  private initialTab() {
    const search = new URL(location.href).searchParams;
    return search.has("notifications") ? "alerts" : search.has("routes") ? "routes" : "trip";
  }
  private revision = 0;
  narrow = false;
  set hass(h: Hass) {
    const old = this.current;
    this.current = h;
    // State changes in the house must never reset a draft in progress.
    if (
      !old ||
      old.user?.id !== h.user?.id ||
      old.user?.is_admin !== h.user?.is_admin ||
      old.language !== h.language
    )
      void this.load();
  }
  disconnectedCallback() {
    this.revision++;
    this.root.replaceChildren();
  }
  connectedCallback() {
    if (this.current) void this.load();
  }
  private async load(id = "") {
    const h = this.current!,
      t = lang(h.language),
      stamp = ++this.revision,
      host = el("div"),
      msg = status();
    const bar = el(
      "div",
      "bar",
      Object.assign(document.createElement("ha-menu-button"), { hass: h, narrow: this.narrow }),
      "UDOT Utah",
    );
    const main = el(
      "main",
      "main",
      el(
        "div",
        "banner",
        el("small", "", t("Utah • Road reports", "Utah • Informes de tráfico")),
        el("h1", "", t("My trips", "Mis viajes")),
        t(
          "Review reported conditions and plan your alerts.",
          "Consulta las condiciones y configura tus avisos.",
        ),
      ),
    );
    this.root.replaceChildren(
      el("style", "", style + ":host{height:100%;overflow:hidden}"),
      el("div", "wrap", bar, main),
    );
    main.append(msg);
    if (!h.user?.is_admin) {
      msg.textContent = message(t, { code: "unauthorized" });
      return;
    }
    msg.textContent = t("Loading trips…", "Cargando viajes…");
    try {
      const { scopes, version } = await command<{ scopes: Scope[]; version?: string }>(h, "scopes");
      if (stamp !== this.revision) return;
      if (version && version !== "2.0.0-rc.1") {
        msg.textContent = t(
          "UDOT Utah was updated. Refresh the browser before editing.",
          "UDOT Utah se actualizó. Recarga el navegador antes de editar.",
        );
        main.append(button(t("Refresh", "Recargar"), () => location.reload()));
        return;
      }
      const scope = id ? scopes.find((s) => s.entry_id === id) : scopes[0];
      if (id && !scope) {
        msg.textContent = t(
          "Trip still reloading or unavailable. Retry to keep editing this trip.",
          "El viaje sigue cargando o no está disponible. Reintenta para editar este viaje.",
        );
        main.append(
          button(t("Retry", "Reintentar"), () => this.load(id)),
          button(t("All trips", "Todos los viajes"), () => this.load()),
        );
        return;
      }
      if (!scope) {
        msg.textContent = t(
          "Add or load a UDOT Utah scope first.",
          "Primero configura o carga un viaje de UDOT Utah.",
        );
        return;
      }
      const tabs = row();
      tabs.setAttribute("role", "navigation");
      tabs.setAttribute("aria-label", t("Trip tools", "Herramientas de viaje"));
      const options = {
        trip: t("Briefing", "Resumen"),
        routes: t("Routes", "Rutas"),
        alerts: t("Notifications", "Notificaciones"),
      };
      const select = async (key: string) => {
        this.tab = key;
        host.replaceChildren();
        msg.textContent = "";
        for (const b of tabs.querySelectorAll("button"))
          b.setAttribute("aria-pressed", String(key === b.dataset.tab));
        const pane = el("div");
        host.append(pane);
        try {
          if (key === "trip") overview(h, t, scope, scopes, pane);
          else if (key === "routes")
            (await import("./routes.js")).routes(h, t, scope, pane, async (target) => this.load(target));
          else await (await import("./alerts.js")).notifications(h, t, scopes, pane, scope.entry_id);
        } catch (e) {
          pane.append(note(message(t, e)));
        }
      };
      for (const [k, title] of Object.entries(options)) {
        const b = button(title, () => select(k));
        b.dataset.tab = k;
        tabs.append(b);
      }
      main.append(
        tabs,
        label(
          t("Trip for briefing and route editor", "Viaje para resumen y editor"),
          choice(Object.fromEntries(scopes.map((s) => [s.entry_id, s.title])), scope.entry_id, (id) =>
            this.load(id),
          ),
        ),
        host,
        note(
          t(
            "Data provided by the Utah Department of Transportation. Verify current restrictions with UDOT.",
            "Datos del Departamento de Transporte de Utah. Consulta las restricciones actuales con UDOT.",
          ),
        ),
      );
      await select(this.tab);
    } catch (e) {
      msg.textContent = message(t, e);
      main.append(button(t("Retry", "Reintentar"), () => this.load(id)));
    }
  }
}
if (!customElements.get("udot-utah-panel")) customElements.define("udot-utah-panel", UtahPanel);
