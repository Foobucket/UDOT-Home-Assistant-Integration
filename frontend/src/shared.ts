// Copyright 2026 - Foobucket

/** The public frontend subset we use. Keep HTTP and credentials out of the UI. */
export interface Hass {
  language: string;
  locale?: { time_format?: string };
  user: { id: string; is_admin: boolean };
  config: { latitude: number; longitude: number; time_zone: string };
  states: Record<string, { state: string; attributes: Record<string, unknown>; last_updated: string }>;
  entities: Record<string, { platform?: string; device_id?: string; config_entry_id?: string }>;
  devices?: Record<string, { config_entries: string[] }>;
  callWS<T>(request: object): Promise<T>;
  formatEntityState?: (state: Hass["states"][string]) => string;
}
export interface Scope {
  entry_id: string;
  link_id?: string;
  title: string;
  revision: string;
  metric: boolean;
  options: Options;
}
export interface Pin {
  id: string;
  views?: string[];
}
export interface Location {
  is_unlocated_included?: boolean;
  mode?: string;
  latitude?: number;
  longitude?: number;
  corridor?: string;
  zone?: string;
  radius_km?: number;
  radius_mi?: number;
  buffer_km?: number;
  buffer_mi?: number;
  roads?: string;
  direction?: string;
}
export interface Overrides extends Location {
  limit?: number;
  pins?: Pin[];
  strict?: boolean;
  regions?: string[];
  event_types?: string[];
  severities?: string[];
  full_closures_only?: boolean;
  mileposts?: number[];
}
export interface Options extends Location {
  sources: string[];
  record_limit?: number;
  duration_minutes?: number;
  unit_system?: string;
  route_order?: boolean;
  trip_summaries?: boolean;
  freshness_minutes?: Record<string, number>;
  feed_options?: Record<string, Overrides>;
}
export type Lang = (en: string, es: string) => string;
export const lang = (code: string): Lang => (code.startsWith("es") ? (_, es) => es : (en) => en);
/** Always identify the date across midnight and distinguish repeated local hours. */
export function localTime(h: Hass, raw: unknown) {
  if (typeof raw !== "string" || !Number.isFinite(Date.parse(raw))) return "—";
  const format = h.locale?.time_format;
  return new Date(raw).toLocaleString(h.language, {
    timeZone: h.config.time_zone,
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "shortOffset",
    ...(format === "12" ? { hourCycle: "h12" } : format === "24" ? { hourCycle: "h23" } : {}),
  });
}
export const command = <T>(h: Hass, type: string, data: object = {}) =>
  h.callWS<T>({ ...data, type: "udot_utah/" + type });
/** Older frontend registries expose the entry via its device. */
export function registryTrip(h: Hass, id: string) {
  const entry = h.entities[id];
  if (entry?.platform === "udot_utah")
    return entry.config_entry_id ?? h.devices?.[entry.device_id ?? ""]?.config_entries?.[0];
}
export function tripOf(h: Hass, id: string) {
  return h.states[id] && registryTrip(h, id);
}
export function service<T>(h: Hass, name: string, data: object) {
  return h
    .callWS<{ response: T }>({
      type: "call_service",
      domain: "udot_utah",
      service: name,
      service_data: data,
      return_response: true,
    })
    .then((v) => v.response);
}

/** Construct nodes without interpolation into HTML, CSS or executable attributes. */
export function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  cls: string = "",
  ...children: (Node | string)[]
) {
  const node = document.createElement(tag);
  node.className = cls;
  node.append(...children);
  return node;
}
export const row = (...parts: (Node | string)[]) => el("div", "row", ...parts);
export const grid = (...parts: (Node | string)[]) => el("div", "grid", ...parts);
export const note = (s: string) => el("p", "note", s);
export const label = (title: string, node: HTMLElement) => el("label", "", title, node);
export const section = (title: string, ...children: Node[]) =>
  el("section", "", el("h2", "", title), ...children);
