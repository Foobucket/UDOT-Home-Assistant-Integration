// Copyright 2026 - Foobucket

/** Keep drafts in memory. Preview never enables delivery or sends a message. */
import {
  button,
  canDiscard,
  check,
  choice,
  command,
  direction,
  el,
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
import type { Hass, Lang, Scope } from "./shared.js";

type Profile = {
  revision?: number;
  id?: string;
  name: string;
  scopes: string[];
  destination: string;
  enabled: boolean;
  style: string;
  language: string;
  triggers: string[];
  days?: number[];
  fields?: string[];
  kinds?: string[];
  muted_until?: number;
  [key: string]: unknown;
};
type Profiles = {
  profiles: Profile[];
  saved_id?: string;
  destinations: string[];
  decisions: { profile_id: string; incident: string; at: string | number; kind: string; reason: string }[];
};
type Preview = { title: string; message: string; reason: string; next_times?: string[]; overlap?: string[] };

export async function notifications(
  h: Hass,
  t: Lang,
  scopes: Scope[],
  host: HTMLElement,
  activeTrip: string,
) {
  const api = <T = Profiles>(op: string, args: object = {}) =>
    command<T>(h, "notifications", { op, ...args });
  const scenarios = {
    first: t("New closure", "Nuevo cierre"),
    second: t("Second closure", "Segundo cierre"),
    edited: t("Updated report", "Cambio de aviso"),
    removed: t("Withdrawn report", "Aviso retirado"),
    lost: t("Unavailable feed", "Fuente no disponible"),
  };
  const days = t("Mon Tue Wed Thu Fri Sat Sun", "Lun Mar Mié Jue Vie Sáb Dom").split(" ");
  const triggers = {
    closure: t("Full closures", "Cierres totales"),
    change: t("Updated reports", "Cambios"),
    removed: t("Removed reports", "Retiros"),
    scheduled: t("Scheduled work", "Obras programadas"),
    window: t("Window starts", "Inicio del período"),
    expired: t("Window ends", "Fin del período"),
    alert: t("Public alerts", "Alertas públicas"),
    weather: t("Weather", "Clima"),
    forecast: t("Forecast", "Pronóstico"),
    plow: t("Snowplows", "Quitanieves"),
    health: t("Feed status", "Estado del servicio"),
    sign: t("Message signs", "Paneles de mensajes"),
  };
  const kinds: Record<string, string> = {
    added: t("New report", "Informe nuevo"),
    updated: t("Edited report", "Informe actualizado"),
    removed: t("Withdrawn", "Retirado"),
    left_scope: t("Left the trip area", "Fuera de la ruta"),
    closure_reported: t("New closure", "Cierre nuevo"),
    closure_escalated: t("Escalated closure", "Cierre ampliado"),
    closure_updated: t("Closure update", "Cambio en el cierre"),
    closure_withdrawn: t("Closure withdrawn", "Cierre retirado"),
    schedule_changed: t("Schedule change", "Cambio de horario"),
    window_started: t("Window started", "Inicio del período"),
    window_ended: t("Window ended", "Fin del período"),
    starting_soon: t("Starting soon", "Empieza pronto"),
    priority_raised: t("Priority raised", "Prioridad elevada"),
    priority_lowered: t("Priority lowered", "Prioridad reducida"),
    stale: t("Stale data", "Datos antiguos"),
    feed_failed: t("Feed failed", "Fallo de la fuente"),
    feed_recovered: t("Feed recovered", "Fuente recuperada"),
  };
  const reasons: Record<string, string> = {
    presence: t("Presence condition not met", "No se cumple la condición de presencia"),
    restored: t("Pending report verified after restart", "Aviso pendiente verificado tras reiniciar"),
    storage_failed: t("Could not save delivery status", "No se pudo guardar el estado del envío"),
    eligible: t("Eligible to send", "Puede enviarse"),
    filtered: t("Outside filters", "Filtros no cumplidos"),
    disabled: t("Profile disabled", "Perfil desactivado"),
    muted: t("Muted", "Silenciado"),
    snoozed: t("Snoozed", "Pospuesto"),
    helper_off: t("Helper off", "Auxiliar apagado"),
    outside_schedule: t("Outside delivery hours", "Fuera de horario"),
    quiet_hold: t("Held for quiet hours", "Retenido durante el silencio"),
    quiet_suppress: t("Skipped during quiet hours", "Omitido durante el silencio"),
    unloaded: t("Trip unavailable", "Viaje no disponible"),
    old_observation: t("Observation too old", "Lectura antigua"),
    duplicate: t("Duplicate report", "Informe repetido"),
    unchanged: t("No change", "Sin cambios"),
    superseded: t("Report changed before delivery", "El informe cambió antes del envío"),
    cooldown: t("Waiting between messages", "Pausa entre mensajes"),
    digest: t("Digest", "Resumen"),
    queued: t("Queued", "En cola"),
    overflow: t("Too many messages", "Demasiados mensajes"),
    capacity: t("Reached capacity", "Límite alcanzado"),
    revoked: t("Permission revoked", "Permiso revocado"),
    accepted: t("Accepted by Home Assistant", "Aceptado por Home Assistant"),
    target_missing: t("Missing destination", "Destino no disponible"),
    uncertain: t("Delivery uncertain", "Entrega incierta"),
    failed: t("Failed", "Fallo"),
  };
  const describe = (key: string) => reasons[key] ?? kinds[key] ?? key.replaceAll("_", " ");
  const fields = {
    road: t("Road", "Vía"),
    direction: t("Direction", "Sentido"),
    location: t("Location", "Ubicación"),
    window: t("Window", "Período"),
    age: t("Age", "Antigüedad"),
    impact: t("Impact", "Impacto"),
  };
  // A phone link selects an owner-visible decision. Only an explicit, authenticated
  // confirmation below can change it. An expired or forwarded link cannot act.
  const link = new URLSearchParams(location.hash.slice(1));
  const show = (list: Profiles, selected = "", draft?: Profile) => {
    delete host.dataset.dirty;
    const discard = () => canDiscard(host, t);
    const source = list.profiles.find((p) => p.id === selected);
    const p: Profile =
      draft ??
      (source
        ? structuredClone(source)
        : {
            name: "",
            language: h.language.startsWith("es") ? "es" : "en",
            triggers: ["closure"],
            destination: "persistent_notification.create",
            enabled: false,
            style: "private",
            scopes: [activeTrip],
          });
    // Start each preset in a new disabled draft with a local, private destination.
    const presets: Record<string, Partial<Profile>> = {
      closures: { triggers: ["closure"] },
      commute: {
        triggers: ["closure", "scheduled", "window"],
        days: [0, 1, 2, 3, 4],
        start: "06:00",
        end: "09:00",
      },
      canyon: { triggers: ["weather", "forecast", "plow"] },
      digest: { triggers: ["closure", "alert", "weather"], digest: "07:00" },
    };
    const presetNames: Record<string, string> = {
      "": t("Custom", "Personalizado"),
      closures: t("Closures only", "Solo cierres"),
      commute: t("Weekday commute", "Viaje entre semana"),
      canyon: t("Canyon weather", "Clima en el cañón"),
      digest: t("Household digest", "Resumen familiar"),
    };
    const create = choice(presetNames, "", (key) => {
      if (!discard()) {
        create.value = "";
        return;
      }
      if (key)
        show(list, "", {
          name: presetNames[key],
          scopes: [activeTrip],
          language: p.language,
          enabled: false,
          destination: "persistent_notification.create",
          style: "private",
          triggers: [],
          ...presets[key],
        });
    });
    const msg = status(),
      preview = el("div"),
      outer = el("div");
    let revision = 0;
    outer.oninput = () => {
      host.dataset.dirty = "true";
      revision++;
      preview.replaceChildren();
    };
    const picker = choice(
      {
        "": t("New profile", "Nuevo perfil"),
        ...Object.fromEntries(list.profiles.map((x) => [x.id, x.name])),
      },
      selected,
      (id) => {
        if (discard()) show(list, id);
        else picker.value = selected;
      },
    );
    const entry = (key: string, title: string, initial = "", type = "text") =>
      label(
        title,
        field(
          String(p[key] ?? initial),
          (value) => {
            if (!value && type === "number") delete p[key];
            else p[key] = type === "number" ? Number(value) : value;
          },
          type,
        ),
      );
    const choose = (key: string, title: string, options: Record<string, string>, fallback = "") =>
      label(
        title,
        choice(options, String(p[key] ?? fallback), (s) => (p[key] = s)),
      );
    const routeNames = Object.fromEntries(scopes.map((s) => [s.entry_id, s.title]));
    for (const id of p.scopes)
      routeNames[id] ??= t("Unavailable trip · ", "Viaje no disponible · ") + id.slice(-6);
    // An unavailable destination can be retained when disabling its own rule.
    // Never add that stale target to the list offered for other profiles.
    const destinations = Object.fromEntries(list.destinations.map((x) => [x, x]));
    destinations[p.destination] ??= t("Unavailable · ", "No disponible · ") + p.destination;
    const start = section(
      t("Who and where", "Persona y destino"),
      grid(
        entry("name", t("Profile name", "Perfil")),
        entry("alias", t("Public trip alias", "Nombre público del viaje")),
      ),
      choose("destination", t("Destination", "Destino"), destinations),
      note(
        t(
          "Choose a device or an existing notification action. Shared screens and speakers may expose trip details.",
          "Elige un dispositivo o una acción. Las pantallas y altavoces compartidos pueden revelar los detalles del viaje.",
        ),
      ),
      multi(routeNames, p.scopes, (x) => (p.scopes = x)),
      fold(
        t("Phone and restart options", "Teléfono y reinicios"),
        choose(
          "mobile_buttons",
          t("Phone buttons", "Botones del teléfono"),
          {
            review: t("Review", "Revisar"),
            travel: t("Route, cameras and review", "Ruta, cámaras y revisión"),
            controls: t("Snooze and acknowledge", "Posponer y confirmar"),
            controls_route: t("Snooze, acknowledge and route", "Posponer, confirmar y ruta"),
            controls_camera: t("Snooze, acknowledge and cameras", "Posponer, confirmar y cámaras"),
          },
          "review",
        ),
        note(
          t(
            "Phone controls open Home Assistant for confirmation.",
            "Confirma los controles del teléfono en Home Assistant.",
          ),
        ),
        check(
          t("Trip names in summaries", "Nombres de viajes en resúmenes"),
          !!p.trip_names,
          (v) => (p.trip_names = v),
        ),
        note(
          t(
            "Names can appear on lock screens unless you select Private.",
            "Los nombres pueden aparecer en la pantalla bloqueada salvo en modo Privado.",
          ),
        ),
        check(
          t("Recover pending notices", "Recuperar avisos pendientes"),
          !!p.recover,
          (v) => (p.recover = v),
        ),
        note(
          t(
            "Save fingerprints for up to 24 hours and verify reports again after a restart.",
            "Guarda huellas durante 24 horas como máximo y verifica los avisos tras reiniciar.",
          ),
        ),
      ),
    );
    const what = section(
      t("Notify me about", "Avísame de"),
      multi(triggers, p.triggers, (x) => (p.triggers = x)),
      fold(
        t("Filters and thresholds", "Filtros y umbrales"),
        grid(
          entry("roads", t("Road names, separated by commas", "Vías separadas por comas")),
          choose("direction", t("Direction", "Sentido"), direction(t), "all"),
          entry("severity", t("Reported severities", "Gravedades notificadas")),
          entry("temperature", t("Temperature (°F)", "Temperatura (°F)"), "32", "number"),
          entry("gust", t("Gust (mph)", "Ráfaga (mph)"), "45", "number"),
          entry("visibility", t("Visibility (mi)", "Visibilidad (mi)"), "1", "number"),
          entry("helper", t("Required helper entity ID", "ID de entidad auxiliar")),
          entry("presence", t("Presence entity ID", "ID de entidad de presencia")),
          choose(
            "presence_mode",
            t("Presence rule", "Regla de presencia"),
            {
              home: t("Only at home", "Solo en casa"),
              away: t("Only away", "Solo fuera de casa"),
              arrival: t("At home and summarize on arrival", "En casa y resumen al llegar"),
              departure: t("Away and summarize when leaving", "Fuera y resumen al salir"),
            },
            "home",
          ),
          choose(
            "escalation",
            t("Escalations", "Aumentos de prioridad"),
            {
              normal: t("Bypass cooldown", "Omitir la pausa"),
              immediate: t("Bypass cooldown and digest", "Omitir la pausa y el resumen"),
              cooldown: t("Respect cooldown", "Respetar la pausa"),
            },
            "normal",
          ),
        ),
      ),
      fold(
        t("Report changes", "Cambios de informe"),
        note(
          t(
            "Leave all unchecked for every change matching your triggers.",
            "Deja todas sin marcar para incluir cualquier cambio que coincida con los criterios.",
          ),
        ),
        multi(kinds, p.kinds ?? [], (items) => (p.kinds = items)),
        check(
          t("Skip empty digests", "Omitir resúmenes vacíos"),
          !!p.only_changes,
          (v) => (p.only_changes = v),
        ),
      ),
    );
    const when = fold(
      t("Timing and quiet hours", "Horario y silencio"),
      multi(
        Object.fromEntries(days.map((d, i) => [String(i), d])),
        (p.days ?? [0, 1, 2, 3, 4, 5, 6]).map(String),
        (x) => (p.days = x.map(Number)),
      ),
      grid(
        entry("start", t("Allow from", "Permitir desde"), "00:00", "time"),
        entry("end", t("Until", "Hasta"), "00:00", "time"),
        entry("quiet_start", t("Quiet from", "Silencio desde"), "22:00", "time"),
        entry("quiet_end", t("Quiet until", "Silencio hasta"), "06:00", "time"),
        choose(
          "quiet_mode",
          t("During quiet hours", "Durante el silencio"),
          { hold: t("Hold", "Retener"), suppress: t("Suppress", "Omitir") },
          "hold",
        ),
        entry("timezone", t("Time zone", "Zona horaria"), h.config.time_zone),
        entry("digest", t("Digest time (optional)", "Hora del resumen (opcional)"), "", "time"),
        label(
          t("Digest day", "Día del resumen"),
          choice(
            { ...Object.fromEntries(days.map((d, i) => [String(i), d])), "7": t("Daily", "Diario") },
            String(p.digest_day ?? 7),
            (s) => (p.digest_day = Number(s)),
          ),
        ),
        entry("departure", t("Upcoming departure", "Próxima salida"), "", "time"),
        entry("departure_lead", t("Departure lead (min)", "Antelación de salida (min)"), "15", "number"),
        entry("lead", t("Lead (min)", "Anticipación (min)"), "30", "number"),
        entry("cooldown", t("Cooldown (min)", "Pausa (min)"), "15", "number"),
        entry("burst", t("Messages per 10 min", "Mensajes por 10 min"), "3", "number"),
      ),
      note(
        t(
          "Use equal start and end times to disable a time range.",
          "Usa horas iguales para desactivar un intervalo.",
        ),
      ),
      check(
        t("Group overlapping trips", "Agrupar viajes coincidentes"),
        p.group !== false,
        (v) => (p.group = v),
      ),
    );
    let scenario = "first";
    const render = (send: boolean) =>
      task(t, send ? t("Send test", "Enviar prueba") : t("Preview only", "Vista previa"), msg, async () => {
        if (
          send &&
          !confirm(
            t("Send a synthetic test notification to ", "¿Enviar un aviso de prueba a ") +
              p.destination +
              "?",
          )
        )
          return;
        const key = ++revision;
        const result = await api<Preview>(send ? "test" : "preview", {
          profile: { ...p, name: p.name.trim() || t("Sample", "Prueba") },
          scenario,
          ...(send ? { confirm: true } : {}),
        });
        if (key === revision)
          preview.replaceChildren(
            el(
              "div",
              "tile",
              el("strong", "", result.title),
              el("p", "", result.message),
              note(describe(result.reason)),
              note(
                result.next_times?.length
                  ? t(
                      "Next schedule windows (before mutes or helpers) · ",
                      "Próximos horarios (antes de silencios o auxiliares) · ",
                    ) + result.next_times.join(" · ")
                  : "",
              ),
              note(
                result.overlap?.length
                  ? t("Also covered by · ", "También cubierto por · ") + result.overlap.join(", ")
                  : "",
              ),
            ),
          );
      });
    const message = section(
      t("Message", "Mensaje"),
      grid(
        choose("language", t("Language", "Idioma"), { en: "English", es: "Español" }),
        choose("style", t("Detail", "Detalle"), {
          private: t("Private", "Privado"),
          short: t("Short", "Breve"),
          rich: t("Detailed", "Detallado"),
          voice: t("Spoken", "Hablado"),
        }),
      ),
      fold(
        t("Included details", "Datos incluidos"),
        multi(fields, p.fields ?? Object.keys(fields), (v) => (p.fields = v)),
      ),
      label(
        t("Sample scenario", "Ejemplo"),
        choice(scenarios, scenario, (s) => (scenario = s)),
      ),
      row(render(false), render(true)),
      preview,
    );
    const controls = row(
      task(
        t,
        t("Save profile", "Guardar perfil"),
        msg,
        async () => {
          if (!p.name.trim() || !p.scopes.length || !p.triggers.length) {
            msg.textContent = t("Choose a name, trip and event.", "Elige un nombre, un viaje y un suceso.");
            return;
          }
          if (p.fields?.length === 0 || p.days?.length === 0) {
            msg.textContent = t(
              "Select at least one day and one message detail.",
              "Elige al menos un día y un dato del mensaje.",
            );
            return;
          }
          if (p.enabled && !confirm(t("Enable delivery to ", "¿Activar el envío a ") + p.destination + "?"))
            return;
          await updateEditor(
            host,
            () => api("save", { profile: p }),
            (updated) => {
              const added = updated.profiles.filter((x) => !list.profiles.some((y) => x.id === y.id));
              show(updated, updated.saved_id ?? p.id ?? (added.length === 1 ? added[0].id : ""));
            },
          );
        },
        "primary",
      ),
    );
    const control = (op: string, name: string, incident?: string) =>
      task(t, name, msg, async () => {
        const durations: Record<string, string> = {
          mute: t("24 hours", "24 horas"),
          snooze: t("30 minutes", "30 minutos"),
          ack: t("24 hours", "24 horas"),
        };
        if (discard() && confirm([name, source!.name, durations[op]].filter(Boolean).join(" · ") + "?"))
          await updateEditor(
            host,
            () => api(op, { profile_id: selected, ...(incident ? { incident } : {}) }),
            (updated) => show(updated, op === "delete" ? "" : selected),
          );
      });
    const history = fold(t("Recent decisions", "Decisiones recientes"));
    if (source) {
      const muted = Number(source.muted_until) > Date.now() / 1000;
      controls.append(
        button(t("Duplicate", "Duplicar"), () => {
          const copy = { ...p, name: p.name + " (2)", enabled: false };
          delete copy.id;
          delete copy.revision;
          delete copy.muted_until;
          show(list, "", copy);
          host.dataset.dirty = "true";
        }),
        muted ? control("unmute", t("Unmute", "Reanudar")) : control("mute", t("Mute", "Silenciar")),
        control("delete", t("Delete", "Eliminar")),
      );
      for (const d of list.decisions.filter((v) => v.profile_id === selected))
        history.append(
          el(
            "div",
            "item",
            new Date(Number(d.at) * 1000).toLocaleString(h.language) +
              " · " +
              (d.kind ? describe(d.kind) + " · " : "") +
              describe(d.reason),
            ...(d.incident
              ? [
                  row(
                    control("ack", t("Acknowledge", "Confirmar"), d.incident),
                    control("snooze", t("Snooze", "Posponer"), d.incident),
                  ),
                ]
              : []),
          ),
        );
      const review = link.get("review");
      const intent = link.get("intent");
      const target = review && list.decisions.find((d) => d.profile_id === selected && d.incident === review);
      if (target && (intent === "ack" || intent === "snooze")) {
        const prompt = section(
          t("Review phone request", "Revisar solicitud del teléfono"),
          note(
            [
              source.name,
              describe(target.kind),
              new Date(Number(target.at) * 1000).toLocaleString(h.language),
            ].join(" · "),
          ),
          control(
            intent,
            intent === "ack"
              ? t("Acknowledge for 24 hours", "Confirmar por 24 horas")
              : t("Snooze for 30 minutes", "Posponer 30 minutos"),
            review,
          ),
        );
        outer.append(prompt);
      }
    }
    outer.append(
      start,
      what,
      when,
      message,
      check(t("Enable this rule", "Activar esta regla"), p.enabled, (on) => (p.enabled = on)),
      controls,
      msg,
      history,
    );
    host.replaceChildren(
      grid(
        label(t("Notification profile", "Perfil de notificaciones"), picker),
        label(t("New from preset", "Crear desde plantilla"), create),
      ),
      note(
        t(
          "Save edits before switching profiles. Home Assistant persistent notices always use private text.",
          "Guarda los cambios antes de cambiar de perfil. Los avisos persistentes siempre usan texto privado.",
        ),
      ),
      outer,
    );
  };
  const list = await api("list");
  const review = link.get("review");
  const selected = review && list.decisions.find((d) => d.incident === review);
  show(list, selected ? selected.profile_id : "");
  if (review && !selected)
    host.prepend(
      note(
        t(
          "This request has expired or belongs to another account.",
          "La solicitud caducó o pertenece a otra cuenta.",
        ),
      ),
    );
}
