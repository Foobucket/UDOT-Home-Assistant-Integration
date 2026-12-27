// Copyright 2026 - Foobucket
/** The bundled card reads only the user's visible states. No privileged calls. */
import { el, button, row, localTime, note, lang, registryTrip, tripOf } from "./shared.js";
import { style } from "./style.js";
const cardName = "udot-utah-trip";
/** Label retrieval separately from capture and from this browser's network state. */
function caption(h, id, view, paused) {
    const a = h.states[id].attributes, t = lang(h.language);
    const key = JSON.stringify([
        paused,
        view.loaded,
        view.failed,
        a.last_retrieved,
        a.last_failed,
        a.image_status,
    ]);
    if (view.captionKey === key)
        return;
    view.captionKey = key;
    const words = [
        paused ? t("Paused", "En pausa") : "",
        view.loaded
            ? t("Still image", "Imagen fija")
            : view.failed
                ? t("Still unavailable", "Imagen no disponible")
                : paused
                    ? ""
                    : t("Waiting for a visible view", "Esperando vista visible"),
        a.last_retrieved ? t("Last download · ", "Última descarga · ") + localTime(h, a.last_retrieved) : "",
        a.last_failed ? t("Last failure · ", "Último fallo · ") + localTime(h, a.last_failed) : "",
        (view.failed || a.image_status === "failed") && view.loaded
            ? t("Showing a retained still after a failed request.", "Se muestra la imagen anterior tras un fallo.")
            : "",
        a.image_status === "repeated"
            ? t("Repeated image. The camera may still be working.", "Imagen repetida. La cámara puede seguir funcionando.")
            : "",
        view.loaded
            ? t("Capture time unknown. Check the image.", "Hora de captura desconocida. Revisa la imagen.")
            : "",
    ];
    view.label.textContent = words.filter(Boolean).join(" · ");
}
/** Fetch a still only after a visible tile has explicit permission to load. */
class TripCard extends HTMLElement {
    root = this.attachShadow({ mode: "open" });
    settings = {};
    panelEntry;
    current;
    signature = "";
    readings = new Map();
    observer;
    requested = false;
    paused = new Set();
    hold = false;
    views = new Map();
    viewer;
    trip;
    static getConfigForm() {
        const target = { entity: { filter: [{ integration: "udot_utah" }] } };
        const t = lang(document.documentElement.lang);
        const labels = {
            title: t("Title", "Título"),
            scope_entity: t("One entity from the trip", "Una entidad del viaje"),
            entities: t("Individual entities in order", "Entidades en orden"),
            compact: t("Compact", "Compacto"),
            gallery: t("Camera gallery", "Galería de cámaras"),
            low_data: t("Load images on request only", "Cargar imágenes solo al pedirlas"),
            summary_only: t("Only trip summaries", "Solo resúmenes"),
            departure_only: t("Departure overview", "Resumen de salida"),
            cameras_only: t("Show cameras only", "Mostrar solo cámaras"),
            favorite_cameras: t("Favorite cameras first", "Cámaras favoritas primero"),
            refresh_seconds: t("Refresh stills every (seconds)", "Actualizar imágenes cada (segundos)"),
        };
        return {
            schema: [
                { name: "title", selector: { text: {} } },
                { name: "scope_entity", selector: target },
                { name: "entities", selector: { entity: { ...target.entity, multiple: true } } },
                ...["compact", "gallery", "low_data", "summary_only", "cameras_only", "departure_only"].map((name) => ({
                    name,
                    selector: { boolean: {} },
                })),
                {
                    name: "favorite_cameras",
                    selector: { entity: { filter: [{ integration: "udot_utah", domain: "camera" }], multiple: true } },
                },
                { name: "refresh_seconds", selector: { number: { min: 30, max: 600, step: 1, mode: "box" } } },
            ],
            computeLabel: (field) => labels[field.name],
        };
    }
    static getStubConfig(h) {
        const id = Object.keys(h.entities).find((key) => h.entities[key].platform === "udot_utah" && h.states[key]?.attributes.traffic_summary);
        return { scope_entity: id, summary_only: true, low_data: true };
    }
    setConfig(config) {
        this.clear();
        this.paused.clear();
        this.hold = false;
        this.settings = config;
        this.signature = "";
        this.requested = false;
        this.draw();
    }
    /** The panel already knows the trip. Keep listening even while Home Assistant
     * is loading its entities. Each redraw still filters by current visibility. */
    showCameras(entry, title) {
        this.panelEntry = entry;
        this.setConfig({ title, cameras_only: true, low_data: true });
    }
    getCardSize() {
        return 4;
    }
    set hass(h) {
        if (this.current?.user.id !== h.user.id) {
            this.requested = false;
            this.clear();
            this.paused.clear();
            this.hold = false;
        }
        this.current = h;
        this.draw();
    }
    connectedCallback() {
        this.signature = "";
        this.draw();
        document.addEventListener("visibilitychange", this.visibility);
    }
    disconnectedCallback() {
        this.clear();
        this.trip = undefined;
        this.readings.clear();
        document.removeEventListener("visibilitychange", this.visibility);
    }
    visibility = () => {
        if (document.hidden)
            this.stop();
        else
            this.draw(true);
    };
    cancel(view) {
        window.clearTimeout(view.delay);
        if (view.pending)
            view.due = undefined;
        view.pending?.abort();
        view.pending = undefined;
    }
    stop() {
        this.observer?.disconnect();
        this.observer = undefined;
        this.views.forEach((v) => this.cancel(v));
    }
    clear() {
        this.stop();
        if (this.viewer) {
            this.viewer.onclose = null;
            this.viewer.close();
            this.viewer.remove();
            this.viewer = undefined;
        }
        this.views.clear();
        this.signature = "";
    }
    updateCaptions() {
        for (const [id, view] of this.views)
            caption(this.current, id, view, this.hold || this.paused.has(id));
    }
    /** Only request authorized, visible tiles. Drop pending work before replacing any membership. */
    refresh = () => {
        this.stop();
        if (!this.views.size || this.hold || document.hidden || this.viewer || !this.isConnected)
            return;
        const value = this.settings.refresh_seconds;
        const seconds = Number.isFinite(value) ? Math.max(30, Math.min(600, value)) : 60;
        this.observer = new IntersectionObserver((entries, observer) => {
            if (this.observer !== observer)
                return;
            let delay = 0;
            for (const entry of entries) {
                const id = entry.target.dataset.camera;
                const view = this.views.get(id);
                if (!entry.isIntersecting) {
                    this.cancel(view);
                    continue;
                }
                const load = async () => {
                    if (this.observer !== observer || document.hidden)
                        return;
                    view.due = Date.now() + seconds * 1000;
                    if (await this.request(id, view)) {
                        view.delay = window.setTimeout(load, Math.max(0, view.due - Date.now()));
                    }
                };
                view.delay = window.setTimeout(load, Math.max(0, (view.due ?? 0) - Date.now()) + delay);
                delay += 180;
            }
        });
        this.views.forEach((view, id) => {
            if (!this.paused.has(id))
                this.observer.observe(view.tile);
        });
    };
    async request(id, view) {
        // A proxy URL can outlive the upstream view. Never reuse a browser cache
        // entry after image_revision changes. Cancellation covers the read and decode.
        const controller = new AbortController();
        view.pending = controller;
        let url;
        try {
            const response = await fetch(view.src, {
                cache: "no-store",
                mode: "same-origin",
                redirect: "error",
                signal: controller.signal,
            });
            if (!response.ok)
                throw new Error();
            const image = el("img");
            image.alt = view.name;
            url = URL.createObjectURL(await response.blob());
            image.src = url;
            await image.decode();
            if (controller.signal.aborted)
                return false;
            view.image.replaceWith(image);
            view.image = image;
            view.loaded = true;
            view.failed = false;
            view.expand.disabled = false;
        }
        catch {
            if (controller.signal.aborted)
                return false;
            view.failed = true;
        }
        finally {
            if (url)
                URL.revokeObjectURL(url);
        }
        view.pending = undefined;
        caption(this.current, id, view, false);
        return true;
    }
    /** Move the existing image into the dialog. Navigation never prefetches other views. */
    enlarge(id) {
        this.stop();
        const t = lang(this.current.language);
        const dialog = el("dialog", "viewer");
        const ordered = [...this.views].filter(([, view]) => view.loaded);
        const favorites = ordered.filter(([key]) => this.settings.favorite_cameras?.includes(key));
        const choices = favorites.length > 1 && favorites.some(([key]) => key === id) ? favorites : ordered;
        const close = button(t("Close image", "Cerrar imagen"), () => dialog.close());
        const heading = el("h2");
        const frame = el("div", "frame");
        const tools = row(close);
        const restore = () => {
            const old = this.views.get(id);
            old.tile.prepend(old.image);
            old.tile.append(old.label);
        };
        let at = choices.findIndex(([key]) => key === id);
        const show = (delta) => {
            restore();
            at = (at + delta + choices.length) % choices.length;
            const [key, view] = choices[at];
            id = key;
            heading.textContent = view.name;
            dialog.setAttribute("aria-label", view.name);
            frame.replaceChildren(view.image);
            dialog.append(view.label);
        };
        if (choices.length > 1)
            tools.prepend(button(t("Previous view", "Vista anterior"), () => show(-1)), button(t("Next view", "Vista siguiente"), () => show(1)));
        dialog.append(tools, heading, frame);
        show(0);
        dialog.onclose = () => {
            restore();
            dialog.remove();
            this.viewer = undefined;
            this.views.get(id).expand.focus({ preventScroll: true });
            this.refresh();
        };
        this.root.append(dialog);
        this.viewer = dialog;
        dialog.showModal();
    }
    draw(resume = false) {
        const h = this.current;
        if (!this.isConnected || !h)
            return;
        const c = this.settings, t = lang(h.language), anchor = c.scope_entity;
        const scopeOf = (id) => tripOf(h, id);
        const entry = this.panelEntry ?? (anchor && scopeOf(anchor));
        // A state change anywhere in the home updates hass. Rebuild membership only
        // after a registry change. Always recheck the user's current visible states.
        let candidates = c.entities ?? [];
        if (!candidates.length && entry) {
            if (this.trip?.id !== entry || this.trip.entities !== h.entities || this.trip.devices !== h.devices) {
                this.trip = {
                    id: entry,
                    entities: h.entities,
                    devices: h.devices,
                    candidates: Object.keys(h.entities).filter((id) => registryTrip(h, id) === entry),
                };
            }
            candidates = this.trip.candidates;
        }
        const galleryMode = !c.departure_only && (c.gallery || c.cameras_only);
        const summaryKeys = [
            "full_closure_reported",
            "closures_in_window",
            "next_closure",
            "feed_available",
            "last_fetch",
        ];
        const forDeparture = (id) => {
            const a = h.states[id].attributes;
            return a.source === "events" && summaryKeys.includes(String(a.traffic_summary));
        };
        const favorites = galleryMode ? (c.favorite_cameras ?? []) : [];
        const ordered = new Set(candidates);
        const ids = [
            ...new Set([...favorites.filter((id) => ordered.has(id) && id.startsWith("camera.")), ...ordered]),
        ]
            .filter((id) => h.entities[id]?.platform === "udot_utah" &&
            h.states[id] &&
            ((!anchor && !this.panelEntry) || (entry && entry === scopeOf(id))) &&
            (c.departure_only ? forDeparture(id) : !c.cameras_only || id.startsWith("camera.")) &&
            (!c.summary_only ||
                h.states[id].attributes.traffic_summary ||
                (galleryMode && id.startsWith("camera."))))
            .slice(0, 100);
        // Changes to a counter or reading must not restart the gallery timer or
        // download a still. Rebuild only when the layout or a camera changes.
        const key = JSON.stringify([
            h.language,
            h.user.id,
            this.requested,
            ids.map((id) => [
                id,
                h.states[id].attributes.friendly_name,
                // Loading a still changes last_retrieved and last_updated. Neither
                // should trigger another download or reset the selected interval.
                galleryMode && id.startsWith("camera.")
                    ? [
                        h.states[id].state === "unavailable",
                        h.states[id].attributes.entity_picture,
                        h.states[id].attributes.image_revision,
                    ]
                    : null,
            ]),
        ]);
        const valueOf = (id) => {
            const s = h.states[id];
            if (c.departure_only && ["unknown", "unavailable"].includes(s.state))
                return t("Unknown", "Desconocido");
            return h.formatEntityState?.(s) ?? s.state;
        };
        if (key === this.signature) {
            this.updateCaptions();
            if (resume)
                this.refresh();
            for (const [id, reading] of this.readings) {
                const state = h.states[id];
                if (reading.state !== state) {
                    reading.state = state;
                    reading.value.textContent = valueOf(id);
                }
            }
            return;
        }
        const selected = this.root.activeElement?.dataset.action;
        this.clear();
        this.signature = key;
        this.readings.clear();
        const body = el("div", c.compact || c.departure_only ? "card compact" : "card", el("h2", "", c.title || t("Utah traffic", "Tráfico de Utah")));
        body.lang = h.language;
        if (c.departure_only) {
            const present = new Set(ids.map((id) => h.states[id].attributes.traffic_summary));
            if (!present.has("full_closure_reported"))
                body.append(note(t("Closure information unavailable. Choose a visible trip with Traffic events.", "Información de cierres no disponible. Elige un viaje visible con incidentes.")));
            if (!present.has("closures_in_window") || !present.has("next_closure"))
                body.append(note(t("Timing unknown. Check Trip summaries and access.", "Horario desconocido. Revisa los resúmenes del viaje y los permisos.")));
            if (!present.has("last_fetch"))
                body.append(note(t("Last download unknown.", "Última descarga desconocida.")));
        }
        else if (!ids.length)
            body.append(note(this.panelEntry
                ? t("No cameras are visible for this trip yet.", "Todavía no hay cámaras visibles para este viaje.")
                : t("Choose a visible UDOT Utah entity to select a trip.", "Elige una entidad visible de UDOT Utah para seleccionar un viaje.")));
        if (ids.length === 100)
            body.append(note(t("Showing up to 100 entities. Narrow your selection.", "Se muestran hasta 100 entidades. Reduce la selección.")));
        const gallery = el("div", "gallery"), load = c.low_data === false || this.requested;
        for (const id of ids) {
            const s = h.states[id], name = String(s.attributes.friendly_name ?? id);
            const open = () => this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId: id }, bubbles: true, composed: true }));
            const src = s.attributes.entity_picture;
            if (galleryMode &&
                id.startsWith("camera.") &&
                typeof src === "string" &&
                src.split("?", 1)[0] === "/api/camera_proxy/" + id &&
                s.state !== "unavailable") {
                const tile = button(name, open), item = el("div", "photo", tile);
                tile.dataset.camera = id;
                tile.dataset.action = "open:" + id;
                if (favorites.includes(id))
                    tile.prepend(t("★ Favorite · ", "★ Favorita · "));
                if (load) {
                    const image = el("img");
                    image.alt = "";
                    const label = note("");
                    tile.prepend(image);
                    tile.append(label);
                    const expand = button(t("Full screen", "Pantalla completa"), () => this.enlarge(id));
                    expand.setAttribute("aria-label", expand.textContent + " · " + name);
                    expand.dataset.action = "expand:" + id;
                    expand.disabled = true;
                    const action = () => (this.paused.has(id) ? t("Resume", "Reanudar") : t("Pause", "Pausar"));
                    const pause = button(action(), () => {
                        if (this.paused.has(id)) {
                            this.paused.delete(id);
                            this.observer?.observe(tile);
                        }
                        else {
                            this.paused.add(id);
                            this.cancel(this.views.get(id));
                            this.observer?.unobserve(tile);
                        }
                        pause.textContent = action();
                        pause.setAttribute("aria-label", action() + " · " + name);
                        this.updateCaptions();
                    });
                    pause.setAttribute("aria-label", pause.textContent + " · " + name);
                    pause.dataset.action = "pause:" + id;
                    pause.disabled = this.hold;
                    item.append(row(expand, pause));
                    this.views.set(id, { name, tile, image, label, expand, pause, src, loaded: false, failed: false });
                }
                gallery.append(item);
            }
            else {
                const b = button(name, open, "reading");
                b.dataset.action = "open:" + id;
                const value = el("strong", "", valueOf(id));
                this.readings.set(id, { state: s, value });
                b.append(value);
                body.append(b);
            }
        }
        if (gallery.childElementCount) {
            const control = button(!load
                ? t("Load visible views", "Cargar vistas visibles")
                : this.hold
                    ? t("Resume all", "Reanudar todas")
                    : t("Pause all", "Pausar todas"), () => {
                if (!load) {
                    this.requested = true;
                    this.draw();
                }
                else {
                    this.hold = !this.hold;
                    control.textContent = this.hold
                        ? t("Resume all", "Reanudar todas")
                        : t("Pause all", "Pausar todas");
                    this.views.forEach((view) => (view.pause.disabled = this.hold));
                    this.updateCaptions();
                    this.refresh();
                }
            });
            control.dataset.action = "gallery";
            body.append(control);
            if (load)
                body.append(note(t("Still images can repeat. Check the time in the photo.", "Las imágenes pueden repetirse. Revisa la hora en la foto.")));
            body.append(gallery);
        }
        if (ids.length)
            body.append(el("small", "", t("Data provided by the Utah Department of Transportation.", "Datos del Departamento de Transporte de Utah.")));
        const card = document.createElement("ha-card");
        card.append(body);
        this.root.replaceChildren(el("style", "", style), card);
        if (selected)
            [...this.root.querySelectorAll("button")]
                .find((b) => b.dataset.action === selected)
                ?.focus({ preventScroll: true });
        this.updateCaptions();
        this.refresh();
    }
}
if (!customElements.get(cardName)) {
    customElements.define(cardName, TripCard);
    const host = window;
    (host.customCards ??= []).push({
        type: cardName,
        name: "UDOT Utah",
        description: lang(document.documentElement.lang)("Follow a Utah trip or a camera gallery.", "Sigue un viaje o una galería de cámaras."),
        preview: true,
    });
}
