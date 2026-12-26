// Copyright 2026 - Foobucket

/** The server is authoritative. A preview applies to exactly one private draft revision. */
import { routeEditor } from "./map.js";
import {
  button,
  canDiscard,
  check,
  choice,
  command,
  direction,
  el,
  feeds,
  field,
  fold,
  grid,
  label,
  multi,
  note,
  row,
  section,
  status,
  task,
  updateEditor,
} from "./shared.js";
import type { Hass, Lang, Options, Scope, Location, Overrides } from "./shared.js";

type Preview = {
  entities: number;
  warnings: string[];
  feeds: Record<
    string,
    {
      available: boolean;
      matching: number | null;
      selected: number | null;
      excluded: number | null;
      entities: number | null;
      last_success?: string;
      samples: { id: string; title: string }[];
    }
  >;
};
type Catalog = {
  records: { id: string; title: string; camera_id?: string; views: { id: string; title: string }[] }[];
};

/** Draw both global and per-feed geography with the stored unit intact. */
function coverage(h: Hass, t: Lang, v: Location, metric: boolean, change: () => void, override = false) {
  const box = el("div");
  const modes: Record<string, string> = {
    radius: t("Radius", "Radio"),
    corridor: t("Draw corridor", "Dibujar corredor"),
    statewide: t("Statewide", "Todo Utah"),
  };
  const draw = () => {
    const mode = v.mode ?? (override ? "" : "radius");
    const kind = choice(
      override ? { "": t("Use trip coverage", "Usar área del viaje"), ...modes } : modes,
      mode,
      (key) => {
        if (key) v.mode = key;
        else {
          for (const name of [
            "mode",
            "latitude",
            "longitude",
            "radius_km",
            "radius_mi",
            "buffer_km",
            "buffer_mi",
            "corridor",
          ] as const)
            delete v[name];
        }
        if (key !== "radius") delete v.zone;
        change();
        draw();
      },
    );
    box.replaceChildren(label(t("Coverage", "Área"), kind));
    if (!mode) return;
    if (mode !== "corridor") {
      v.latitude ??= h.config.latitude;
      v.longitude ??= h.config.longitude;
      const coord = grid(
        label(
          t("Latitude", "Latitud"),
          field(
            v.latitude,
            (val) => {
              v.latitude = val ? Number(val) : undefined;
              change();
            },
            "number",
          ),
        ),
        label(
          t("Longitude", "Longitud"),
          field(
            v.longitude,
            (val) => {
              v.longitude = val ? Number(val) : undefined;
              change();
            },
            "number",
          ),
        ),
      );
      if (mode === "radius" && !override) {
        const zones = Object.entries(h.states).filter(([id]) => id.startsWith("zone."));
        box.append(
          label(
            t("Follow a zone", "Seguir una zona"),
            choice(
              {
                "": t("Fixed coordinates", "Coordenadas fijas"),
                ...(v.zone ? { [v.zone]: v.zone } : {}),
                ...Object.fromEntries(zones.map(([id, s]) => [id, String(s.attributes.friendly_name ?? id)])),
              },
              v.zone ?? "",
              (id) => {
                if (id && h.states[id]) {
                  v.zone = id;
                  v.latitude = Number(h.states[id].attributes.latitude);
                  v.longitude = Number(h.states[id].attributes.longitude);
                } else delete v.zone;
                change();
                draw();
              },
            ),
          ),
        );
      }
      if (!v.zone) box.append(coord);
      if (mode === "statewide") {
        box.append(
          note(
            t(
              "Coordinates rank statewide reports only.",
              "Las coordenadas solo ordenan los informes de todo el estado.",
            ),
          ),
        );
        return;
      }
    }
    const radius = mode === "radius",
      us = radius ? "radius_mi" : "buffer_mi",
      si = radius ? "radius_km" : "buffer_km";
    const key = us in v ? us : si in v ? si : metric ? si : us;
    v[key] ??= radius ? (metric ? 50 : 30) : metric ? 2 : 1;
    const distance = field(
      v[key],
      (value) => {
        v[key] = Number(value);
        change();
      },
      "number",
    );
    const factor = key === si ? 1.609344 : 1;
    distance.min = String(0.05 * factor);
    distance.max = String((radius ? 625 : 65) * factor);
    box.append(
      label(
        (radius ? t("Radius", "Radio") : t("Buffer each side", "Margen a cada lado")) +
          (key === si ? " (km)" : " (mi)"),
        distance,
      ),
    );
    if (!radius) {
      const editor = routeEditor(
        t,
        key === si,
        v.corridor ?? "",
        () => Number(v[key]) * (key === si ? 1 : 1.609344),
        (line) => {
          v.corridor = line;
          change();
        },
      );
      box.append(editor);
      distance.onchange = () => editor.dispatchEvent(new Event("udot-buffer"));
    }
  };
  draw();
  return box;
}

