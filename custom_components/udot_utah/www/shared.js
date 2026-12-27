// Copyright 2026 - Foobucket
export const lang = (code) => (code.startsWith("es") ? (_, es) => es : (en) => en);
/** Always identify the date across midnight and distinguish repeated local hours. */
export function localTime(h, raw) {
    if (typeof raw !== "string" || !Number.isFinite(Date.parse(raw)))
        return "—";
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
export const command = (h, type, data = {}) => h.callWS({ ...data, type: "udot_utah/" + type });
/** Older frontend registries expose the entry via its device. */
export function registryTrip(h, id) {
    const entry = h.entities[id];
    if (entry?.platform === "udot_utah")
        return entry.config_entry_id ?? h.devices?.[entry.device_id ?? ""]?.config_entries?.[0];
}
export function tripOf(h, id) {
    return h.states[id] && registryTrip(h, id);
}
export function service(h, name, data) {
    return h
        .callWS({
        type: "call_service",
        domain: "udot_utah",
        service: name,
        service_data: data,
        return_response: true,
    })
        .then((v) => v.response);
}
/** Construct nodes without interpolation into HTML, CSS or executable attributes. */
export function el(tag, cls = "", ...children) {
    const node = document.createElement(tag);
    node.className = cls;
    node.append(...children);
    return node;
}
export const row = (...parts) => el("div", "row", ...parts);
export const grid = (...parts) => el("div", "grid", ...parts);
export const note = (s) => el("p", "note", s);
export const label = (title, node) => el("label", "", title, node);
export const section = (title, ...children) => el("section", "", el("h2", "", title), ...children);
export const status = () => {
    const msg = el("div", "status");
    msg.setAttribute("role", "status");
    return msg;
};
export function fold(title, ...children) {
    return el("details", "", el("summary", "", title), ...children);
}
export function button(text, action, kind = "") {
    const b = el("button", kind, text);
    b.type = "button";
    b.onclick = action;
    return b;
}
export function choice(items, selected, change) {
    const node = el("select");
    for (const [id, title] of Object.entries(items))
        node.add(new Option(title, id, false, id === selected));
    node.onchange = () => change(node.value);
    return node;
}
export function field(value, change, type = "text") {
    const node = el("input");
    node.type = type;
    node.value = String(value ?? "");
    node.autocomplete = "off";
    node.step = type === "time" || type === "datetime-local" ? "60" : "any";
    node.oninput = () => change(node.value);
    return node;
}
export function check(title, on, change) {
    const input = el("input");
    input.type = "checkbox";
    input.checked = on;
    input.onchange = () => change(input.checked);
    return el("label", "check", input, title);
}
export function multi(items, selected, change) {
    const group = el("div", "choices");
    const values = new Set(selected);
    for (const [id, title] of Object.entries(items))
        group.append(check(title, values.has(id), (on) => {
            if (on)
                values.add(id);
            else
                values.delete(id);
            change([...values]);
        }));
    return group;
}
export function feeds(t) {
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
    };
}
export function direction(t) {
    return {
        all: t("All directions", "Todas"),
        northbound: t("Northbound", "Norte"),
        southbound: t("Southbound", "Sur"),
        eastbound: t("Eastbound", "Este"),
        westbound: t("Westbound", "Oeste"),
    };
}
export function message(t, error) {
    const code = error?.code;
    if (code === "unauthorized")
        return t("Administrator access required.", "Se requiere acceso de administrador.");
    if (code === "conflict" || code === "stale_revision")
        return t("Saved settings changed. Reload and review your draft.", "La configuración cambió. Vuelve a cargar y revisa el borrador.");
    if (code === "invalid_scope")
        return t("Check the coverage, filters and limits. Select a feed and keep its favorites within the record limit.", "Revisa el área, los filtros y los límites. Elige una fuente y ajusta sus favoritos al límite de registros.");
    if (code === "invalid_settings")
        return t("Check your profile, trip and destination. Reopen the profile for fresh controls. Allow one minute between test sends.", "Revisa el perfil, el viaje y el destino. Abre de nuevo el perfil para actualizar los controles. Espera un minuto entre pruebas.");
    return t("Couldn’t complete the request. Check settings, connection and permissions. Reload if the integration was updated.", "No se pudo completar. Revisa los ajustes, la conexión y los permisos. Recarga si actualizaste la integración.");
}
export function canDiscard(host, t) {
    return ((!host.dataset.dirty && !host.querySelector("[data-dirty=true]")) ||
        confirm(t("Discard your unsaved changes?", "¿Descartar los cambios sin guardar?")));
}
/** Keep the reviewed draft stable while a write or import replaces it.
 * Navigation stays available. A late reply must never reopen a closed pane. */
export async function updateEditor(host, submit, render) {
    host.inert = true;
    try {
        const result = await submit();
        if (host.isConnected)
            await render(result);
    }
    finally {
        host.inert = false;
    }
}
/** Keep one action in flight on each button. Never surface provider exception text. */
export function task(t, title, msg, run, kind = "") {
    const b = button(title, async () => {
        // Keep focus on the action while it is busy, including for keyboard users.
        if (b.ariaDisabled === "true")
            return;
        b.ariaDisabled = "true";
        msg.textContent = t("Working…", "Procesando…");
        try {
            await run();
            if (msg.textContent === t("Working…", "Procesando…"))
                msg.textContent = "";
        }
        catch (e) {
            msg.textContent = message(t, e);
        }
        finally {
            b.removeAttribute("aria-disabled");
        }
    }, kind);
    return b;
}