export const status = () => {
  const msg = el("div", "status");
  msg.setAttribute("role", "status");
  return msg;
};
export function fold(title: string, ...children: Node[]) {
  return el("details", "", el("summary", "", title), ...children);
}
export function button(text: string, action: () => unknown, kind = "") {
  const b = el("button", kind, text);
  b.type = "button";
  b.onclick = action;
  return b;
}
export function choice(items: Record<string, string>, selected: string, change: (s: string) => void) {
  const node = el("select");
  for (const [id, title] of Object.entries(items)) node.add(new Option(title, id, false, id === selected));
  node.onchange = () => change(node.value);
  return node;
}
export function field(value: string | number | undefined, change: (s: string) => void, type = "text") {
  const node = el("input");
  node.type = type;
  node.value = String(value ?? "");
  node.autocomplete = "off";
  node.step = type === "time" || type === "datetime-local" ? "60" : "any";
  node.oninput = () => change(node.value);
  return node;
}
export function check(title: string, on: boolean, change: (state: boolean) => void) {
  const input = el("input");
  input.type = "checkbox";
  input.checked = on;
  input.onchange = () => change(input.checked);
  return el("label", "check", input, title);
}
export function multi(items: Record<string, string>, selected: string[], change: (values: string[]) => void) {
  const group = el("div", "choices");
  const values = new Set(selected);
  for (const [id, title] of Object.entries(items))
    group.append(
      check(title, values.has(id), (on) => {
        if (on) values.add(id);
        else values.delete(id);
        change([...values]);
      }),
    );
  return group;
}
export function feeds(t: Lang) {
  return {
    events: t("Traffic events", "Incidentes de tráfico"),
    alerts: t("Public alerts", "Alertas públicas"),
    roadconditions: t("Current road conditions", "Estado de la carretera"),
    weatherstations: t("Road weather stations", "Estaciones meteorológicas"),
    cameras: t("Traffic cameras", "Cámaras de tráfico"),
    messagesigns: t("Overhead message signs", "Paneles de mensajes"),
    snowplows: t("Snowplows", "Quitanieves"),
    forecast: t("Forecast", "Pronóstico"),
    mountainpasses: t("Mountain passes", "Pasos de montaña"),
    restareas: t("Rest areas", "Áreas de descanso"),
  } as Record<string, string>;
}
export function direction(t: Lang) {
  return {
    all: t("All directions", "Todas"),
    northbound: t("Northbound", "Norte"),
    southbound: t("Southbound", "Sur"),
    eastbound: t("Eastbound", "Este"),
    westbound: t("Westbound", "Oeste"),
  };
}
export function message(t: Lang, error: unknown) {
  const code = (error as { code?: string })?.code;
  if (code === "unauthorized")
    return t("Administrator access required.", "Se requiere acceso de administrador.");
  if (code === "conflict" || code === "stale_revision")
    return t(
      "Saved settings changed. Reload and review your draft.",
      "La configuración cambió. Vuelve a cargar y revisa el borrador.",
    );
  if (code === "invalid_scope")
    return t(
      "Check the coverage, filters and limits. Select a feed and keep its favorites within the record limit.",
      "Revisa el área, los filtros y los límites. Elige una fuente y ajusta sus favoritos al límite de registros.",
    );
  if (code === "invalid_settings")
    return t(
      "Check your profile, trip and destination. Reopen the profile for fresh controls. Allow one minute between test sends.",
      "Revisa el perfil, el viaje y el destino. Abre de nuevo el perfil para actualizar los controles. Espera un minuto entre pruebas.",
    );
  return t(
    "Couldn’t complete the request. Check settings, connection and permissions. Reload if the integration was updated.",
    "No se pudo completar. Revisa los ajustes, la conexión y los permisos. Recarga si actualizaste la integración.",
  );
}

export function canDiscard(host: HTMLElement, t: Lang) {
  return (
    (!host.dataset.dirty && !host.querySelector("[data-dirty=true]")) ||
    confirm(t("Discard your unsaved changes?", "¿Descartar los cambios sin guardar?"))
  );
}

/** Keep the reviewed draft stable while a write or import replaces it.
 * Navigation stays available. A late reply must never reopen a closed pane. */
export async function updateEditor<T>(
  host: HTMLElement,
  submit: () => Promise<T>,
  render: (result: T) => void | Promise<void>,
) {
  host.inert = true;
  try {
    const result = await submit();
    if (host.isConnected) await render(result);
  } finally {
    host.inert = false;
  }
}

/** Keep one action in flight on each button. Never surface provider exception text. */
export function task(t: Lang, title: string, msg: HTMLElement, run: () => Promise<unknown>, kind = "") {
  const b = button(
    title,
    async () => {
      // Keep focus on the action while it is busy, including for keyboard users.
      if (b.ariaDisabled === "true") return;
      b.ariaDisabled = "true";
      msg.textContent = t("Working…", "Procesando…");
      try {
        await run();
        if (msg.textContent === t("Working…", "Procesando…")) msg.textContent = "";
      } catch (e) {
        msg.textContent = message(t, e);
      } finally {
        b.removeAttribute("aria-disabled");
      }
    },
    kind,
  );
  return b;
}