function favorites(h: Hass, t: Lang, entry_id: string, source: string, v: Overrides, change: () => void) {
  const box = el("div"),
    results = el("div", "list"),
    msg = status(),
    search = field("", () => {});
  const refresh = () => {
    box.replaceChildren(
      ...(v.pins ?? []).map((pin) =>
        row(
          el("strong", "", pin.id + (pin.views?.length ? " · " + pin.views.join(", ") : "")),
          button(t("Unpin", "Desfijar"), () => {
            v.pins = v.pins?.filter((x) => x !== pin);
            change();
            refresh();
          }),
        ),
      ),
    );
  };
  refresh();
  const find = task(t, t("Find records", "Buscar registros"), msg, async () => {
    const result = await command<Catalog>(h, "catalog", { entry_id, source, search: search.value });
    results.replaceChildren(note(String(result.records.length) + t(" results", " resultados")));
    for (const item of result.records) {
      const views = (item.views ?? []).map((view) => [view.id, view.title]);
      let selected = v.pins?.find((x) => x.id === item.id)?.views ?? [];
      const set = button(t("Pin selection", "Fijar selección"), () => {
        v.pins = [
          ...(v.pins ?? []).filter((x) => x.id !== item.id),
          { id: item.id, ...(selected.length ? { views: selected } : {}) },
        ];
        change();
        refresh();
      });
      results.append(
        el(
          "div",
          "item",
          el("strong", "", item.title + " · " + item.id),
          ...(item.camera_id ? [note(t("Linked camera ID · ", "Cámara vinculada · ") + item.camera_id)] : []),
          ...(views.length
            ? [
                note(t("Leave empty for all views.", "Deja en blanco para mostrar todas las vistas.")),
                multi(Object.fromEntries(views), selected, (x) => (selected = x)),
              ]
            : []),
          set,
        ),
      );
    }
  });
  return fold(
    t("Favorites", "Favoritos"),
    note(
      t(
        "Each pin reserves a record slot. Only matching records appear.",
        "Cada favorito reserva una plaza. Solo aparecen registros coincidentes.",
      ),
    ),
    box,
    label(t("Search by title or ID", "Buscar por título o ID"), search),
    find,
    msg,
    results,
  );
}

