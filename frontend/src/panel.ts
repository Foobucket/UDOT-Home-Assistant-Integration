// Copyright 2026 - Foobucket

/** Administrator workspace. Drafts exist only in memory for the current page. */
import {
  button,
  canDiscard,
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
  localTime,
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
import type { Feature, MapSelection } from "./map.js";
import { Baselines, departureResults, plannerInputs } from "./plan.js";
import type { Plan, Watch } from "./plan.js";
import { evidence, health, reportLink } from "./evidence.js";
interface Trip {
  plan?: Plan;
  summary: string;
  generated_at: string;
  evaluated_at: string;
  sources: Record<
    string,
    {
      last_success: string;
      matching_records: number | null;
      status: string;
      passes?: {
        id: string;
        name: string;
        surface_status: string;
        precipitation: string;
        snowfall_rate: string;
        forecasts: string;
        recent: boolean;
        updated_at: string;
      }[];
      omitted_passes?: number;
      full_closures?: {
        records: {
          location: string;
          phase: string;
          roadway: string;
          direction: string;
          start: string;
          end: string;
          lanes_affected: string;
          restriction?: string;
          updated_at?: string;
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
      coverage: string;
      source: string;
      station: string;
      record_id: string;
      max_age_minutes: number;
      reference?: string;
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
    first_yellow_or_red?: number | null;
  }[];
  omitted_segments: number;
}
type LayerData = { features: Feature[]; omitted: number; unmapped: number; unavailable_feeds: string[] };

function overview(
  h: Hass,
  t: Lang,
  scope: Scope,
  all: Scope[],
  host: HTMLElement,
  latest: () => Hass,
  settings: (id: string) => void,
  watch: (params: Watch) => void,
) {
  const config_entry_id = scope.entry_id,
    language = h.language.startsWith("es") ? "es" : "en",
    names = feeds(t);
  const time = (s: unknown) => localTime(h, s);
  const marks = new Baselines(),
    controls = plannerInputs(t, scope);
  const mapState: MapSelection = {};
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
  const card = (id: string, title: string, data: Trip, unique?: number | null) => {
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
      ...(unique !== undefined
        ? [
            el(
              "strong",
              "difference",
              t("Only on this trip · ", "Solo en este viaje · ") + (unique ?? t("Unknown", "Desconocido")),
            ),
          ]
        : []),
      el("p", "", data.summary),
      note(
        t("Evaluated for ", "Evaluado para ") +
          time(data.evaluated_at) +
          t(" · Fetched summary ", " · Resumen ") +
          time(data.generated_at),
      ),
    );
    if (data.plan)
      result.append(
        departureResults(
          h,
          t,
          id,
          data.plan,
          data.generated_at,
          all,
          extras.length + 1,
          marks,
          inspect,
          settings,
          watch,
        ),
      );
    const closures = data.sources.events?.full_closures;
    if (closures?.records.length) {
      const published = fold(
        t("Published closure windows", "Horarios de cierre publicados"),
        ...closures.records.map((c) =>
          el(
            "div",
            "item",
            el("strong", "", [c.roadway, c.direction, c.location].filter(Boolean).join(" · ")),
            note([phases[c.phase], c.lanes_affected, c.restriction].filter(Boolean).join(" · ")),
            time(c.start) + " – " + time(c.end),
            ...(c.updated_at ? [note(t("Updated · ", "Actualizado · ") + time(c.updated_at))] : []),
          ),
        ),
        ...(closures.omitted_details
          ? [note(t("Additional closures · ", "Cierres adicionales · ") + closures.omitted_details)]
          : []),
      );
      published.open = !data.plan;
      result.append(published);
    }
    const details = grid();
    const coverage: Record<string, string> = {
      unavailable: t("Feed unavailable", "Fuente no disponible"),
      none: t("No usable readings", "Sin lecturas válidas"),
      partial: t("Partial coverage", "Cobertura parcial"),
      all: t("Complete sample", "Muestra completa"),
    };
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
            t("Eligible · ", "Válidas · ") +
              (v.eligible ?? "—") +
              t(" · Excluded · ", " · Excluidas · ") +
              (v.excluded ?? "—"),
          ),
          note(t("Observed · ", "Observado · ") + time(v.updated_at)),
          ...(v.coverage
            ? [
                note(
                  [
                    coverage[v.coverage],
                    v.station,
                    t("Age limit · ", "Límite de antigüedad · ") + v.max_age_minutes + " min",
                  ]
                    .filter(Boolean)
                    .join(" · "),
                ),
              ]
            : []),
          ...(v.excluded
            ? [
                note(
                  t(
                    "Excludes stale, missing or unusable observations.",
                    "Se excluyen lecturas antiguas, ausentes o no válidas.",
                  ),
                ),
              ]
            : []),
          ...(v.reference
            ? [
                note(
                  v.reference === "corridor"
                    ? t("Distance to corridor", "Distancia al corredor")
                    : t("Distance to center", "Distancia al centro"),
                ),
              ]
            : []),
          ...(v.record_id ? [reportLink(h, t, id, v.source, v.record_id)] : []),
        ),
      );
    if (details.childElementCount)
      result.append(
        el("h3", "", t("Current observations", "Observaciones actuales")),
        note(
          t(
            "Readings describe specific locations at the time shown, even for future departures.",
            "Las lecturas corresponden a puntos concretos en la hora indicada, incluso para salidas futuras.",
          ),
        ),
        details,
      );
    const passes = data.sources.mountainpasses;
    if (passes?.passes?.length)
      result.append(
        fold(
          t("Pass observations", "Observaciones de pasos de montaña"),
          ...passes.passes.map((p) =>
            el(
              "div",
              "item",
              el("strong", "", p.name || p.id),
              note(
                (p.recent
                  ? t("Recent · ", "Reciente · ")
                  : t("Old or unknown time · ", "Hora antigua o desconocida · ")) + time(p.updated_at),
              ),
              [p.surface_status, p.precipitation, p.snowfall_rate, p.forecasts].filter(Boolean).join(" · "),
              reportLink(h, t, id, "mountainpasses", p.id),
            ),
          ),
          note(t("Additional passes · ", "Otros pasos · ") + (passes.omitted_passes ?? 0)),
        ),
      );
    if (data.plan) result.append(evidence(h, t, data.plan, data.sources));
    result.append(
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
    repeated = el("div");
  // Parse in the device's zone. The browser selects the earlier instant by default
  // when the clock repeats. Offer both offsets instead of assuming a one-hour shift.
  let instant: Date | undefined;
  const departure = field(
    "",
    (value) => {
      repeated.replaceChildren();
      instant = undefined;
      if (!value) return;
      const first = new Date(value);
      if (
        first.getHours() !== Number(value.slice(11, 13)) ||
        first.getMinutes() !== Number(value.slice(14, 16))
      )
        return;
      instant = first;
      const tomorrow = new Date(first.getTime() + 86400000);
      const minutes = tomorrow.getTimezoneOffset() - first.getTimezoneOffset();
      if (minutes <= 0) return;
      const second = new Date(first.getTime() + minutes * 60000);
      if (second.getTimezoneOffset() !== tomorrow.getTimezoneOffset()) return;
      const offset = (date: Date) =>
        date.toLocaleTimeString(h.language, {
          hour: "2-digit",
          minute: "2-digit",
          timeZoneName: "shortOffset",
        });
      repeated.append(
        label(
          t("Repeated hour", "Hora repetida"),
          choice(
            { first: offset(first), second: offset(second) },
            "first",
            (which) => (instant = which === "first" ? first : second),
          ),
        ),
      );
    },
    "datetime-local",
  );
  const choices = Object.fromEntries(
    all.filter((s) => s.entry_id !== config_entry_id).map((s) => [s.entry_id, s.title]),
  );
  let extras: string[] = [];
  const query = () => JSON.stringify([extras, departure.value, instant, controls.read()]);
  const inspect = (iso: string) => {
    const date = new Date(iso);
    departure.value = new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    departure.dispatchEvent(new Event("input"));
    const repeat = repeated.querySelector("select");
    if (repeat && new Date(departure.value).getTimezoneOffset() !== date.getTimezoneOffset())
      repeat.value = "second";
    instant = date;
    refresh.click();
  };
  let applied = query();
  let generation = 0;
  const fetchBriefing = async (background: boolean, stamp: number) => {
    if (extras.length > 3) {
      info.textContent = t("Choose up to three other trips.", "Elige hasta tres viajes más.");
      return;
    }
    const selected = query();
    if (!departure.validity.valid || (departure.value && !instant)) {
      info.textContent = t("Choose a valid local departure time.", "Elige una hora local de salida válida.");
      return;
    }
    const options = controls.read();
    if (!options) {
      info.textContent = t(
        "Use whole minutes. Drive duration is 0–720. Later departures must be different offsets of 1–720 minutes.",
        "Usa minutos enteros. La duración admite 0–720. Las salidas posteriores deben sumar de 1 a 720 minutos y ser distintas.",
      );
      return;
    }
    const when = { ...options, ...(instant ? { departure: instant.toISOString() } : {}) };
    const outdated = () =>
      stamp !== generation ||
      !trips.isConnected ||
      selected !== query() ||
      (background && (document.hidden || trips.matches(":focus-within")));
    const results = document.createDocumentFragment();
    if (!extras.length) {
      const data = await service<Trip>(h, "get_trip_summary", { config_entry_id, language, ...when });
      if (outdated()) return;
      marks.retain([config_entry_id]);
      results.append(card(config_entry_id, scope.title, data));
    } else {
      const compared = await service<{
        trips: Record<string, Trip>;
        shared_events: number | null;
        unique_events: Record<string, number> | null;
      }>(h, "compare_trips", { config_entry_ids: [config_entry_id, ...extras], language, ...when });
      if (outdated()) return;
      marks.retain(Object.keys(compared.trips));
      results.append(
        note(
          t("Shared incidents · ", "Sucesos comunes · ") +
            (compared.shared_events ?? t("Unknown", "Desconocido")),
        ),
        el(
          "div",
          "journey",
          ...Object.entries(compared.trips).map(([id, v]) =>
            card(id, all.find((s) => s.entry_id === id)!.title, v, compared.unique_events?.[id] ?? null),
          ),
        ),
      );
    }
    // Only redraw results. Retain expanded source details and in-progress edits.
    if (!trips.isConnected || selected !== query()) return;
    if (applied === selected) {
      const details = trips.querySelectorAll("details");
      results.querySelectorAll("details").forEach((item, i) => {
        const old = details[i];
        if (old && old.firstChild?.textContent === item.firstChild?.textContent) item.open = old.open;
      });
    }
    applied = selected;
    if (background) info.textContent = "";
    trips.replaceChildren(results);
  };
  let running = false;
  const run = async (background = false) => {
    const stamp = ++generation;
    const selected = query();
    running = true;
    try {
      await fetchBriefing(background, stamp);
    } catch (err) {
      if (generation !== stamp || !trips.isConnected || selected !== query()) return;
      marks.clear();
      if (background) {
        info.textContent = message(t, err);
        if (trips.matches(":focus-within")) return;
      }
      trips.replaceChildren();
      if (!background) throw err;
    } finally {
      if (stamp === generation) running = false;
    }
  };
  const refresh = task(t, t("Show briefing", "Mostrar resumen"), info, run, "primary");
  const automatic = () => {
    if (!document.hidden && !trips.matches(":focus-within") && !running && applied === query())
      void run(true);
  };
  const timer = window.setInterval(automatic, 60000);
  document.addEventListener("visibilitychange", automatic);
  const pick = fold(
    t("Departure and comparison", "Salida y comparación"),
    label(t("Departure in device time", "Salida en hora del dispositivo"), departure),
    repeated,
    controls.controls,
    note(
      t(
        "Blank duration uses each saved trip. Zero checks the departure instant. Clear later departures to compare fewer times.",
        "Una duración vacía usa la guardada en cada viaje. Cero consulta solo la salida. Borra las salidas posteriores para comparar menos horas.",
      ),
    ),
    note(
      t("Compare up to three other trips. Times below use ", "Compara con hasta tres viajes. Horario de ") +
        h.config.time_zone,
    ),
    multi(choices, extras, (v) => {
      extras = v;
    }),
  );
  // Give each view its own result and status so a late reply can't replace a newer choice.
  const detail = (title: string, draw: (target: HTMLElement) => Promise<void>) => {
    const msg = status();
    return task(t, title, msg, async () => {
      const target = el("div");
      out.replaceChildren(msg, target);
      await draw(target);
    });
  };
  const periods = async (target: HTMLElement) => {
    const f = await service<Forecast>(h, "get_forecast", { config_entry_id });
    target.append(
      note(
        f.is_available
          ? t("Periods as published. Additional segments · ", "Períodos publicados. Tramos adicionales · ") +
              f.omitted_segments
          : t("Forecast unavailable", "Pronóstico no disponible"),
      ),
    );
    if (f.is_available && !f.segments.length)
      target.append(note(t("No forecast for this trip.", "No hay pronóstico para este viaje.")));
    for (const s of f.segments)
      target.append(
        fold(
          s.roadway || t("Segment", "Tramo"),
          note(time(s.updated_at)),
          ...s.periods.map((p, i) =>
            el(
              "div",
              "item",
              ...(i === s.first_yellow_or_red
                ? [el("strong", "", t("First yellow or red period · ", "Primer período amarillo o rojo · "))]
                : []),
              [p.timeframe || t("Time unknown", "Hora desconocida"), p.condition, p.condition_reason]
                .filter(Boolean)
                .join(" · "),
            ),
          ),
          note(t("Additional periods · ", "Períodos adicionales · ") + s.omitted_periods),
        ),
      );
  };
  const forecast = detail(t("Forecast periods", "Períodos del pronóstico"), periods);
  const canyon = detail(t("Canyon briefing", "Resumen de montaña"), async (target) => {
    for (const group of trips.querySelectorAll<HTMLDetailsElement>("details:not([data-optional])"))
      group.open = true;
    target.append(
      note(
        t(
          "See closure windows, current observations and road reports above. Check each source time. Plow locations do not confirm that a road has been cleared.",
          "Consulta los cierres, las observaciones y el estado vial arriba. Verifica la hora de cada fuente. La ubicación de un quitanieves no confirma que la carretera esté despejada.",
        ),
      ),
    );
    if (scope.options.sources.includes("cameras")) await cameraGallery(target, scope, latest);
    if (scope.options.sources.includes("forecast") && target.isConnected) await periods(target);
  });
  let trails = false,
    detours = false;
  const history = detail(t("Event trends", "Tendencias de incidentes"), async (target) => {
    const { historyView } = await import("./history.js");
    if (target.isConnected) target.append(await historyView(latest(), t, config_entry_id));
  });
  const map = detail(t("Show map", "Mostrar mapa"), async (target) => {
    const result = await service<LayerData>(h, "get_geojson", {
      config_entry_id,
      include_plow_trails: trails,
      include_detours: detours,
      limit: 1500,
    });
    if (!target.isConnected) return;
    const { reportMap } = await import("./map.js");
    target.append(
      note(t("Omitted features · ", "Elementos omitidos · ") + result.omitted),
      note(t("Reports without geometry · ", "Informes sin geometría · ") + (result.unmapped ?? "—")),
      note(
        result.unavailable_feeds.length
          ? t("Unavailable · ", "Sin datos · ") + result.unavailable_feeds.map((k) => names[k]).join(", ")
          : "",
      ),
      reportMap(result.features, t, names, scope.metric, mapState),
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
    row(
      map,
      canyon,
      detail(t("Feed health", "Estado de las fuentes"), async (target) => {
        target.append(await health(h, t, config_entry_id));
      }),
      ...(scope.options.sources.includes("forecast") ? [forecast] : []),
      ...(scope.options.sources.includes("events") ? [history] : []),
    ),
    info,
    out,
  );
  refresh.click();
  return () => {
    marks.clear();
    window.clearInterval(timer);
    document.removeEventListener("visibilitychange", automatic);
  };
}

async function cameraGallery(pane: HTMLElement, scope: Scope, latest: () => Hass) {
  await import("./loader.js");
  if (!pane.isConnected) return;
  const card = document.createElement("udot-utah-trip") as HTMLElement & {
    hass: Hass;
    showCameras: (entry: string, title: string) => void;
  };
  card.hass = latest();
  card.showCameras(scope.entry_id, scope.title);
  pane.append(card);
}

class UtahPanel extends HTMLElement {
  private root = this.attachShadow({ mode: "open" });
  private current?: Hass;
  private stopRefresh?: () => void;
  private tab = this.initialTab();
  private linkedTrip = new URLSearchParams(location.hash.slice(1)).get("trip");
  private initialTab() {
    const search = new URL(location.href).searchParams;
    return search.has("notifications")
      ? "alerts"
      : search.has("routes")
        ? "routes"
        : search.has("cameras")
          ? "cameras"
          : "trip";
  }
  private revision = 0;
  private selected = "";
  private warn = (event: BeforeUnloadEvent) => {
    if (this.root.querySelector("[data-dirty=true]")) {
      event.preventDefault();
      event.returnValue = true;
    }
  };
  narrow = false;
  set hass(h: Hass) {
    const old = this.current;
    this.current = h;
    if (!this.isConnected) return;
    // State changes in the house must never reset a draft in progress.
    if (!old || old.user?.id !== h.user?.id || old.user?.is_admin !== h.user?.is_admin) {
      this.selected = "";
      void this.load();
    } else if (old.language !== h.language && !this.root.querySelector("[data-dirty=true]")) {
      void this.load(this.selected);
    } else {
      const gallery = this.root.querySelector<HTMLElement & { hass: Hass }>("udot-utah-trip");
      if (gallery) gallery.hass = h;
    }
  }
  disconnectedCallback() {
    window.removeEventListener("beforeunload", this.warn);
    this.stopRefresh?.();
    this.stopRefresh = undefined;
    this.revision++;
    this.root.replaceChildren();
  }
  connectedCallback() {
    window.addEventListener("beforeunload", this.warn);
    if (this.current) void this.load(this.selected);
  }
  private async load(id = "", reverse = false) {
    this.stopRefresh?.();
    this.stopRefresh = undefined;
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
    main.lang = h.language;
    if (!h.user?.is_admin) {
      msg.textContent = message(t, { code: "unauthorized" });
      return;
    }
    msg.textContent = t("Loading trips…", "Cargando viajes…");
    try {
      const { scopes, version } = await command<{ scopes: Scope[]; version?: string }>(h, "scopes");
      if (stamp !== this.revision) return;
      if (version && version !== "2.2.0") {
        msg.textContent = t(
          "UDOT Utah was updated. Refresh the browser before editing.",
          "UDOT Utah se actualizó. Recarga el navegador antes de editar.",
        );
        main.append(button(t("Refresh", "Recargar"), () => location.reload()));
        return;
      }
      // Resolve a notification link only against trips returned to this admin.
      // Never substitute the first available route for a missing linked trip.
      const link = this.linkedTrip;
      const scope = id
        ? scopes.find((s) => s.entry_id === id)
        : link
          ? scopes.find((s) => s.link_id === link)
          : (this.tab === "cameras" && scopes.find((s) => s.options.sources.includes("cameras"))) ||
            scopes[0];
      if ((id || link) && !scope) {
        msg.textContent = t(
          "Trip still reloading or unavailable. Retry to keep editing this trip.",
          "El viaje sigue cargando o no está disponible. Reintenta para editar este viaje.",
        );
        main.append(
          button(t("Retry", "Reintentar"), () => this.load(id, reverse)),
          button(t("All trips", "Todos los viajes"), () => {
            this.linkedTrip = null;
            void this.load();
          }),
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
      this.linkedTrip = null;
      this.selected = scope.entry_id;
      const tabs = row();
      tabs.setAttribute("role", "navigation");
      tabs.setAttribute("aria-label", t("Trip tools", "Herramientas de viaje"));
      const options = {
        trip: t("Briefing", "Resumen"),
        routes: t("Routes", "Rutas"),
        alerts: t("Notifications", "Notificaciones"),
        cameras: t("Cameras", "Cámaras"),
      };
      const leave = () => canDiscard(host, t);
      const select = async (key: string, follow?: Watch) => {
        if (!leave()) return;
        if (this.current!.language !== h.language) {
          this.tab = key;
          await this.load(scope.entry_id);
          return;
        }
        this.stopRefresh?.();
        this.stopRefresh = undefined;
        this.tab = key;
        host.replaceChildren();
        msg.textContent = "";
        for (const b of tabs.querySelectorAll("button"))
          b.setAttribute("aria-pressed", String(key === b.dataset.tab));
        const pane = el("div");
        host.append(pane);
        try {
          if (key === "trip")
            this.stopRefresh = overview(
              h,
              t,
              scope,
              scopes,
              pane,
              () => this.current!,
              (id) => {
                this.tab = "routes";
                void this.load(id);
              },
              (params) => {
                void select("alerts", params);
              },
            );
          else if (key === "cameras") {
            await cameraGallery(pane, scope, () => this.current!);
            pane.append(
              note(
                t(
                  "Choose a trip with cameras. Pin individual views under Routes → Traffic cameras → Favorites.",
                  "Elige un viaje con cámaras. Fija las vistas en Rutas → Cámaras de tráfico → Favoritos.",
                ),
              ),
            );
          } else if (key === "routes") {
            const { routes } = await import("./routes.js");
            if (pane.isConnected) {
              routes(
                this.current!,
                t,
                scope,
                pane,
                (target, back) => this.load(target, back),
                undefined,
                reverse,
              );
              reverse = false;
            }
          } else {
            const { notifications } = await import("./alerts.js");
            if (pane.isConnected) await notifications(this.current!, t, scopes, pane, scope.entry_id, follow);
          }
        } catch (e) {
          pane.append(note(message(t, e)));
        }
      };
      for (const [k, title] of Object.entries(options)) {
        const b = button(title, () => select(k));
        b.dataset.tab = k;
        tabs.append(b);
      }
      const choose = choice(
        Object.fromEntries(scopes.map((s) => [s.entry_id, s.title])),
        scope.entry_id,
        (id) => {
          if (leave()) void this.load(id);
          else choose.value = scope.entry_id;
        },
      );
      // The guide navigates existing tools. It never saves edits or enables delivery.
      const guide = fold(t("Start here", "Primeros pasos"));
      const stages = [
        [
          "trip",
          t(
            "Check the last complete fetch for your trip. Zero matches are meaningful only when the feed is complete.",
            "Comprueba la última descarga completa. Cero coincidencias solo es válido si la fuente está completa.",
          ),
        ],
        [
          "routes",
          t(
            "Adjust the area or draw a corridor. Preview matching reports before saving.",
            "Ajusta el área o dibuja un corredor. Revisa los informes antes de guardar.",
          ),
        ],
        [
          "alerts",
          t(
            "Preview a notification. Check quiet hours and the destination before enabling delivery.",
            "Prueba la vista previa. Verifica el horario de silencio y el destino antes de activar los avisos.",
          ),
        ],
        [
          "trip",
          t(
            "Add a UDOT Utah card to your dashboard and select one entity from this trip.",
            "Añade la tarjeta UDOT Utah a tu panel de control y elige una entidad del viaje.",
          ),
        ],
      ];
      const body = el("div");
      guide.append(body);
      const step = async (index: number, navigate = false) => {
        const [tab, instruction] = stages[index];
        if (navigate && tab !== this.tab) {
          await select(tab);
          if (this.tab !== tab) return;
        }
        const heading = el("strong", "", index + 1 + " / " + stages.length + " · " + scope.title);
        heading.tabIndex = -1;
        body.replaceChildren(
          heading,
          el("p", "", instruction),
          row(
            ...(index ? [button(t("Back", "Atrás"), () => step(index - 1, true))] : []),
            index < stages.length - 1
              ? button(t("Next step", "Siguiente paso"), () => step(index + 1, true), "primary")
              : button(t("Finish guide", "Finalizar guía"), () => {
                  guide.open = false;
                  void step(0);
                  guide.querySelector("summary")!.focus();
                }),
          ),
        );
        if (navigate) heading.focus();
      };
      void step(0);
      main.append(
        guide,
        tabs,
        label(t("Trip for briefing and route editor", "Viaje para resumen y editor"), choose),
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
      main.append(button(t("Retry", "Reintentar"), () => this.load(id, reverse)));
    }
  }
}
if (!customElements.get("udot-utah-panel")) customElements.define("udot-utah-panel", UtahPanel);