export function routes(
  h: Hass,
  t: Lang,
  scope: Scope,
  host: HTMLElement,
  reload: (id: string) => Promise<void>,
  draft?: Options,
) {
  const v = structuredClone(draft ?? scope.options),
    entry_id = scope.entry_id;
  const preview = el("div"),
    msg = status(),
    sourceBox = el("div"),
    names = feeds(t);
  let generation = 0;
  delete host.dataset.dirty;
  const change = () => {
    host.dataset.dirty = "true";
    generation++;
    preview.replaceChildren();
    msg.textContent = t(
      "Unsaved draft. Preview before saving.",
      "Borrador sin guardar. Revisa antes de guardar.",
    );
  };
  const feedMenu = () => {
    sourceBox.replaceChildren();
    for (const source of v.sources) {
      const override = v.feed_options?.[source] ?? {};
      const dirty = () => {
        (v.feed_options ??= {})[source] = override;
        change();
      };
      const limit = field(
        override.limit,
        (s) => {
          if (s) override.limit = Number(s);
          else delete override.limit;
          dirty();
        },
        "number",
      );
      limit.placeholder = String(v.record_limit ?? 5);
      const panel = fold(
        names[source],
        grid(
          label(t("Record limit", "Límite de registros"), limit),
          label(
            t("Roads", "Vías"),
            field(override.roads, (s) => {
              override.roads = s;
              dirty();
            }),
          ),
          label(
            t("Direction", "Sentido"),
            choice({ "": t("Inherit", "Heredar"), ...direction(t) }, override.direction ?? "", (s) => {
              if (s) override.direction = s;
              else delete override.direction;
              dirty();
            }),
          ),
        ),
        label(
          t("Reports without locations", "Informes sin ubicación"),
          choice(
            { "": t("Inherit", "Heredar"), yes: t("Include", "Incluir"), no: t("Exclude", "Excluir") },
            override.is_unlocated_included == null ? "" : override.is_unlocated_included ? "yes" : "no",
            (s) => {
              if (s) override.is_unlocated_included = s === "yes";
              else delete override.is_unlocated_included;
              dirty();
            },
          ),
        ),
        check(
          t("Require matching road and direction data", "Exigir datos de vía y dirección"),
          !!override.strict,
          (s) => {
            override.strict = s;
            dirty();
          },
        ),
      );
      const list = (key: "event_types" | "regions" | "severities", title: string) =>
        label(
          title,
          field(override[key]?.join(", "), (s) => {
            override[key] = s
              .split(",")
              .map((x) => x.trim())
              .filter(Boolean);
            dirty();
          }),
        );
      if (source === "events") {
        const pair: (string | number)[] = override.mileposts ?? ["", ""];
        const mp = (i: number) =>
          field(
            pair[i],
            (s) => {
              pair[i] = s;
              if (pair.every((x) => x === "")) delete override.mileposts;
              else override.mileposts = pair.map((x) => (x === "" ? -1 : Number(x)));
              dirty();
            },
            "number",
          );
        panel.append(
          grid(
            list("event_types", t("Event types (CSV)", "Tipos (CSV)")),
            list("severities", t("Severity (CSV)", "Gravedad (CSV)")),
          ),
          check(t("Full closures only", "Solo cierres totales"), !!override.full_closures_only, (s) => {
            override.full_closures_only = s;
            dirty();
          }),
          note(
            t(
              "Mileposts require a single road. Leave both blank for all events.",
              "Los postes requieren una vía única. Deja ambos en blanco para todos los sucesos.",
            ),
          ),
          grid(
            label(t("Start milepost", "Milla inicial"), mp(0)),
            label(t("End milepost", "Milla final"), mp(1)),
          ),
        );
      }
      if (source === "alerts") panel.append(list("regions", t("Regions (CSV)", "Regiones (CSV)")));
      const area = fold(t("Custom coverage", "Área personalizada"));
      area.ontoggle = () => {
        if (area.open && area.childElementCount === 1)
          area.append(coverage(h, t, override, scope.metric, dirty, true));
      };
      panel.append(
        area,
        scope.options.sources.includes(source)
          ? favorites(h, t, entry_id, source, override, dirty)
          : note(
              t(
                "Save and reload this feed before selecting favorites.",
                "Guarda y recarga esta fuente para elegir favoritos.",
              ),
            ),
        button(t("Reset to trip", "Restaurar ajustes del viaje"), () => {
          delete v.feed_options?.[source];
          change();
          feedMenu();
        }),
      );
      sourceBox.append(panel);
    }
  };
  feedMenu();
  const age = Object.entries({ weatherstations: 30, mountainpasses: 60, snowplows: 15 }).map(([key, n]) =>
    label(
      names[key],
      field(
        v.freshness_minutes?.[key] ?? n,
        (s) => {
          (v.freshness_minutes ??= {})[key] = Number(s);
          change();
        },
        "number",
      ),
    ),
  );
  const settings = section(
    t("Trip settings", "Ajustes del viaje"),
    grid(
      label(
        t("Roads (I-15, US-89)", "Vías (I-15, US-89)"),
        field(v.roads, (s) => {
          v.roads = s;
          change();
        }),
      ),
      label(
        t("Travel direction", "Sentido de circulación"),
        choice(direction(t), v.direction ?? "all", (s) => {
          v.direction = s;
          change();
        }),
      ),
      label(
        t("Records per feed", "Registros por fuente"),
        field(
          v.record_limit ?? 5,
          (s) => {
            v.record_limit = Number(s);
            change();
          },
          "number",
        ),
      ),
    ),
    check(
      t("Include reports without locations", "Incluir informes sin ubicación"),
      v.is_unlocated_included ?? true,
      (s) => {
        v.is_unlocated_included = s;
        change();
      },
    ),
    check(t("Prefer route order", "Preferir orden del trayecto"), !!v.route_order, (s) => {
      v.route_order = s;
      change();
    }),
    check(t("Enable trip summaries", "Activar resúmenes"), !!v.trip_summaries, (s) => {
      v.trip_summaries = s;
      change();
    }),
    fold(t("Freshness limits in minutes", "Antigüedad máxima en minutos"), grid(...age)),
  );
  const review = task(
    t,
    t("Preview changes", "Revisar cambios"),
    msg,
    async () => {
      const stamp = ++generation;
      if (!v.sources.length) {
        msg.textContent = t("Choose at least one feed.", "Elige al menos una fuente.");
        return;
      }
      const payload = { entry_id, revision: scope.revision, options: structuredClone(v) };
      // Keep overrides available if a feed is checked again during editing.
      // Only the reviewed, enabled configuration can cross the save boundary.
      const overrides = payload.options.feed_options;
      const cleared = Object.keys(overrides ?? {}).filter((key) => !v.sources.includes(key));
      if (overrides) for (const key of cleared) delete overrides[key];
      const report = await command<Preview>(h, "preview", payload);
      if (stamp !== generation) return;
      const details = Object.entries(report.feeds).map(([k, f]) =>
        el(
          "div",
          "tile",
          el("strong", "", names[k]),
          f.available
            ? String(f.matching) +
                t(" matching · ", " coincidentes · ") +
                f.selected +
                t(" selected", " seleccionados")
            : t("Pending", "Pendiente"),
          note(
            f.available
              ? String(f.excluded) +
                  t(" excluded · ", " excluidos · ") +
                  f.entities +
                  t(" entities · ", " entidades · ") +
                  (f.last_success ? new Date(f.last_success).toLocaleString(h.language) : "")
              : "",
          ),
          note(f.samples.map((x) => x.title).join(" · ")),
        ),
      );
      const removed = (scope.options.sources ?? [])
        .filter((s) => !v.sources.includes(s))
        .map((s) => names[s]);
      const save = task(
        t,
        t("Save trip", "Guardar viaje"),
        msg,
        async () => {
          if (
            stamp !== generation ||
            !confirm(t("Apply changes to ", "¿Guardar cambios en ") + scope.title + "?")
          )
            return;
          await updateEditor(
            host,
            () => command(h, "apply", payload),
            () => reload(entry_id),
          );
        },
        "primary",
      );
      preview.replaceChildren(
        section(
          t("Preview", "Vista previa"),
          note(String(report.entities) + t(" estimated entities", " entidades estimadas")),
          note(
            removed.length ? t("Feeds being removed · ", "Fuentes retiradas · ") + removed.join(", ") : "",
          ),
          note(
            cleared.length
              ? t("Filters and favorites to clear · ", "Filtros y favoritos que se borrarán · ") +
                  cleared.map((key) => names[key]).join(", ")
              : "",
          ),
          grid(...details),
          ...report.warnings.map(note),
          save,
        ),
      );
    },
    "primary",
  );

  const download = (privateRoute: boolean) =>
    task(
      t,
      privateRoute
        ? t("Export private route", "Exportar ruta privada")
        : t("Export preset", "Exportar preajuste"),
      msg,
      async () => {
        if (
          privateRoute &&
          !confirm(
            t(
              "This file may identify your location. Download it?",
              "El archivo podría revelar tu ubicación. ¿Descargar?",
            ),
          )
        )
          return;
        const preset = await command(h, "export", { entry_id, private: privateRoute });
        if (!msg.isConnected) return;
        const link = el("a");
        link.href = URL.createObjectURL(new Blob([JSON.stringify(preset)], { type: "application/json" }));
        link.download = privateRoute ? "private-route.json" : "udot-preset.json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      },
    );
  const file = el("input");
  file.type = "file";
  file.accept = ".json";
  const transfer = fold(
    t("Copy or transfer saved settings", "Copiar o transferir ajustes guardados"),
    note(
      t(
        "Exports use saved values. Imported settings replace this draft only.",
        "Las exportaciones usan valores guardados. La importación reemplaza solo este borrador.",
      ),
    ),
    row(
      download(false),
      download(true),
      task(t, t("Duplicate", "Duplicar"), msg, async () => {
        if (!canDiscard(host, t)) return;
        const title = prompt(t("New trip name", "Nombre del nuevo viaje"));
        if (title) {
          await updateEditor(
            host,
            () => command<{ entry_id: string }>(h, "duplicate", { entry_id, title }),
            (result) => reload(result.entry_id),
          );
        }
      }),
    ),
    label(t("JSON file", "Archivo JSON"), file),
    task(t, t("Import draft", "Importar borrador"), msg, async () => {
      const f = file.files?.[0];
      if (!f || f.size > 1000000) throw new Error();
      if (!canDiscard(host, t)) return;
      await updateEditor(
        host,
        async () => {
          const preset = JSON.parse(await f.text());
          if (file.isConnected) return command<{ options: Options }>(h, "import", { entry_id, preset });
        },
        (result) => {
          if (result) routes(h, t, scope, host, reload, result.options);
        },
      );
    }),
  );
  host.replaceChildren(
    section(t("Area or route", "Área o ruta"), coverage(h, t, v, scope.metric, change)),
    settings,
    section(
      t("Feeds and favorites", "Fuentes y favoritos"),
      multi(names, v.sources, (x) => {
        v.sources = x;
        change();
        feedMenu();
      }),
      sourceBox,
    ),
    transfer,
    row(
      review,
      button(t("Discard", "Descartar"), () => routes(h, t, scope, host, reload)),
    ),
    msg,
    preview,
  );
  if (draft) change();
}
